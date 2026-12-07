// Join or cancel the DodgerWin membership (extra features beyond free alerts).
//
//   GET   {VITE_API_BASE_URL}/api/membership
//         -> 200 { member: boolean, since: ISO date string | null }
//   PATCH {VITE_API_BASE_URL}/api/membership   body: { "member": boolean }
//         -> 200 { member: boolean, since: ISO date string | null }
//
// The user is identified by their Cognito access token only. This file does NOT take
// payment: a paid plan needs a payment provider on the backend before the button
// charges anyone.
//
// Demo mode: with no Cognito pool configured, the choice is kept in sessionStorage so
// the page works without a backend.

import * as auth from '../auth.js';

// Works with the original stub auth.js (no token function: demo mode) and with the
// Cognito version of auth.js (exports AUTH_IS_STUB and getAccessToken).
const isDemo = () => auth.AUTH_IS_STUB === undefined || auth.AUTH_IS_STUB === true;
const getToken = () =>
  typeof auth.getAccessToken === 'function' ? auth.getAccessToken() : Promise.resolve(null);

const BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
const PATH = '/api/membership';
const TIMEOUT_MS = 10000;
const DEV_KEY = 'dodgerwin.memberSince';

// What members get. Edit this list to match what you actually ship.
// (The two ideas come from the project's "More features" list.)
export const PERKS = [
  {
    title: 'Win-probability bot',
    text: 'Chances of a Dodgers win for the current and next game, so you know when to expect your next code.',
  },
  {
    title: 'More promotions',
    text: 'Discounts from other places when the Dodgers win, not just Panda Express.',
  },
];

const SESSION_EXPIRED = 'Your session expired. Please sign in again.';
const delay = (ms) => new Promise((r) => setTimeout(r, ms));

function shape(d) {
  if (typeof d?.member !== 'boolean') throw new Error('Unexpected response from the server.');
  return { member: d.member, since: typeof d.since === 'string' ? d.since : null };
}

async function request(method, body) {
  const token = await getToken();
  if (!token) throw new Error(SESSION_EXPIRED);

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  let res;
  try {
    res = await fetch(BASE + PATH, {
      method,
      signal: controller.signal,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new Error(
      e.name === 'AbortError'
        ? 'The request timed out. Try again.'
        : 'Can’t reach the server. Check your connection and try again.',
    );
  } finally {
    clearTimeout(timer);
  }

  if (res.status === 401 || res.status === 403) throw new Error(SESSION_EXPIRED);
  if (res.status === 404) throw new Error('We couldn’t find your account. Sign out, sign in again, and retry.');
  if (res.status === 409) throw new Error('Membership isn’t available for this account yet.');
  if (res.status === 429) throw new Error('Too many requests. Wait a minute and try again.');
  if (!res.ok) throw new Error('Something went wrong on our side. Try again.');

  try {
    return await res.json();
  } catch {
    throw new Error('Unexpected response from the server.');
  }
}

/** Current membership: { member: boolean, since: string | null }. */
export async function fetchMembership() {
  if (isDemo()) {
    await delay(250);
    let since = null;
    try {
      since = sessionStorage.getItem(DEV_KEY);
    } catch {
      /* storage unavailable: starts as not a member */
    }
    return { member: Boolean(since), since };
  }
  return shape(await request('GET'));
}

/** Join (true) or cancel (false). Resolves with the server's saved membership. */
export async function setMembership(member) {
  if (typeof member !== 'boolean') throw new TypeError('setMembership needs true or false.');
  if (isDemo()) {
    await delay(400);
    const since = member ? new Date().toISOString() : null;
    try {
      if (since) sessionStorage.setItem(DEV_KEY, since);
      else sessionStorage.removeItem(DEV_KEY);
    } catch {
      /* the choice lasts until the page reloads */
    }
    return { member, since };
  }
  return shape(await request('PATCH', { member }));
}
