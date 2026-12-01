import { fetchJson } from '../../lib/apiClient.ts'
import { listSchwabTradeAccounts, type SchwabAccountSummary } from '../trade/tradeApi.ts'
import type { BrokerageImportResult } from './brokerageImport.ts'

type ImportedHoldingWire = {
  symbol: string
  name: string
  quote_type: string
  weight_percent: number
  quantity: number
}

type SchwabImportWire = {
  portfolio_name: string
  initial_capital: number
  holdings: ImportedHoldingWire[]
  notes: string[]
}

export type LiveBrokerageApi = {
  listAccounts: (token: string) => Promise<SchwabAccountSummary[]>
  importAccount: (token: string, accountHash: string) => Promise<BrokerageImportResult>
}

export function toImportResult(wire: SchwabImportWire): BrokerageImportResult {
  return {
    portfolioName: wire.portfolio_name,
    initialCapital: wire.initial_capital,
    holdings: wire.holdings.map((row) => ({
      symbol: row.symbol,
      name: row.name,
      quoteType: row.quote_type,
      weightPercent: row.weight_percent,
      quantity: row.quantity,
    })),
    notes: wire.notes,
  }
}

export async function importSchwabPortfolio(
  token: string,
  accountHash: string,
): Promise<BrokerageImportResult> {
  const wire = await fetchJson<SchwabImportWire>(
    `/api/trade/schwab/accounts/${encodeURIComponent(accountHash)}/positions`,
    { headers: { Authorization: `Bearer ${token}` } },
  )
  return toImportResult(wire)
}

export const liveBrokerageApi: LiveBrokerageApi = {
  listAccounts: listSchwabTradeAccounts,
  importAccount: importSchwabPortfolio,
}
