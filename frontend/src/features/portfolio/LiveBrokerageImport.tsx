import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { ApiError } from '@/lib/apiClient'
import type { SchwabAccountSummary } from '../trade/tradeApi.ts'
import type { BrokerageImportResult } from './brokerageImport.ts'
import { liveBrokerageApi, type LiveBrokerageApi } from './liveBrokerageApi.ts'

export type LiveBrokerageImportProps = {
  getToken: () => Promise<string | null>
  onImported: (result: BrokerageImportResult) => void
  api?: LiveBrokerageApi
}

type AccountsState =
  | { status: 'loading' }
  | { status: 'ready'; accounts: SchwabAccountSummary[] }
  | { status: 'unavailable' }

function accountLabel(account: SchwabAccountSummary): string {
  return `Account ${account.account_number}`
}

function importErrorText(caught: unknown): string {
  if (caught instanceof ApiError) return caught.message
  if (caught instanceof Error) return caught.message
  return 'Could not import the Schwab account.'
}

export default function LiveBrokerageImport({
  getToken,
  onImported,
  api = liveBrokerageApi,
}: LiveBrokerageImportProps) {
  const [state, setState] = useState<AccountsState>({ status: 'loading' })
  const [accountHash, setAccountHash] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Clerk may hand back a new getToken function on each render. Keep the latest one in a ref
  // so the account list loads once, not on every render.
  const getTokenRef = useRef(getToken)
  useEffect(() => {
    getTokenRef.current = getToken
  })

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const token = await getTokenRef.current()
        if (!token) throw new Error('No session token.')
        const accounts = await api.listAccounts(token)
        if (cancelled) return
        setState({ status: 'ready', accounts })
        setAccountHash(accounts[0]?.account_hash ?? '')
      } catch {
        if (!cancelled) setState({ status: 'unavailable' })
      }
    })()
    return () => {
      cancelled = true
    }
  }, [api])

  async function handleImport() {
    setBusy(true)
    setError(null)
    try {
      const token = await getTokenRef.current()
      if (!token) throw new Error('Sign in again to import from Schwab.')
      onImported(await api.importAccount(token, accountHash))
    } catch (caught) {
      setError(importErrorText(caught))
    } finally {
      setBusy(false)
    }
  }

  if (state.status === 'loading') {
    return <p className="text-xs text-muted-foreground">Checking your Schwab connection…</p>
  }

  if (state.status === 'unavailable' || state.accounts.length === 0) {
    return (
      <p className="text-xs text-muted-foreground">
        Connect Charles Schwab in{' '}
        <Link to="/settings" className="underline">
          Settings
        </Link>{' '}
        to import your live positions without a CSV file.
      </p>
    )
  }

  return (
    <div className="space-y-2">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {state.accounts.length > 1 && (
          <Select value={accountHash} onValueChange={(value) => setAccountHash(value ?? '')}>
            <SelectTrigger className="h-9 min-w-0 flex-1" aria-label="Schwab account">
              <SelectValue placeholder="Choose an account" />
            </SelectTrigger>
            <SelectContent>
              {state.accounts.map((account) => (
                <SelectItem key={account.account_hash} value={account.account_hash}>
                  {accountLabel(account)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        <Button
          type="button"
          className="h-9 shrink-0"
          disabled={busy || !accountHash}
          onClick={() => void handleImport()}
        >
          {busy ? 'Importing…' : 'Import from Schwab account'}
        </Button>
      </div>
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
    </div>
  )
}
