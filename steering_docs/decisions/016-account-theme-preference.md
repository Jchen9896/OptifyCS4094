# Decision 016 - Account theme preference

Store each user's Light or Dark choice in Clerk unsafe metadata as `optifyTheme`. This is display data, not an authorization input. The React app reads the current Clerk user and applies the existing `.dark` colors to the page. A missing or invalid value uses the current light theme. Sign-out or a change to an account without a saved choice returns the page to light. No Optify database change is needed.
