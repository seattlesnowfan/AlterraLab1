import type { APIRoute } from 'astro';
import { STAFF_COOKIE } from '../../lib/staffAuth';

// Client-side logout (IR F1): the BFF clears its cookie. A stateless token has
// nothing to invalidate server-side, so there is no Flask logout call.
export const POST: APIRoute = ({ cookies, redirect }) => {
  cookies.delete(STAFF_COOKIE, { path: '/' });
  return redirect('/staff/login');
};
