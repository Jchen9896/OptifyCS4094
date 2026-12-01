# Decision 019 - Live brokerage import

## Context

A user can fill a new portfolio from a brokerage CSV file. A user who has connected a brokerage in Settings had no way to read the account directly. They had to export a file first.

A brokerage account is not the same thing as a portfolio. One account can hold the positions of several portfolios. A user can also connect more than one brokerage.

## Decision

### Server

- `GET /api/trade/schwab/accounts/{account_hash}/positions` reads one Schwab account and returns a draft. It saves nothing and sends no order.
- The server accepts only an account hash that is in the signed-in user's own Schwab account list. Any other hash returns `schwab_account_unknown` (400).
- The parser is `app/brokerage/schwab_positions.py`. It is a pure function with no network calls.
  - It keeps long stocks and ETFs. It skips short positions, other asset types, unusual symbols, and positions with no market value. Each skip adds a note for the user.
  - Each holding has its weight (four digits), quantity, and `market_value` (cents). The values add up to the initial capital.
  - The initial portfolio value is the total market value of the kept positions. The CSV importer prefers cost basis. The live data has a current value, so this import uses it. A note tells the user.
- The default portfolio name is `Schwab ...` plus the last four digits of the account number. The full number is never used.
- An account with nothing to import returns `schwab_no_importable_positions` (422). A Schwab answer that the parser cannot read returns `schwab_positions_invalid` (502).

### Page

- The Portfolio manager page has one import card above the portfolio form. It has two parts: connected accounts, and a CSV upload.
- A brokerage is a `LiveBrokerageSource` (`liveBrokerageSources.ts`). It lists accounts and loads positions. Schwab is the only source now. To add a brokerage, add one entry to `LIVE_BROKERAGE_SOURCES`. The card does not change.
- The card asks every source for its accounts at the same time. A source that fails is left out, so one brokerage that is not connected does not hide the others. The user picks one account from a single list, for example "Charles Schwab ••••1234".
- "Load positions" shows the positions of that account with a check box for each one. All start chosen. The user can choose a subset.
- `importFromSelection` (`selectPositions.ts`) rebuilds the weights and the starting value from the market value of the chosen positions only. This is how one account makes more than one portfolio: import some positions, save, then import the account again with other positions.
- The result fills the same form fields as the CSV import, so the user can edit it before saving. A note says how many positions were imported.

## Consequences

- The import reads data only. It cannot change a brokerage account.
- The parser follows the documented Schwab account format. It was not checked against a real response when it was written. If a real answer differs, change the parser and add a test with the real shape.
- The import fills the form only. The user must still press save.
- The page treats a failed account list as "not connected", so a brokerage outage looks the same as a missing connection.
- The same position can be in two portfolios. The page does not stop that, and it does not remember which positions an earlier portfolio used.
- The page cannot save a second portfolio from the form while a saved portfolio is active. The user must choose "New portfolio" first.
- Only Schwab has a live source. Other brokerages can use a CSV file.
