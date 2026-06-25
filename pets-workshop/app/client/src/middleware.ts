import { defineMiddleware } from 'astro:middleware';
import { STAFF_COOKIE } from './lib/staffAuth';

// Gate /staff/* routes (Story 2.3, AC2). This is a UX redirect only — a presence
// check, NOT token verification. Flask is the authority (invariant I4): staff API
// calls validate the token and return 401 on an expired/forged one.
export const onRequest = defineMiddleware(async (context, next) => {
  const { url, cookies, locals } = context;
  const path = url.pathname;

  if (path === '/staff' || path.startsWith('/staff/')) {
    const token = cookies.get(STAFF_COOKIE)?.value;
    locals.staffToken = token;

    const isLoginPage = path === '/staff/login';
    if (!token && !isLoginPage) {
      const next = encodeURIComponent(path + url.search);
      return context.redirect(`/staff/login?next=${next}`);
    }
  }

  return next();
});
