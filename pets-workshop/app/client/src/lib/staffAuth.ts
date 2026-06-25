// Shared staff-auth constants/helpers for the Astro BFF (Story 2.3).
// The token is held in an httpOnly cookie set at login (Story 2.4) and read by
// the middleware. SameSite=Strict closes the CSRF surface (IR F3); the cookie is
// never exposed to client JS.

export const STAFF_COOKIE = 'staff_token';

const isProd = import.meta.env.PROD;

/** Cookie options for setting/clearing the staff token cookie. */
export const staffCookieOptions = {
  httpOnly: true,
  sameSite: 'strict' as const,
  secure: isProd,
  path: '/',
};

/** Build headers that carry the staff token as a Bearer credential (ADR-3). */
export function staffAuthHeaders(token: string | undefined): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {};
}
