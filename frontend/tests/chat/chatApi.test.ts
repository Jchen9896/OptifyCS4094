import assert from 'node:assert/strict'
import { test } from 'node:test'
import { groupCitations, type ChatCitation } from '../../src/features/chat/chatApi.ts'

const learn: ChatCitation = { slug: 'optimizer-settings', heading: 'Max weight', url: '/learn/optimizer-settings' }
const legacy: ChatCitation = { slug: 'metrics', heading: 'Sharpe ratio', url: '/learn/metrics' }
const community: ChatCitation = {
  kind: 'community', slug: '6f1c0000-0000-0000-0000-000000000000', heading: 'How do you pick a max weight?',
  url: '/community/6f1c0000-0000-0000-0000-000000000000',
}

test('groups citations by kind and treats a missing kind as Learn', () => {
  const groups = groupCitations([{ ...learn, kind: 'learn' }, community, legacy])
  assert.deepEqual(groups.learn.map((item) => item.slug), ['optimizer-settings', 'metrics'])
  assert.deepEqual(groups.community, [community])
})

test('returns empty groups when there are no citations', () => {
  assert.deepEqual(groupCitations(undefined), { learn: [], community: [] })
})
