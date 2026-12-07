// Email win-alert setting, from DodgerWin-Subscription-API (Lambda DodgerWin-Subscription).
//
//   GET   {VITE_SUBSCRIPTION_API_BASE_URL}/subscription
//         -> 200 { emailVerified, emailSubscribed, phoneVerified, smsSubscribed, subscribed }
//         -> 404 when the account has no subscriber record yet
//   PATCH {VITE_SUBSCRIPTION_API_BASE_URL}/subscription   body: { "emailSubscribed": boolean }
//         -> 200 { emailSubscribed, subscribed }
//         -> 409 when the record is missing or the email isn't verified
//
// The API's JWT authorizer needs the user's Cognito *access* token.

import { getAccessToken } from '../auth.js';

const BASE = (import.meta.env.VITE_SUBSCRIPTION_API_BASE_URL || '').replace(/\/$/, '');
const TIMEOUT_MS = 10000;

export const SUBSCRIPTION_ENABLED = Boolean(BASE);

const SESSION_EXPIRED = 'Your session expired. Sign out and sign in again.';

async function request(method, body) {
  const token = await getAccessToken();
  if (!token) throw new Error(SESSION_EXPIRED);

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  let res;
  try {
    res = await fetch(`${BASE}/subscription`, {
      method,
      signal: controller.signal,
      headers: { Authorization: `Bearer ${token}`, ...(body && { 'Content-Type': 'application/json' }) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new Error(
      e.name === 'AbortError'
        ? 'The request timed out. Try again.'
        : 'Can’t reach the alerts service. Check your connection and try again.',
    );
  } finally {
    clearTimeout(timer);
  }

  if (res.status === 401 || res.status === 403) throw new Error(SESSION_EXPIRED);
  if (res.status === 404) {
    throw new Error('Your alert settings aren’t set up yet. Try again in a minute, or contact us if it keeps happening.');
  }
  if (res.status === 409) {
    throw new Error('Alerts can only be turned on once your email is verified.');
  }
  if (!res.ok) throw new Error('Something went wrong on our side. Try again.');
  try {
    return await res.json();
  } catch {
    throw new Error('Unexpected response from the server.');
  }
}

/** { emailVerified: boolean, emailSubscribed: boolean } */
export async function fetchEmailAlerts() {
  const d = await request('GET');
  return { emailVerified: d.emailVerified === true, emailSubscribed: d.emailSubscribed === true };
}

/** Turn email alerts on or off. Resolves with the saved value. */
export async function setEmailAlerts(on) {
  const d = await request('PATCH', { emailSubscribed: on });
  return d.emailSubscribed === true;
}
