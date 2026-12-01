import { describe, expect, it } from 'vitest'
import { toPositionsDraft, type LivePositionsDraft } from '../../src/features/portfolio/liveBrokerageSources'
import { importFromSelection } from '../../src/features/portfolio/selectPositions'

function position(symbol: string, marketValue: number, quantity = 1) {
  return { symbol, name: symbol, quoteType: 'EQUITY', weightPercent: 0, quantity, marketValue }
}

const DRAFT: LivePositionsDraft = {
  portfolioName: 'Schwab ...1234',
  notes: ['Used the current market value.'],
  positions: [position('AAA', 600, 3), position('BBB', 300, 6), position('CCC', 100, 1)],
}

describe('importFromSelection', () => {
  it('keeps every position when all are chosen', () => {
    const result = importFromSelection(DRAFT, new Set(['AAA', 'BBB', 'CCC']))
    expect(result.initialCapital).toBe(1000)
    expect(result.holdings.map((row) => [row.symbol, row.weightPercent])).toEqual([
      ['AAA', 60],
      ['BBB', 30],
      ['CCC', 10],
    ])
    expect(result.notes).toEqual(DRAFT.notes)
  })

  it('rebuilds weights and the starting value for a subset', () => {
    const result = importFromSelection(DRAFT, new Set(['BBB', 'CCC']))
    expect(result.initialCapital).toBe(400)
    expect(result.holdings.map((row) => [row.symbol, row.weightPercent, row.quantity])).toEqual([
      ['BBB', 75, 6],
      ['CCC', 25, 1],
    ])
    expect(result.notes.at(-1)).toBe('Imported 2 of 3 positions from the account.')
  })

  it('keeps the weights at exactly 100 after rounding', () => {
    const draft = { ...DRAFT, positions: ['A', 'B', 'C'].map((symbol) => position(symbol, 100)) }
    const result = importFromSelection(draft, new Set(['A', 'B', 'C']))
    const total = result.holdings.reduce((sum, row) => sum + row.weightPercent, 0)
    expect(Math.round(total * 10000) / 10000).toBe(100)
  })

  it('gives an empty import when nothing is chosen', () => {
    const result = importFromSelection(DRAFT, new Set())
    expect(result.holdings).toEqual([])
    expect(result.initialCapital).toBe(0)
  })

  it('does not leak the market value into the holdings', () => {
    const [row] = importFromSelection(DRAFT, new Set(['AAA'])).holdings
    expect('marketValue' in row).toBe(false)
  })
})

describe('toPositionsDraft', () => {
  it('maps the server fields to the page fields', () => {
    const draft = toPositionsDraft({
      portfolio_name: 'Schwab ...1234',
      initial_capital: 1000,
      holdings: [
        { symbol: 'VOO', name: 'Vanguard', quote_type: 'ETF', weight_percent: 100, quantity: 2, market_value: 1000 },
      ],
      notes: ['note'],
    })
    expect(draft.positions[0]).toEqual({
      symbol: 'VOO',
      name: 'Vanguard',
      quoteType: 'ETF',
      weightPercent: 100,
      quantity: 2,
      marketValue: 1000,
    })
  })
})
