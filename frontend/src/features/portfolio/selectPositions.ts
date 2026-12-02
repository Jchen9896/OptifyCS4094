import type { BrokerageImportResult } from './brokerageImport.ts'
import type { LivePositionsDraft } from './liveBrokerageSources.ts'

const WEIGHT_DIGITS = 4

function roundTo(value: number, digits: number): number {
  const factor = 10 ** digits
  return Math.round(value * factor) / factor
}

/**
 * Build the import for the chosen symbols only. Weights and the starting value come from the
 * market value of the chosen positions, so a subset of an account is a complete portfolio.
 */
export function importFromSelection(
  draft: LivePositionsDraft,
  selectedSymbols: ReadonlySet<string>,
): BrokerageImportResult {
  const chosen = draft.positions.filter((position) => selectedSymbols.has(position.symbol))
  const total = chosen.reduce((sum, position) => sum + position.marketValue, 0)
  const holdings = chosen.map(({ marketValue, ...holding }) => ({
    ...holding,
    weightPercent: total > 0 ? roundTo((marketValue / total) * 100, WEIGHT_DIGITS) : 0,
  }))
  if (holdings.length > 0) {
    // Rounding can leave the total off by a hair. Put the difference on the first holding.
    const gap = 100 - holdings.reduce((sum, holding) => sum + holding.weightPercent, 0)
    holdings[0] = { ...holdings[0], weightPercent: roundTo(holdings[0].weightPercent + gap, WEIGHT_DIGITS) }
  }
  const notes =
    chosen.length < draft.positions.length
      ? [...draft.notes, `Imported ${chosen.length} of ${draft.positions.length} positions from the account.`]
      : draft.notes
  return {
    portfolioName: draft.portfolioName,
    initialCapital: roundTo(total, 2),
    holdings,
    notes,
  }
}
