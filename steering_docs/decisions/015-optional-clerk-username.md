# Decision 015 - Optional Clerk username

Let each signed-in user add or change an optional username in Settings. Clerk owns username validation, uniqueness, and username sign-in. Optify shows the username in the account menu and shows the email if no username exists. Keep email/password and Google sign-in.

The backend continues to identify users by the verified Clerk subject. A username change must not change the Optify user UUID or portfolio ownership. Enable username sign-in and user edits in the Clerk development application. Do not require a username during sign-up.
