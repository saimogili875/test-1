/**
 * Returns true when the current /sign-in/* sub-path belongs to Clerk's hosted
 * multi-step or OAuth callback flow (e.g. /sign-in/sso-callback, /sign-in/factor-one).
 */
export function isClerkSignInPath(pathname: string | null | undefined): boolean {
  const normalized = (pathname || '/sign-in').replace(/\/+$/, '') || '/';
  return normalized !== '/sign-in';
}
