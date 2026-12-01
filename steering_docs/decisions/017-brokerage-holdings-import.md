# Decision 017 - Brokerage holdings import

Add Interactive Brokers to the Portfolio manager CSV import. Use an Activity Flex Query with the Open Positions section, Summary rows, column headers, one account, and one report date. The browser reads the file and fills the current draft only after validation succeeds. The draft uses a generic portfolio name to keep the account ID out of saved portfolios.

Include long positions in USD with the stock or ETF asset class. Keep the share quantities from the file. Use each position's share of the included market value as its weight. Use the total cost basis as the initial value when all included rows have a positive cost basis. Otherwise use the total market value. Show the source of the value and the count of skipped positions.

Keep file import availability separate from brokerage connections and trade routing. The demo uses a fictional CSV and does not need a broker account.
