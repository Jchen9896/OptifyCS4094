import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { parseIbkrPositionsCsv } from '../../src/features/portfolio/ibkrCsv.ts'
import { parseSchwabPositionsCsv } from '../../src/features/portfolio/schwabCsv.ts'

const fixture = (name: string) =>
  readFileSync(new URL(`../../src/features/portfolio/fixtures/${name}`, import.meta.url), 'utf8')
const sample = fixture('ibkr-positions-example.csv').trimEnd()

test('imports quoted descriptions, fractional shares, weights, and cost basis', () => {
  const result = parseIbkrPositionsCsv('\uFEFF' + sample.replace(/\r?\n/g, '\r\n'))
  assert.deepEqual(result.holdings.map(({ symbol, quantity, weightPercent }) =>
    [symbol, quantity, weightPercent]), [['AAPL', 2.5, 60], ['MSFT', 1, 40]])
  assert.equal(result.holdings[0].name, 'Apple, Inc.')
  assert.equal(result.initialCapital, 850)
  assert.doesNotMatch(result.portfolioName, /U0000000/)
})

test('uses total market value when an included position lacks cost basis', () => {
  const result = parseIbkrPositionsCsv(sample.replace('"350"', '""'))
  assert.equal(result.initialCapital, 1000)
  assert.match(result.notes[0], /market value/)
})

test('excludes options, foreign currency, and shorts from totals', () => {
  const extra = [
    'U0000000,20261127,SUMMARY,OPT,USD,Long,AAPL,Option,1,50,30',
    'U0000000,20261127,SUMMARY,STK,CAD,Long,TEST,Foreign,1,50,30',
    'U0000000,20261127,SUMMARY,STK,USD,Short,TEST,Short,-1,-50,-30',
  ]
  const result = parseIbkrPositionsCsv([sample, ...extra].join('\n'))
  assert.equal(result.initialCapital, 850)
  assert.equal(result.holdings.length, 2)
  assert.match(result.notes.join(' '), /Skipped 3/)
  assert.throws(() => parseIbkrPositionsCsv([sample.split('\n')[0], ...extra].join('\n')), /No supported/)
})

test('rejects mixed reports, lot detail, duplicates, and malformed rows', () => {
  const last = sample.split('\n').at(-1)!
  for (const changed of [last.replace('U0000000', 'U0000001'), last.replace('20261127', '20261126')]) {
    assert.throws(() => parseIbkrPositionsCsv(`${sample}\n${changed}`), /one.*account.*one report date/)
  }
  assert.throws(() => parseIbkrPositionsCsv(sample.replace('SUMMARY', 'LOT')), /Summary level/)
  assert.throws(() => parseIbkrPositionsCsv(`${sample}\n${last}`), /Duplicate/)
  assert.throws(() => parseIbkrPositionsCsv(sample.replace('"2.5"', '"bad"')), /Invalid.*row/)
  assert.throws(() => parseIbkrPositionsCsv(sample.slice(0, -1)), /unclosed/)
  assert.throws(() => parseIbkrPositionsCsv('Symbol,Quantity\nAAPL,5'), /fields listed/)
})

test('the existing Schwab fixture still imports with the shared CSV reader', () => {
  const result = parseSchwabPositionsCsv(fixture('schwab-positions-example.csv'))
  assert.deepEqual(result.holdings.map(({ symbol, quantity }) => [symbol, quantity]), [['SPY', 10]])
  assert.equal(result.initialCapital, 4532.10)
})
