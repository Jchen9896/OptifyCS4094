import { fetchJson } from '../../lib/apiClient.ts'
import { listSchwabTradeAccounts } from '../trade/tradeApi.ts'
import type { BrokerageId } from './brokerageImport.ts'
import type { Holding } from './types.ts'

/** A position read from a live account. It is a holding plus its dollar value. */
export type LivePosition = Holding & { marketValue: number }

export type LiveAccount = {
  id: string
  /** Short text for the picker, for example "••••1234". */
  label: string
}

export type LivePositionsDraft = {
  portfolioName: string
  positions: LivePosition[]
  notes: string[]
}

/** One brokerage that can be read live. Add an entry to LIVE_BROKERAGE_SOURCES for the next one. */
export type LiveBrokerageSource = {
  brokerage: BrokerageId
  label: string
  listAccounts: (token: string) => Promise<LiveAccount[]>
  loadPositions: (token: string, accountId: string) => Promise<LivePositionsDraft>
}

type PositionWire = {
  symbol: string
  name: string
  quote_type: string
  weight_percent: number
  quantity: number
  market_value: number
}

type PositionsWire = {
  portfolio_name: string
  initial_capital: number
  holdings: PositionWire[]
  notes: string[]
}

function maskAccountNumber(value: string): string {
  const cleaned = value.trim()
  return cleaned.length <= 4 ? cleaned : `••••${cleaned.slice(-4)}`
}

export function toPositionsDraft(wire: PositionsWire): LivePositionsDraft {
  return {
    portfolioName: wire.portfolio_name,
    notes: wire.notes,
    positions: wire.holdings.map((row) => ({
      symbol: row.symbol,
      name: row.name,
      quoteType: row.quote_type,
      weightPercent: row.weight_percent,
      quantity: row.quantity,
      marketValue: row.market_value,
    })),
  }
}

export const schwabSource: LiveBrokerageSource = {
  brokerage: 'schwab',
  label: 'Charles Schwab',
  async listAccounts(token) {
    const accounts = await listSchwabTradeAccounts(token)
    return accounts.map((row) => ({ id: row.account_hash, label: maskAccountNumber(row.account_number) }))
  },
  async loadPositions(token, accountId) {
    const wire = await fetchJson<PositionsWire>(
      `/api/trade/schwab/accounts/${encodeURIComponent(accountId)}/positions`,
      { headers: { Authorization: `Bearer ${token}` } },
    )
    return toPositionsDraft(wire)
  },
}

export const LIVE_BROKERAGE_SOURCES: LiveBrokerageSource[] = [schwabSource]
