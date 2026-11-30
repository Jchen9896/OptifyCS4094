export function accountLabel(username: string | null | undefined, email: string | undefined): string {
  return username?.trim() || email || 'Signed in'
}
