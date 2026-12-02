import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import {
  BROKERAGE_OPTIONS,
  parseBrokeragePositionsCsv,
  type BrokerageId,
  type BrokerageImportResult,
} from './brokerageImport.ts'
import {
  LIVE_BROKERAGE_SOURCES,
  type LiveAccount,
  type LiveBrokerageSource,
  type LivePositionsDraft,
} from './liveBrokerageSources.ts'
import { importFromSelection } from './selectPositions.ts'

export type BrokerageImportCardProps = {
  isSignedIn: boolean
  getToken: () => Promise<string | null>
  /** Notes from the last import. The page owns them so it can clear them. */
  notes: string[]
  onImported: (result: BrokerageImportResult) => void
  sources?: LiveBrokerageSource[]
}

type ConnectedAccount = { key: string; source: LiveBrokerageSource; account: LiveAccount }

type LoadedPositions = { title: string; draft: LivePositionsDraft }

type AccountsState =
  | { status: 'loading' }
  | { status: 'ready'; accounts: ConnectedAccount[] }

const MONEY = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })

function errorText(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback
}

async function listConnectedAccounts(
  sources: LiveBrokerageSource[],
  token: string,
): Promise<ConnectedAccount[]> {
  const results = await Promise.allSettled(sources.map((source) => source.listAccounts(token)))
  return results.flatMap((result, index) => {
    if (result.status !== 'fulfilled') return []
    const source = sources[index]
    return result.value.map((account) => ({
      key: `${source.brokerage}:${account.id}`,
      source,
      account,
    }))
  })
}

function accountText({ source, account }: ConnectedAccount): string {
  return `${source.label} ${account.label}`
}

export default function BrokerageImportCard({
  isSignedIn,
  getToken,
  notes,
  onImported,
  sources = LIVE_BROKERAGE_SOURCES,
}: BrokerageImportCardProps) {
  // Clerk may hand back a new getToken function on each render. Keep the latest one in a ref
  // so the account list loads once, not on every render.
  const getTokenRef = useRef(getToken)
  useEffect(() => {
    getTokenRef.current = getToken
  })

  const [accountsState, setAccountsState] = useState<AccountsState>({ status: 'loading' })
  const [accountKey, setAccountKey] = useState('')
  const [loaded, setLoaded] = useState<LoadedPositions | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [csvBrokerage, setCsvBrokerage] = useState<BrokerageId>('schwab')
  const csvInputRef = useRef<HTMLInputElement>(null)
  const csvAvailable = BROKERAGE_OPTIONS.find((option) => option.id === csvBrokerage)?.csvImport === true

  useEffect(() => {
    if (!isSignedIn) return
    let cancelled = false
    ;(async () => {
      let accounts: ConnectedAccount[] = []
      try {
        const token = await getTokenRef.current()
        if (token) accounts = await listConnectedAccounts(sources, token)
      } catch {
        accounts = []
      }
      if (cancelled) return
      setAccountsState({ status: 'ready', accounts })
      setAccountKey((current) =>
        accounts.some((row) => row.key === current) ? current : (accounts[0]?.key ?? ''),
      )
    })()
    return () => {
      cancelled = true
    }
  }, [isSignedIn, sources])

  const accounts = accountsState.status === 'ready' ? accountsState.accounts : []
  const chosenAccount = accounts.find((row) => row.key === accountKey) ?? null
  const positions = loaded?.draft.positions ?? []
  const allSelected = positions.length > 0 && selected.size === positions.length

  async function handleLoadPositions() {
    if (!chosenAccount) return
    setBusy(true)
    setError(null)
    try {
      const token = await getTokenRef.current()
      if (!token) throw new Error('Sign in again to read your brokerage account.')
      const draft = await chosenAccount.source.loadPositions(token, chosenAccount.account.id)
      setLoaded({ title: accountText(chosenAccount), draft })
      setSelected(new Set(draft.positions.map((position) => position.symbol)))
    } catch (caught) {
      setLoaded(null)
      setError(errorText(caught, 'Could not read the brokerage account.'))
    } finally {
      setBusy(false)
    }
  }

  function handleToggle(symbol: string, checked: boolean) {
    setSelected((current) => {
      const next = new Set(current)
      if (checked) next.add(symbol)
      else next.delete(symbol)
      return next
    })
  }

  function handleToggleAll(checked: boolean) {
    setSelected(new Set(checked ? positions.map((position) => position.symbol) : []))
  }

  function handleUseSelected() {
    if (!loaded) return
    setError(null)
    onImported(importFromSelection(loaded.draft, selected))
    setLoaded(null)
  }

  async function handleCsv(file: File) {
    setError(null)
    try {
      onImported(parseBrokeragePositionsCsv(csvBrokerage, await file.text()))
    } catch (caught) {
      setError(errorText(caught, 'Could not import the brokerage CSV file.'))
    } finally {
      if (csvInputRef.current) csvInputRef.current.value = ''
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Import from a brokerage (optional)</CardTitle>
        <CardDescription>
          Read your positions from a connected account, or upload a CSV export. Choose only some
          positions to build more than one portfolio from the same account.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <section className="space-y-2" aria-label="Connected accounts">
          <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
            Connected accounts
          </p>
          {!isSignedIn ? (
            <p className="text-sm text-muted-foreground">
              <Link to="/login" className="underline">
                Sign in
              </Link>{' '}
              to read positions from a connected brokerage account.
            </p>
          ) : accountsState.status === 'loading' ? (
            <p className="text-sm text-muted-foreground">Checking your brokerage connections…</p>
          ) : accounts.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No brokerage account is connected. Connect one in{' '}
              <Link to="/settings" className="underline">
                Settings
              </Link>
              , or upload a CSV below.
            </p>
          ) : (
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <Select value={accountKey} onValueChange={(value) => setAccountKey(value ?? '')}>
                <SelectTrigger className="h-9 min-w-[16rem] flex-1" aria-label="Brokerage account">
                  <SelectValue placeholder="Choose an account" />
                </SelectTrigger>
                <SelectContent>
                  {accounts.map((row) => (
                    <SelectItem key={row.key} value={row.key}>
                      {accountText(row)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                type="button"
                variant="outline"
                className="h-9 shrink-0"
                disabled={busy || !chosenAccount}
                onClick={() => void handleLoadPositions()}
              >
                {busy ? 'Reading account…' : 'Load positions'}
              </Button>
            </div>
          )}
        </section>

        {loaded && (
          <section className="space-y-3 rounded-lg border p-3" aria-label="Choose positions">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="text-sm font-medium">{loaded.title}</p>
              <p className="text-xs text-muted-foreground">
                {positions.length} {positions.length === 1 ? 'position' : 'positions'} found
              </p>
            </div>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-10">
                    <Checkbox
                      aria-label="Select all positions"
                      checked={allSelected ? true : selected.size > 0 ? 'indeterminate' : false}
                      onCheckedChange={(checked) => handleToggleAll(checked === true)}
                    />
                  </TableHead>
                  <TableHead>Position</TableHead>
                  <TableHead className="text-right">Value</TableHead>
                  <TableHead className="text-right">Of account</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {positions.map((position) => (
                  <TableRow key={position.symbol}>
                    <TableCell>
                      <Checkbox
                        aria-label={`Include ${position.symbol}`}
                        checked={selected.has(position.symbol)}
                        onCheckedChange={(checked) => handleToggle(position.symbol, checked === true)}
                      />
                    </TableCell>
                    <TableCell>
                      <span className="font-medium">{position.symbol}</span>
                      {position.name !== position.symbol && (
                        <span className="ml-2 text-muted-foreground">{position.name}</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {MONEY.format(position.marketValue)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{position.weightPercent}%</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs text-muted-foreground">
                {selected.size < 2
                  ? 'Choose at least two positions to make a portfolio.'
                  : `${selected.size} of ${positions.length} chosen. Weights and the starting value use only these positions.`}
              </p>
              <div className="flex gap-2">
                <Button type="button" variant="ghost" onClick={() => setLoaded(null)}>
                  Cancel
                </Button>
                <Button type="button" disabled={selected.size === 0} onClick={handleUseSelected}>
                  Use {selected.size} {selected.size === 1 ? 'position' : 'positions'}
                </Button>
              </div>
            </div>
          </section>
        )}

        <section className="space-y-2" aria-label="CSV import">
          <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
            Or upload a CSV export
          </p>
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <Select value={csvBrokerage} onValueChange={(value) => setCsvBrokerage(value as BrokerageId)}>
              <SelectTrigger className="h-9 min-w-[16rem] flex-1" aria-label="CSV format">
                <SelectValue placeholder="Choose a brokerage" />
              </SelectTrigger>
              <SelectContent>
                {BROKERAGE_OPTIONS.map((option) => (
                  <SelectItem key={option.id} value={option.id} disabled={!option.csvImport}>
                    {option.csvImport ? option.label : `${option.label} (coming soon)`}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <input
              ref={csvInputRef}
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              aria-label="CSV file"
              onChange={(event) => {
                const file = event.target.files?.[0]
                if (file) void handleCsv(file)
              }}
            />
            <Button
              type="button"
              variant="outline"
              className="h-9 shrink-0"
              disabled={!csvAvailable}
              onClick={() => csvInputRef.current?.click()}
            >
              Upload CSV
            </Button>
          </div>
        </section>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {notes.length > 0 && (
          <Alert>
            <AlertDescription>
              <ul className="list-disc space-y-1 pl-4">
                {notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
        )}
      </CardContent>
    </Card>
  )
}
