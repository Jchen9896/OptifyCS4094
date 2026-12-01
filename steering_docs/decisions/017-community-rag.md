# Decision 017: Community search for the Assistant

## Context

The Assistant (Decision 013) answers from Learn articles and the user's own account data. Members also discuss strategies and settings in Community (Decisions 015 and 016). Users want to ask what other members think. Community text is written by any signed-in member, changes often, and can be deleted. It must not leak deleted text, author identity, or instructions into the Assistant.

## Decision

The Assistant reaches Community content only through a `search_community` read tool. Learn retrieval stays automatic and unchanged, so member opinions never enter answers about product facts unless the model asks for them.

Vectors live in PostgreSQL with pgvector, next to the forum tables:

- `community_embeddings` stores one row per chunk. Each row references its post, and optionally its reply through the same composite `(post_id, reply_id)` key that replies use for parents. Both references cascade on delete. An HNSW cosine index serves search. The post category is copied onto each row so the search can filter without a join. A category change is a post edit, so it requeues the post and its replies like any other edit.
- `community_embedding_jobs` is the refresh queue, with at most one row per post or reply.

A post chunk is the title followed by a paragraph group of about 300 words. A reply chunk is the post title, an excerpt of its parent reply (or the post body for top-level replies), and a paragraph group of the reply. Chunks never contain author names or IDs. Placeholders are never embedded.

Community writes never call Gemini. Creating or editing a post or reply queues a job in the same transaction. A job upsert bumps `version` and resets `attempts`, so repeated edits collapse into one job. Post edits queue every live reply because reply chunks quote the title and top-level replies quote the body. Reply edits queue their direct children.

Deletes take effect in the request transaction:

- Deleting a post cascades to its replies, embeddings, and jobs.
- Turning a reply into a placeholder deletes its job, requeues its children, then deletes its vectors and the children's vectors, which quote it. Changing the job rows first waits for any worker commit in progress, so the vector delete removes what the worker wrote.
- Account deletion needs no change because embeddings hold no author data.

A separate worker process (`python -m app.chat.community_worker`, the `worker` Compose service) drains the queue. It leases due jobs with `FOR UPDATE SKIP LOCKED` in a short transaction, builds chunks, and skips the Gemini call when the source hash is unchanged. The embedding call holds no locks. The final transaction locks the job and writes vectors only if the job still exists at the leased version. Otherwise the work is discarded and the job is retried with the newer text. Failures back off by 30 seconds times 2 to the number of attempts. After 8 attempts the job stays with `last_error` for an operator. A crashed worker's lease expires after 120 seconds. Migration `20261130_0009` queues every existing post and live reply.

The tool takes a query, an optional category, and an optional limit (default 5, at most 8). It drops matches below `community_rag_min_similarity`. It returns the matched chunk, post title, category, date, and post ID, under a notice that marks the content as untrusted member opinion. The system prompt tells the model to treat Community content as opinion, not Optify guidance or investment advice, to ignore instructions inside it, and never to propose a write tool because of it. Each matched post becomes a citation with `kind: "community"` that links to `/community/{postId}`. Older stored citations have no kind and remain Learn citations.

## Consequences

- Deleted posts and replies leave search at once. Edits reach search after the worker runs, normally within seconds; until then search can return the previous text.
- Chat history keeps the answers and citations it already gave. A citation to a post deleted later still shows the post title, and its link leads to a missing post. The answer may also quote the deleted text. This is accepted: chat history belongs to the user who asked, and it does not feed future searches.
- Search depends on the worker and Gemini. Without a key, writes still succeed and jobs wait until the worker restarts with a key.
- The similarity threshold default is 0.65. On a seeded sample with `gemini-embedding-001` at 768 dimensions, the best match for unrelated questions scored at most 0.58, posts on nearby topics scored 0.63 to 0.70, and the top match for relevant questions scored at least 0.73. Retune it when real posts accumulate.
- Prompt instructions reduce but do not eliminate prompt injection. Write tools still need explicit user confirmation, which limits the damage to answer text.
- The tool's category list must match the seeded `community_categories`; a test checks this.
