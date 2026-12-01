# Decision 019 - Live brokerage import

## Context

A user can fill a new portfolio from a brokerage CSV file. A user who has connected Schwab in Settings had no way to read the account directly. They had to export a file first.

## Decision

- `GET /api/trade/schwab/accounts/{account_hash}/positions` reads one Schwab account and returns a draft portfolio. It saves nothing and sends no order.
- The server accepts only an account hash that is in the signed-in user's own Schwab account list. Any other hash returns `schwab_account_unknown` (400).
- The parser is `app/brokerage/schwab_positions.py`. It is a pure function with no network calls.
  - It keeps long stocks and ETFs. It skips short positions, other asset types, unusual symbols, and positions with no market value. Each skip adds a note for the user.
  - Weights come from market value, rounded to four digits. The rounding gap goes to the first holding so the total is 100.
  - The initial portfolio value is the total market value of the kept positions. The CSV importer prefers cost basis. The live data has a current value, so this import uses it. A note tells the user.
  - Quantities are the real share counts in the account.
- The portfolio name is `Schwab ...` plus the last four digits of the account number. The full number is never used.
- An account with nothing to import returns `schwab_no_importable_positions` (422). A Schwab answer that the parser cannot read returns `schwab_positions_invalid` (502).
- The Portfolio manager page shows an import button when the user is signed in and Schwab is selected. The page loads the account list once. If the list fails, the page shows a link to Settings. The result fills the same fields as the CSV import, so the user can edit it before saving.

## Consequences

- The import reads data only. It cannot change the Schwab account.
- The parser follows the documented Schwab account format. It was not checked against a real response when it was written. If a real answer differs, change the parser and add a test with the real shape.
- The import fills the form only. The user must still press save.
- The page does not check the connection status separately. A failed account list is treated as "not connected", so a Schwab outage looks the same as a missing connection.
