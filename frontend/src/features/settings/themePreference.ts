export type ThemePreference = 'light' | 'dark'

export function themeFromMetadata(metadata: unknown): ThemePreference {
  if (!metadata || typeof metadata !== 'object') return 'light'
  return (metadata as Record<string, unknown>).optifyTheme === 'dark' ? 'dark' : 'light'
}
