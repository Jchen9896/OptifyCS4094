import assert from 'node:assert/strict'
import test from 'node:test'
import { ApiError } from '../../src/lib/apiClient.ts'
import { submitSchwabOrders } from '../../src/features/trade/tradeApi.ts'

const request = {
  portfolio_id: 'portfolio-1',
  run_id: 'run-1',
  account_hash: 'hash-1',
  orders: [{ symbol: 'AAPL', side: 'buy' as const, quantity: 5 }],
}

function stubFetch(status: number, body: unknown) {
  const calls: { path: string; init: RequestInit }[] = []
  globalThis.fetch = (async (path: string, init: RequestInit) => {
    calls.push({ path, init })
    return new Response(JSON.stringify(body), { status })
  }) as typeof fetch
  return calls
}

test('sends the portfolio, run, account, and orders with the sign-in token', async () => {
  const calls = stubFetch(200, { account_hash: 'hash-1', account_number: '9999', results: [] })
  await submitSchwabOrders('token-1', request)

  assert.equal(calls.length, 1)
  assert.equal(calls[0].path, '/api/trade/schwab/orders')
  assert.equal(calls[0].init.method, 'POST')
  assert.equal((calls[0].init.headers as Record<string, string>).Authorization, 'Bearer token-1')
  assert.deepEqual(JSON.parse(calls[0].init.body as string), request)
})

test('passes a server rejection to the page with its message and code', async () => {
  stubFetch(422, {
    detail: {
      code: 'trade_leg_not_allowed',
      message: "TSLA buy is not part of this run's plan.",
    },
  })
  await assert.rejects(submitSchwabOrders('token-1', request), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.code, 'trade_leg_not_allowed')
    assert.equal(error.message, "TSLA buy is not part of this run's plan.")
    assert.equal(error.status, 422)
    return true
  })
})
