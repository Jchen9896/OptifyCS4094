import assert from 'node:assert/strict'
import test from 'node:test'
import { accountLabel } from '../../src/features/auth/userDisplay.ts'

test('shows a chosen username and keeps email as a fallback', () => {
  assert.equal(accountLabel('sam', 'sam@example.com'), 'sam')
  assert.equal(accountLabel(null, 'sam@example.com'), 'sam@example.com')
  assert.equal(accountLabel('   ', 'sam@example.com'), 'sam@example.com')
  assert.equal(accountLabel(null, undefined), 'Signed in')
})
