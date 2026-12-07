// Accounts, backed by the Amazon Cognito user pool (see .env for the IDs).
//
// - Create account: SignUp → Cognito emails a 6-digit code → ConfirmSignUp, then we
//   sign in with the same password. Confirming runs the pool's PostConfirmation
//   Lambda (DodgerWin-Subscriber), which adds the subscriber to DynamoDB.
// - Sign in: email + password (USER_PASSWORD_AUTH). The pool has MFA off, so there's
//   no code step, unless the account was never confirmed: then a new code is emailed.
//
// Calls Cognito's public JSON API with fetch; no AWS SDK needed. The app client has
// no secret, which is what a browser app requires. The UI depends only on these
// functions and on them throwing an Error with a user-facing message.

const REGION = import.meta.env.VITE_COGNITO_REGION || 'us-east-1';
const CLIENT_ID = import.meta.env.VITE_COGNITO_CLIENT_ID;
const ENDPOINT = `https://cognito-idp.${REGION}.amazonaws.com/`;
const SESSION_KEY = 'dodgerwin.session';
const REFRESH_EARLY_MS = 60 * 1000;

export const AUTH_IS_STUB = false;

// The sign-up (or unconfirmed sign-in) waiting for its email code. In memory only,
// so the password never touches storage.
let pending = null;

export function normalizePhone(input) {
  const digits = input.replace(/\D/g, '').replace(/^1(?=\d{10}$)/, '');
  return digits.length === 10 ? digits : null;
}

export function formatPhone(digits) {
  const d = digits.replace(/\D/g, '').slice(0, 10);
  if (d.length < 4) return d;
  if (d.length < 7) return `(${d.slice(0, 3)}) ${d.slice(3)}`;
  return `(${d.slice(0, 3)}) ${d.slice(3, 6)}-${d.slice(6)}`;
}

export function isValidEmail(input) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(input.trim());
}

export const PASSWORD_HINT = '8+ characters with an uppercase letter, a lowercase letter, a number and a symbol.';

// Mirrors the user pool's password policy. User-facing reason, or null if it's fine.
export function passwordProblem(password) {
  if (!password) return 'Enter a password.';
  if (password.length < 8) return 'Password must be at least 8 characters.';
  if (!/[A-Z]/.test(password)) return 'Add an uppercase letter to your password.';
  if (!/[a-z]/.test(password)) return 'Add a lowercase letter to your password.';
  if (!/[0-9]/.test(password)) return 'Add a number to your password.';
  if (!/[^A-Za-z0-9]/.test(password)) return 'Add a symbol (like ! or #) to your password.';
  return null;
}

const normalizeEmail = (email) => email.trim().toLowerCase();

// ---- Cognito API -------------------------------------------------------------

const MESSAGES = {
  NotAuthorizedException: 'Incorrect email or password.',
  UserNotFoundException: 'Incorrect email or password.',
  UsernameExistsException: 'An account already uses that email. Sign in instead.',
  CodeMismatchException: 'That code isn’t right. Check the email and try again.',
  ExpiredCodeException: 'That code expired. Use “Resend code” to get a new one.',
  InvalidPasswordException: PASSWORD_HINT,
  LimitExceededException: 'Too many attempts. Wait a few minutes and try again.',
  TooManyRequestsException: 'Too many attempts. Wait a few minutes and try again.',
  TooManyFailedAttemptsException: 'Too many attempts. Wait a few minutes and try again.',
  CodeDeliveryFailureException: 'We couldn’t send the code. Check the email address and try again.',
  UserLambdaValidationException: 'Your account was confirmed, but we couldn’t finish setting it up. Try signing in.',
};

async function cognito(action, body) {
  if (!CLIENT_ID) throw new Error('Sign-in isn’t configured (VITE_COGNITO_CLIENT_ID is missing).');
  let res;
  try {
    res = await fetch(ENDPOINT, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-amz-json-1.1',
        'X-Amz-Target': `AWSCognitoIdentityProviderService.${action}`,
      },
      body: JSON.stringify({ ClientId: CLIENT_ID, ...body }),
    });
  } catch {
    throw new Error('Can’t reach the sign-in service. Check your connection and try again.');
  }
  const data = await res.json().catch(() => ({}));
  if (res.ok) return data;

  const type = String(data.__type || '').split('#').pop();
  const err = new Error(MESSAGES[type] || data.message || 'Something went wrong. Try again.');
  err.code = type;
  throw err;
}

function decodeJwt(token) {
  const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
  const json = decodeURIComponent(
    atob(part)
      .split('')
      .map((c) => '%' + c.charCodeAt(0).toString(16).padStart(2, '0'))
      .join(''),
  );
  return JSON.parse(json);
}

// ---- Session storage ---------------------------------------------------------

function saveSession(session) {
  try {
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  } catch {
    /* storage unavailable: session lasts for this page load only */
  }
  memorySession = session;
}

let memorySession = null;

function loadSession() {
  try {
    return JSON.parse(localStorage.getItem(SESSION_KEY)) || memorySession;
  } catch {
    return memorySession;
  }
}

// Turn Cognito's AuthenticationResult into the session the UI reads
// (name, email, phone, signedInAt) plus the tokens.
function sessionFrom(result, previous = null) {
  const claims = decodeJwt(result.IdToken);
  return {
    name: claims.name || '',
    email: claims.email || '',
    phone: claims.phone_number || '',
    signedInAt: previous?.signedInAt || new Date().toISOString(),
    idToken: result.IdToken,
    accessToken: result.AccessToken,
    refreshToken: result.RefreshToken || previous?.refreshToken,
    expiresAt: Date.now() + result.ExpiresIn * 1000,
  };
}

async function passwordSignIn(email, password) {
  const data = await cognito('InitiateAuth', {
    AuthFlow: 'USER_PASSWORD_AUTH',
    AuthParameters: { USERNAME: email, PASSWORD: password },
  });
  if (!data.AuthenticationResult) {
    throw new Error(`This account needs a sign-in step the site doesn’t support yet (${data.ChallengeName}).`);
  }
  const session = sessionFrom(data.AuthenticationResult);
  saveSession(session);
  return session;
}

// ---- Public API used by the pages ---------------------------------------------

/**
 * Sign in with email + password.
 * Returns { session } when signed in, or { sentTo } when the account still has to
 * confirm its email (a new code was sent; finish with verifyCode).
 */
export async function signIn(email, password) {
  if (!isValidEmail(email)) throw new Error('Enter a valid email address.');
  if (!password) throw new Error('Enter your password.');
  const username = normalizeEmail(email);
  try {
    return { session: await passwordSignIn(username, password) };
  } catch (e) {
    if (e.code !== 'UserNotConfirmedException') throw e;
    const data = await cognito('ResendConfirmationCode', { Username: username });
    pending = { username, password };
    return { sentTo: data.CodeDeliveryDetails?.Destination || username };
  }
}

/** Create an account; Cognito emails a code to confirm it. Returns { sentTo }. */
export async function createAccount({ name, email, phone, password }) {
  if (!name.trim()) throw new Error('Enter your name.');
  if (!isValidEmail(email)) throw new Error('Enter a valid email address.');
  const digits = normalizePhone(phone);
  if (!digits) throw new Error('Enter a 10-digit US mobile number.');
  const problem = passwordProblem(password);
  if (problem) throw new Error(problem);

  const username = normalizeEmail(email);
  const data = await cognito('SignUp', {
    Username: username,
    Password: password,
    UserAttributes: [
      { Name: 'email', Value: username },
      { Name: 'name', Value: name.trim() },
      { Name: 'phone_number', Value: '+1' + digits },
    ],
  });
  if (data.UserConfirmed) {
    return { session: await passwordSignIn(username, password) };
  }
  pending = { username, password };
  return { sentTo: data.CodeDeliveryDetails?.Destination || username };
}

export async function resendCode() {
  if (!pending) throw new Error('Start again to get a new code.');
  await cognito('ResendConfirmationCode', { Username: pending.username });
}

/** Confirm the emailed code, then sign in. Returns the session. */
export async function verifyCode(code) {
  if (!/^\d{6}$/.test(code)) throw new Error('Enter all 6 digits of the code.');
  if (!pending) throw new Error('Your code expired. Start again.');
  const { username, password } = pending;
  await cognito('ConfirmSignUp', { Username: username, ConfirmationCode: code });
  pending = null;
  return passwordSignIn(username, password);
}

export function getSession() {
  const s = loadSession();
  return s?.refreshToken ? s : null;
}

/** A valid access token for our APIs, refreshed if it's about to expire; null if signed out. */
export async function getAccessToken() {
  const s = getSession();
  if (!s) return null;
  if (s.expiresAt - REFRESH_EARLY_MS > Date.now()) return s.accessToken;
  try {
    const data = await cognito('InitiateAuth', {
      AuthFlow: 'REFRESH_TOKEN_AUTH',
      AuthParameters: { REFRESH_TOKEN: s.refreshToken },
    });
    const next = sessionFrom(data.AuthenticationResult, s);
    saveSession(next);
    return next.accessToken;
  } catch {
    return null;
  }
}

export function signOut() {
  const s = loadSession();
  memorySession = null;
  try {
    localStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore */
  }
  // Invalidate the refresh token too; the UI doesn't wait for it.
  if (s?.refreshToken) cognito('RevokeToken', { Token: s.refreshToken }).catch(() => {});
}
