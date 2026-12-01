// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import LiveBrokerageImport from '../../src/features/portfolio/LiveBrokerageImport'
import {
  toImportResult,
  type LiveBrokerageApi,
} from '../../src/features/portfolio/liveBrokerageApi'
import { ApiError } from '../../src/lib/apiClient'

afterEach(cleanup)

const IMPORTED = {
  portfolioName: 'Schwab ...1234',
  initialCapital: 5000,
  holdings: [],
  notes: [],
}

function renderImport(api: Partial<LiveBrokerageApi>, onImported = vi.fn()) {
  const fullApi: LiveBrokerageApi = {
    listAccounts: vi.fn().mockResolvedValue([]),
    importAccount: vi.fn().mockResolvedValue(IMPORTED),
    ...api,
  }
  render(
    <MemoryRouter>
      <LiveBrokerageImport getToken={async () => 'token'} onImported={onImported} api={fullApi} />
    </MemoryRouter>,
  )
  return { fullApi, onImported }
}

describe('live brokerage import', () => {
  it('points the user to Settings when Schwab is not connected', async () => {
    renderImport({ listAccounts: vi.fn().mockRejectedValue(new Error('no credentials')) })
    expect(await screen.findByRole('link', { name: 'Settings' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /import from schwab/i })).toBeNull()
  })

  it('imports the first account and hands the draft to the page', async () => {
    const { fullApi, onImported } = renderImport({
      listAccounts: vi
        .fn()
        .mockResolvedValue([{ account_number: '****1234', account_hash: 'hash-1' }]),
    })
    fireEvent.click(await screen.findByRole('button', { name: /import from schwab/i }))
    await waitFor(() => expect(onImported).toHaveBeenCalledWith(IMPORTED))
    expect(fullApi.importAccount).toHaveBeenCalledWith('token', 'hash-1')
  })

  it('shows the server message when the import fails', async () => {
    renderImport({
      listAccounts: vi
        .fn()
        .mockResolvedValue([{ account_number: '****1234', account_hash: 'hash-1' }]),
      importAccount: vi
        .fn()
        .mockRejectedValue(new ApiError('Nothing to import.', 'schwab_no_importable_positions', 422)),
    })
    fireEvent.click(await screen.findByRole('button', { name: /import from schwab/i }))
    expect(await screen.findByText('Nothing to import.')).toBeTruthy()
  })
})

describe('toImportResult', () => {
  it('maps the server fields to the page fields', () => {
    const result = toImportResult({
      portfolio_name: 'Schwab ...1234',
      initial_capital: 1000,
      holdings: [
        { symbol: 'VOO', name: 'Vanguard', quote_type: 'ETF', weight_percent: 100, quantity: 2 },
      ],
      notes: ['note'],
    })
    expect(result.holdings[0]).toEqual({
      symbol: 'VOO',
      name: 'Vanguard',
      quoteType: 'ETF',
      weightPercent: 100,
      quantity: 2,
    })
    expect(result.initialCapital).toBe(1000)
  })
})
