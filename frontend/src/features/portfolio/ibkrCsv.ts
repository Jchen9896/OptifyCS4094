import { parseCsvRows } from './schwabCsv.ts'
import { TARGET_WEIGHT_TOTAL, type Holding } from './types.ts'

const REQUIRED_FIELDS = {
  account: ['accountid', 'clientaccountid'],
  date: ['reportdate'],
  detail: ['levelofdetail'],
  asset: ['assetclass', 'assetcategory'],
  currency: ['currency', 'currencyprimary'],
  side: ['side'],
  symbol: ['symbol'],
  quantity: ['quantity', 'position'],
  value: ['positionvalue'],
}

function decimal(value: string): number {
  return /^-?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value) ? Number(value) : NaN
}

export function parseIbkrPositionsCsv(text: string) {
  const [headers, ...rows] = parseCsvRows(text.replace(/^\uFEFF/, ''), true)
  const columns = (headers ?? []).map((header) => header.toLowerCase().replace(/\s+/g, ''))
  const indices = Object.fromEntries(
    Object.entries(REQUIRED_FIELDS).map(([name, aliases]) => [
      name, columns.findIndex((column) => aliases.includes(column)),
    ]),
  )
  if (Object.values(indices).includes(-1) || new Set(columns).size !== columns.length) {
    throw new Error('Use an Interactive Brokers Open Positions CSV with the fields listed in the README.')
  }

  const descriptionIndex = columns.indexOf('description')
  const costIndex = columns.indexOf('costbasismoney')
  const holdings: Holding[] = []
  const symbols = new Set<string>()
  const values: number[] = []
  let reportKey: string | undefined
  let costTotal = 0
  let missingCost = false
  let skipped = 0
  for (const [index, row] of rows.entries()) {
    const invalidRow = () => new Error(`Invalid Interactive Brokers position in data row ${index + 1}.`)
    if (row.length !== columns.length) throw invalidRow()
    const field = (name: keyof typeof REQUIRED_FIELDS) => row[indices[name]]
    const account = field('account')
    const date = field('date')
    if (!account || !/^(?:\d{8}|\d{4}-\d{2}-\d{2})$/.test(date)) throw invalidRow()
    const key = JSON.stringify([account, date])
    if (reportKey !== undefined && key !== reportKey) {
      throw new Error('Export positions for one Interactive Brokers account and one report date.')
    }
    reportKey = key
    if (field('detail').toUpperCase() !== 'SUMMARY') {
      throw new Error('Export Interactive Brokers Open Positions at Summary level.')
    }
    const asset = field('asset').toUpperCase()
    const side = field('side').toUpperCase()
    if (!asset || !field('currency') || (side !== 'LONG' && side !== 'SHORT')) throw invalidRow()
    if (!['STK', 'ETF'].includes(asset) || field('currency').toUpperCase() !== 'USD' || side === 'SHORT') {
      skipped += 1
      continue
    }

    const symbol = field('symbol').toUpperCase()
    const quantity = decimal(field('quantity'))
    const value = decimal(field('value'))
    if (!/^[A-Z0-9.\-]{1,15}$/.test(symbol) || !Number.isFinite(quantity) || quantity <= 0 ||
      !Number.isFinite(value) || value <= 0) throw invalidRow()
    if (symbols.has(symbol)) throw new Error(`Duplicate Interactive Brokers summary position for ${symbol}.`)
    symbols.add(symbol)
    holdings.push({ symbol, name: row[descriptionIndex] || symbol, quoteType: asset === 'ETF' ? 'ETF' : null, quantity, weightPercent: 0 })
    values.push(value)
    const cost = decimal(row[costIndex] ?? '')
    if (Number.isFinite(cost) && cost > 0) costTotal += cost
    else missingCost = true
  }

  if (!holdings.length) throw new Error('No supported long USD stock or ETF positions were found.')
  const marketTotal = values.reduce((sum, value) => sum + value, 0)
  if (!Number.isFinite(marketTotal) || !Number.isFinite(costTotal)) {
    throw new Error('Interactive Brokers position totals are too large.')
  }
  let largest = 0
  holdings.forEach((holding, index) => {
    holding.weightPercent = Number((values[index] / marketTotal * TARGET_WEIGHT_TOTAL).toFixed(4))
    if (values[index] > values[largest]) largest = index
  })
  const roundedTotal = holdings.reduce((sum, holding) => sum + holding.weightPercent, 0)
  holdings[largest].weightPercent = Number(
    (holdings[largest].weightPercent + TARGET_WEIGHT_TOTAL - roundedTotal).toFixed(4),
  )

  const notes = [missingCost
    ? 'Initial portfolio value uses market value because some positions lack a usable cost basis.'
    : 'Initial portfolio value uses the total cost basis of the imported positions.']
  if (skipped) notes.push(`Skipped ${skipped} unsupported positions (asset type, currency, or short position).`)
  return { portfolioName: 'Interactive Brokers portfolio', initialCapital: missingCost ? marketTotal : costTotal, holdings, notes }
}
