// Accounts: create an account or sign in with email + password, then confirm with
// a 6-digit SMS code.
//
// DEV STUB: there is no auth backend yet.
// - Accounts (name, email, phone — never the password) are kept in this browser's
//   localStorage so sign-in can find them. Passwords are length-checked only.
// - Any 6-digit code is accepted.
// Replace signIn / createAccount / verifyCode / resendCode with the real calls
// (e.g. Cognito with SMS MFA via API Gateway). The UI depends only on their
// signatures and on them throwing an Error with a user-facing message.

const SESSION_KEY = 'dodgerwin.session';
const DEV_ACCOUNTS_KEY = 'dodgerwin.devAccounts';

// The sign-in or sign-up waiting for its SMS code (kept in memory only).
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

// User-facing reason the password can't be used, or null if it's fine.
export function passwordProblem(password) {
  if (!password) return 'Enter a password.';
  if (password.length < 8) return 'Password must be at least 8 characters.';
  return null;
}

const normalizeEmail = (email) => email.trim().toLowerCase();
const delay = () => new Promise((r) => setTimeout(r, 400));

function loadAccounts() {
  try {
    return JSON.parse(localStorage.getItem(DEV_ACCOUNTS_KEY)) || {};
  } catch {
    return {};
  }
}

function saveAccount(account) {
  try {
    localStorage.setItem(DEV_ACCOUNTS_KEY, JSON.stringify({ ...loadAccounts(), [account.email]: account }));
  } catch {
    /* storage unavailable: the account lasts for this page load only */
  }
}

// Where the code went, for "Sent to …": e.g. "+1 (•••) •••-0123".
function maskedPhone(phone) {
  return `+1 (•••) •••-${phone.slice(-4)}`;
}

/** Sign in with email + password; texts a code. Returns { sentTo }. */
export async function signIn(email, password) {
  if (!isValidEmail(email)) throw new Error('Enter a valid email address.');
  if (!password) throw new Error('Enter your password.');
  await delay();
  const account = loadAccounts()[normalizeEmail(email)];
  if (!account) throw new Error('No account uses that email. Check it, or create an account.');
  pending = { account, isNew: false };
  return { sentTo: maskedPhone(account.phone) };
}

/** Create an account; texts a code to confirm the phone. Returns { sentTo }. */
export async function createAccount({ name, email, phone, password }) {
  if (!name.trim()) throw new Error('Enter your name.');
  if (!isValidEmail(email)) throw new Error('Enter a valid email address.');
  const digits = normalizePhone(phone);
  if (!digits) throw new Error('Enter a 10-digit US mobile number.');
  const problem = passwordProblem(password);
  if (problem) throw new Error(problem);
  await delay();
  const key = normalizeEmail(email);
  if (loadAccounts()[key]) throw new Error('An account already uses that email. Sign in instead.');
  pending = { account: { name: name.trim(), email: key, phone: '+1' + digits }, isNew: true };
  return { sentTo: `+1 ${formatPhone(digits)}` };
}

export async function resendCode() {
  if (!pending) throw new Error('Start again to get a new code.');
  await delay();
}

/** Check the SMS code; on success saves the account (if new) and starts a session. */
export async function verifyCode(code) {
  if (!/^\d{6}$/.test(code)) throw new Error('Enter all 6 digits of the code.');
  if (!pending) throw new Error('Your code expired. Start again.');
  await delay();
  const { account, isNew } = pending;
  if (isNew) saveAccount(account);
  pending = null;
  const session = { ...account, signedInAt: new Date().toISOString() };
  try {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  } catch {
    /* storage unavailable: session lasts for this page load only */
  }
  return session;
}

export function getSession() {
  try {
    return JSON.parse(sessionStorage.getItem(SESSION_KEY)) || null;
  } catch {
    return null;
  }
}

export function signOut() {
  try {
    sessionStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore */
  }
}
