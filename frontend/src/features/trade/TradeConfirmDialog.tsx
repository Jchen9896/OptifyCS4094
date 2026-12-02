import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

export type TradeConfirmDialogProps = {
  open: boolean
  destination: string
  orderCount: number
  buyText: string
  sellText: string
  /** Formatted extra cash the plan needs, or null when sells cover the buys. */
  cashNeededText: string | null
  busy: boolean
  onConfirm: () => void
  onCancel: () => void
}

/** Last check before real market orders go to the brokerage. */
export default function TradeConfirmDialog({
  open,
  destination,
  orderCount,
  buyText,
  sellText,
  cashNeededText,
  busy,
  onConfirm,
  onCancel,
}: TradeConfirmDialogProps) {
  const noun = orderCount === 1 ? 'order' : 'orders'
  return (
    <Dialog open={open} onOpenChange={(next) => !next && !busy && onCancel()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Send {orderCount} live {noun}?</DialogTitle>
          <DialogDescription>
            These are real market orders. They go to {destination} and fill at the market
            price. You cannot undo them here.
          </DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="text-muted-foreground">Estimated buys</dt>
          <dd className="text-right tabular-nums">{buyText}</dd>
          <dt className="text-muted-foreground">Estimated sells</dt>
          <dd className="text-right tabular-nums">{sellText}</dd>
        </dl>
        {cashNeededText && (
          <Alert variant="destructive">
            <AlertDescription>
              Buys cost about {cashNeededText} more than the sells return. Make sure the account
              has this cash, or the broker can reject some buys.
            </AlertDescription>
          </Alert>
        )}
        <DialogFooter>
          <Button type="button" variant="outline" disabled={busy} onClick={onCancel}>
            Cancel
          </Button>
          <Button type="button" disabled={busy} onClick={onConfirm}>
            {busy ? 'Sending…' : `Send ${orderCount} ${noun}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
