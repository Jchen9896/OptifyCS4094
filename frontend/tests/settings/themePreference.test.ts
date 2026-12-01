import assert from 'node:assert/strict'
import test from 'node:test'
import { themeFromMetadata } from '../../src/features/settings/themePreference.ts'

test('defaults to light and accepts only a saved dark choice', () => {
  assert.equal(themeFromMetadata(undefined), 'light')
  assert.equal(themeFromMetadata({ optifyTheme: 'light' }), 'light')
  assert.equal(themeFromMetadata({ optifyTheme: 'dark' }), 'dark')
  assert.equal(themeFromMetadata({ optifyTheme: 'invalid' }), 'light')
})

test('one account cannot inherit another account theme', () => {
  const firstAccount = { optifyTheme: 'dark' }
  assert.equal(themeFromMetadata(firstAccount), 'dark')
  assert.equal(themeFromMetadata({}), 'light')
})
