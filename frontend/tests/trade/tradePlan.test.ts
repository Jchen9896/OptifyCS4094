import assert from 'node:assert/strict'
import test from 'node:test'
import {
  cashNeeded,
  plannedTradesFromWeights,
  summarizeTrades,
} from '../../src/features/trade/tradePlan.ts'

const baseInput = {
  names: {},
  currentQuantities: {},
  prices: { AAA: 10, BBB: 10, CCC: 10, DDD: 10 },
  capital: 1000,
}

test('sends sells before buys even when a buy is larger', () => {
  const trades = plannedTradesFromWeights({
    ...baseInput,
    symbols: ['AAA', 'BBB', 'CCC'],
    currentWeights: { AAA: 0.1, BBB: 0.5, CCC: 0.4 },
    targetWeights: { AAA: 0.6, BBB: 0.3, CCC: 0.1 },
  })
  assert.deepEqual(
    trades.map((trade) => [trade.symbol, trade.side]),
    [['CCC', 'sell'], ['BBB', 'sell'], ['AAA', 'buy']],
  )
})

test('orders each side by largest share change and puts holds last', () => {
  const trades = plannedTradesFromWeights({
    ...baseInput,
    symbols: ['AAA', 'BBB', 'CCC', 'DDD'],
    currentWeights: { AAA: 0.25, BBB: 0.25, CCC: 0.25, DDD: 0.25 },
    targetWeights: { AAA: 0.25, BBB: 0.35, CCC: 0.4, DDD: 0 },
  })
  assert.deepEqual(
    trades.map((trade) => [trade.symbol, trade.side]),
    [['DDD', 'sell'], ['CCC', 'buy'], ['BBB', 'buy'], ['AAA', 'hold']],
  )
})

test('uses stored share counts for current holdings when they exist', () => {
  const [trade] = plannedTradesFromWeights({
    ...baseInput,
    symbols: ['AAA'],
    currentWeights: { AAA: 0.5 },
    targetWeights: { AAA: 0.5 },
    currentQuantities: { AAA: 40 },
  })
  assert.equal(trade.currentQty, 40)
  assert.equal(trade.targetQty, 50)
  assert.equal(trade.side, 'buy')
  assert.equal(trade.deltaQty, 10)
})

test('cashNeeded is the buy cost above sell proceeds and never negative', () => {
  assert.equal(cashNeeded(500, 200), 300)
  assert.equal(cashNeeded(200, 500), 0)
  assert.equal(cashNeeded(0, 0), 0)
})

test('summarizeTrades counts sides and adds up notional', () => {
  const summary = summarizeTrades(
    plannedTradesFromWeights({
      ...baseInput,
      symbols: ['AAA', 'BBB', 'CCC'],
      currentWeights: { AAA: 0.1, BBB: 0.5, CCC: 0.4 },
      targetWeights: { AAA: 0.6, BBB: 0.3, CCC: 0.1 },
    }),
  )
  assert.deepEqual(summary, { buys: 1, sells: 2, holds: 0, buyNotional: 500, sellNotional: 500 })
})
