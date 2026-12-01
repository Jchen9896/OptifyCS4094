# Decision 018 - Trade order validation

## Context

`POST /api/trade/schwab/orders` places real market orders in a connected Schwab account. The Trade page limited the orders to a saved run. The server did not. A direct API call could send any symbol, side, and quantity.

## Decision

- The order request must include `portfolio_id` and `run_id`. The server loads the portfolio for the signed-in user and the run for that portfolio. It rejects the request if either one is missing.
- The server builds the trade plan from the saved run again (`app/services/trade_plan.py`). It follows the same rules as the page (`frontend/src/features/trade/tradePlan.ts`):
  - Saved holding quantities replace weight-based quantities.
  - Run prices replace saved setup prices.
  - Quantities round half up to whole shares.
- The server accepts a leg only if its symbol is in the plan, its side is the plan side, and its quantity is not more than the plan quantity. A smaller quantity is allowed, so the user can reduce or remove a line.
- One bad leg rejects the whole request with `trade_leg_not_allowed` (422). The server makes this check before any call to Schwab.
- A request can have only one order for each symbol. This stops a user from splitting a large order into legs that each pass the size limit.
- A symbol with no usable price is not in the plan. An unknown price must not become an order to sell a whole holding.
- The table `trade_submissions` has a unique key on run, account, and symbol. The service saves a claim (and commits it) before it sends each order. If the claim exists, the server rejects the leg and sends nothing.
  - If Schwab refuses the order, the service removes the claim. The user can send that leg again.
  - If any other error occurs, for example a timeout, the claim stays. The order may exist at Schwab, so the leg stays blocked.
- The page does not allow orders from an unsaved analysis. It sends orders only for a saved portfolio and run.

## Consequences

- A client cannot send an order that the saved run does not allow, and it cannot send the same run leg twice.
- The server and the page each calculate the plan. If their rules differ, the server rejects legs that the page shows. Change both together and keep the tests that use the same numbers.
- A leg that is blocked after a timeout must be checked in the Schwab account. There is no screen to clear the claim.
- The plan uses the portfolio holdings at the time of the request. If the user changes the portfolio after the page loads, the server can reject legs that the page still shows.
- The server does not check cash, market hours, or the account balance. Schwab does these checks.
- The migration `20261201_0009` has the same parent as the Community search migration on `feat/community-rag`. The merge needs an Alembic merge revision.
