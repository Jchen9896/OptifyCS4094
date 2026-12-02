// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import TradeConfirmDialog, {
  type TradeConfirmDialogProps,
} from '../../src/features/trade/TradeConfirmDialog'

afterEach(cleanup)

function renderDialog(overrides: Partial<TradeConfirmDialogProps> = {}) {
  const props: TradeConfirmDialogProps = {
    open: true,
    destination: 'Charles Schwab ••••1234',
    orderCount: 3,
    buyText: '$1,000.00',
    sellText: '$900.00',
    cashNeededText: null,
    busy: false,
    onConfirm: vi.fn(),
    onCancel: vi.fn(),
    ...overrides,
  }
  render(<TradeConfirmDialog {...props} />)
  return props
}

describe('trade confirmation dialog', () => {
  it('shows nothing while closed so no order can be sent', () => {
    renderDialog({ open: false })
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('names the destination, order count, and totals', () => {
    renderDialog()
    expect(screen.getByText('Send 3 live orders?')).toBeTruthy()
    expect(screen.getByText(/Charles Schwab ••••1234/)).toBeTruthy()
    expect(screen.getByText('$1,000.00')).toBeTruthy()
    expect(screen.getByText('$900.00')).toBeTruthy()
  })

  it('sends only after the confirm button is pressed', () => {
    const props = renderDialog()
    expect(props.onConfirm).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Send 3 orders' }))
    expect(props.onConfirm).toHaveBeenCalledTimes(1)
  })

  it('cancels without sending', () => {
    const props = renderDialog()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(props.onCancel).toHaveBeenCalledTimes(1)
    expect(props.onConfirm).not.toHaveBeenCalled()
  })

  it('warns when buys cost more than sells return', () => {
    renderDialog({ cashNeededText: '$250.00' })
    expect(screen.getByText(/\$250\.00 more than the sells return/)).toBeTruthy()
  })

  it('shows no cash warning when sells cover the buys', () => {
    renderDialog()
    expect(screen.queryByText(/more than the sells return/)).toBeNull()
  })

  it('locks both buttons while orders are sending', () => {
    renderDialog({ busy: true })
    expect(screen.getByRole('button', { name: 'Cancel' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Sending…' }).hasAttribute('disabled')).toBe(true)
  })

  it('uses the singular for one order', () => {
    renderDialog({ orderCount: 1 })
    expect(screen.getByText('Send 1 live order?')).toBeTruthy()
  })
})
