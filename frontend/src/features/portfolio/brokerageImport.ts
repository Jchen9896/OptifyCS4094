import { parseIbkrPositionsCsv } from './ibkrCsv.ts'
import { parseSchwabPositionsCsv } from './schwabCsv.ts'
import type { Holding } from './types.ts'

export type BrokerageId = 'schwab' | 'interactive_brokers' | 'alpaca' | 'etrade'

export type BrokerageImportResult = {
  portfolioName: string
  initialCapital: number
  holdings: Holding[]
  notes: string[]
}

export type BrokerageOption = {
  id: BrokerageId
  label: string
  available: boolean
  csvImport: boolean
}

export const BROKERAGE_OPTIONS: BrokerageOption[] = [
  { id: 'schwab', label: 'Charles Schwab', available: true, csvImport: true },
  { id: 'interactive_brokers', label: 'Interactive Brokers', available: false, csvImport: true },
  { id: 'alpaca', label: 'Alpaca', available: false, csvImport: false },
  { id: 'etrade', label: 'E*TRADE', available: false, csvImport: false },
]

export function parseBrokeragePositionsCsv(
  brokerage: BrokerageId,
  text: string,
): BrokerageImportResult {
  switch (brokerage) {
    case 'schwab': {
      const imported = parseSchwabPositionsCsv(text)
      return {
        portfolioName: imported.portfolioName,
        initialCapital: imported.initialCapital,
        holdings: imported.holdings,
        notes: imported.notes,
      }
    }
    case 'interactive_brokers':
      return parseIbkrPositionsCsv(text)
    case 'alpaca':
    case 'etrade':
      throw new Error('This brokerage import is not available yet.')
    default:
      throw new Error('Choose a brokerage before importing a CSV.')
  }
}
