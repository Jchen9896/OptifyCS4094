// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import BrokerageImportCard from '../../src/features/portfolio/BrokerageImportCard'
import type {
  LiveBrokerageSource,
  LivePositionsDraft,
} from '../../src/features/portfolio/liveBrokerageSources'
import { ApiError } from '../../src/lib/apiClient'

afterEach(cleanup)

function position(symbol: string, marketValue: number) {
  return { symbol, name: symbol, quoteType: 'EQUITY', weightPercent: 0, quantity: 2, marketValue }
}

const DRAFT: LivePositionsDraft = {
  portfolioName: 'Schwab ...1234',
  notes: [],
  positions: [position('AAA', 600), position('BBB', 300), position('CCC', 100)],
}

function fakeSource(overrides: Partial<LiveBrokerageSource> = {}): LiveBrokerageSource {
  return {
    brokerage: 'schwab',
    label: 'Charles Schwab',
    listAccounts: vi.fn().mockResolvedValue([{ id: 'hash-1', label: '••••1234' }]),
    loadPositions: vi.fn().mockResolvedValue(DRAFT),
    ...overrides,
  }
}

function renderCard(sources: LiveBrokerageSource[], isSignedIn = true) {
  const onImported = vi.fn()
  render(
    <MemoryRouter>
      <BrokerageImportCard
        isSignedIn={isSignedIn}
        getToken={async () => 'token'}
        notes={[]}
        onImported={onImported}
        sources={sources}
      />
    </MemoryRouter>,
  )
  return onImported
}

describe('brokerage import card', () => {
  it('asks a signed-out user to sign in', () => {
    renderCard([fakeSource()], false)
    expect(screen.getByRole('link', { name: 'Sign in' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Load positions' })).toBeNull()
  })

  it('points to Settings when no brokerage is connected', async () => {
    renderCard([fakeSource({ listAccounts: vi.fn().mockRejectedValue(new Error('no credentials')) })])
    expect(await screen.findByRole('link', { name: 'Settings' })).toBeTruthy()
  })

  it('lists accounts from every connected brokerage and skips one that fails', async () => {
    const other = fakeSource({
      brokerage: 'alpaca',
      label: 'Alpaca',
      listAccounts: vi.fn().mockRejectedValue(new Error('not connected')),
    })
    const schwab = fakeSource()
    renderCard([other, schwab])
    expect(await screen.findByRole('button', { name: 'Load positions' })).toBeTruthy()
    expect(screen.getAllByText('Charles Schwab ••••1234').length).toBeGreaterThan(0)
  })

  it('imports only the positions the user keeps ticked', async () => {
    const source = fakeSource()
    const onImported = renderCard([source])
    fireEvent.click(await screen.findByRole('button', { name: 'Load positions' }))
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Include AAA' }))
    expect(source.loadPositions).toHaveBeenCalledWith('token', 'hash-1')

    fireEvent.click(screen.getByRole('button', { name: 'Use 2 positions' }))

    const result = onImported.mock.calls[0][0]
    expect(result.initialCapital).toBe(400)
    expect(result.holdings.map((row: { symbol: string }) => row.symbol)).toEqual(['BBB', 'CCC'])
    expect(screen.queryByRole('region', { name: 'Choose positions' })).toBeNull()
  })

  it('selects all and clears all positions from the header box', async () => {
    renderCard([fakeSource()])
    fireEvent.click(await screen.findByRole('button', { name: 'Load positions' }))
    const all = await screen.findByRole('checkbox', { name: 'Select all positions' })
    fireEvent.click(all)
    expect(screen.getByRole('button', { name: 'Use 0 positions' }).hasAttribute('disabled')).toBe(true)
    fireEvent.click(all)
    expect(screen.getByRole('button', { name: 'Use 3 positions' })).toBeTruthy()
  })

  it('shows the server message when the account cannot be read', async () => {
    renderCard([
      fakeSource({
        loadPositions: vi
          .fn()
          .mockRejectedValue(new ApiError('Nothing to import.', 'schwab_no_importable_positions', 422)),
      }),
    ])
    fireEvent.click(await screen.findByRole('button', { name: 'Load positions' }))
    await waitFor(() => expect(screen.getByText('Nothing to import.')).toBeTruthy())
  })

  it('lets the user cancel without changing the portfolio form', async () => {
    const onImported = renderCard([fakeSource()])
    fireEvent.click(await screen.findByRole('button', { name: 'Load positions' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(onImported).not.toHaveBeenCalled()
    expect(screen.queryByRole('region', { name: 'Choose positions' })).toBeNull()
  })
})
