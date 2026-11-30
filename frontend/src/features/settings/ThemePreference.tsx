import { useEffect, useState } from 'react'
import { useUser } from '@clerk/react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { themeFromMetadata, type ThemePreference as Theme } from './themePreference.ts'

export function ThemeSync() {
  const { user } = useUser()
  useEffect(() => {
    document.documentElement.classList.toggle('dark', themeFromMetadata(user?.unsafeMetadata) === 'dark')
  }, [user?.id, user?.unsafeMetadata])
  return null
}

export function ThemePreferenceCard() {
  const { user } = useUser()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const selected = themeFromMetadata(user?.unsafeMetadata)

  async function choose(theme: Theme) {
    if (!user || busy || theme === selected) return
    setBusy(true)
    setError(null)
    try {
      await user.updateMetadata({ unsafeMetadata: { optifyTheme: theme } })
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save appearance.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Appearance</CardTitle>
        <CardDescription>Save a light or dark theme for this account.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex gap-2" role="group" aria-label="Appearance">
          {(['light', 'dark'] as const).map((theme) => (
            <Button
              key={theme}
              type="button"
              variant={selected === theme ? 'default' : 'outline'}
              aria-pressed={selected === theme}
              disabled={busy}
              onClick={() => void choose(theme)}
            >
              {theme === 'light' ? 'Light' : 'Dark'}
            </Button>
          ))}
        </div>
        {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
      </CardContent>
    </Card>
  )
}
