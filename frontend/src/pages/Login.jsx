import { useEffect, useRef, useState } from 'react';
import Logo from '../components/Logo.jsx';
import {
  createAccount,
  formatPhone,
  isValidEmail,
  normalizePhone,
  PASSWORD_HINT,
  passwordProblem,
  resendCode,
  signIn,
  verifyCode,
} from '../auth.js';

const LockIcon = () => (
  <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <rect x="4" y="11" width="16" height="10" rx="2" />
    <path d="M8 11V7a4 4 0 0 1 8 0v4" />
  </svg>
);
const MailIcon = () => (
  <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M22 6 12 13 2 6" />
    <rect x="2" y="4" width="20" height="16" rx="2" />
  </svg>
);

const EMPTY_CODE = ['', '', '', '', '', ''];

// mode: 'signin' (email + password) or 'signup' (name, email, phone, password).
// Sign-up continues to an emailed-code step; sign-in only does when the account
// hasn't confirmed its email yet.
export default function Login({ mode, onSignedIn }) {
  const isSignup = mode === 'signup';
  const [step, setStep] = useState('form');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [sentTo, setSentTo] = useState('');
  const [digits, setDigits] = useState(EMPTY_CODE);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const digitRefs = useRef([]);

  // Switching between Sign in and Create account starts that form fresh.
  useEffect(() => {
    setStep('form');
    setError('');
    setNotice('');
    setPassword('');
    setShowPassword(false);
  }, [mode]);

  async function run(fn) {
    setBusy(true);
    setError('');
    try {
      await fn();
    } catch (e) {
      setError(e.message || 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
    }
  }

  function submitForm(e) {
    e.preventDefault();
    run(async () => {
      const result = isSignup
        ? await createAccount({ name, email, phone, password })
        : await signIn(email, password);
      if (result.session) {
        setPassword('');
        onSignedIn(result.session);
        return;
      }
      setSentTo(result.sentTo);
      setDigits(EMPTY_CODE);
      setNotice('');
      setStep('code');
      setTimeout(() => digitRefs.current[0]?.focus(), 0);
    });
  }

  function submitCode(e) {
    e.preventDefault();
    run(async () => {
      const session = await verifyCode(digits.join(''));
      setPassword('');
      onSignedIn(session);
    });
  }

  function setDigit(i, value) {
    const chars = value.replace(/\D/g, '');
    if (!chars) {
      setDigits((ds) => ds.map((d, j) => (j === i ? '' : d)));
      return;
    }
    // Typing one digit or pasting the whole code both land here.
    setDigits((ds) => {
      const next = [...ds];
      for (let k = 0; k < chars.length && i + k < 6; k++) next[i + k] = chars[k];
      return next;
    });
    digitRefs.current[Math.min(i + chars.length, 5)]?.focus();
  }

  function onDigitKey(i, e) {
    if (e.key === 'Backspace' && !digits[i] && i > 0) digitRefs.current[i - 1]?.focus();
    if (e.key === 'ArrowLeft' && i > 0) digitRefs.current[i - 1]?.focus();
    if (e.key === 'ArrowRight' && i < 5) digitRefs.current[i + 1]?.focus();
  }

  const describedBy = error ? 'login-error' : undefined;

  return (
    <div className="login">
      <section className="login__hero">
        <Logo size="lg" />
        <div className="login__pitch">
          <h1 className="display login__headline">
            Home win.
            <br />
            Cheap lunch.
          </h1>
          <p className="login__lede">
            When the Dodgers win at home, we text and email you the Panda Express discount code — no need to watch the game.
          </p>
        </div>
        <ul className="login__points">
          <li><LockIcon /> Your phone number is encrypted at rest</li>
          <li><MailIcon /> One alert per qualifying win, unsubscribe anytime</li>
        </ul>
      </section>

      <main className="login__main">
        <div className="login__panel">
          {step === 'form' ? (
            <form className="stack-28" onSubmit={submitForm} noValidate>
              <div className="stack-8">
                {isSignup && <span className="eyebrow">Step 1 of 2</span>}
                <h2 className="display login__title">{isSignup ? 'Create account' : 'Sign in'}</h2>
                <p className="muted">
                  {isSignup
                    ? "We'll email you a 6-digit code to confirm your account."
                    : 'Use the email and password you signed up with.'}
                </p>
              </div>

              {isSignup && (
                <div className="stack-8">
                  <label htmlFor="name" className="field-label">Name</label>
                  <input
                    id="name"
                    className="input"
                    type="text"
                    autoComplete="name"
                    maxLength={60}
                    placeholder="Your name"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    aria-invalid={!!error && !name.trim()}
                    aria-describedby={describedBy}
                  />
                </div>
              )}

              <div className="stack-8">
                <label htmlFor="email" className="field-label">Email</label>
                <input
                  id="email"
                  className="input"
                  type="email"
                  autoComplete={isSignup ? 'email' : 'username'}
                  inputMode="email"
                  maxLength={254}
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  aria-invalid={!!error && !isValidEmail(email)}
                  aria-describedby={describedBy}
                />
              </div>

              {isSignup && (
                <div className="stack-8">
                  <label htmlFor="phone" className="field-label">Mobile number</label>
                  <div className="phone-row">
                    <span className="input-prefix">+1</span>
                    <input
                      id="phone"
                      className="input"
                      type="tel"
                      autoComplete="tel-national"
                      inputMode="tel"
                      placeholder="(555) 555-0123"
                      value={phone}
                      onChange={(e) => setPhone(formatPhone(e.target.value))}
                      aria-invalid={!!error && !normalizePhone(phone)}
                      aria-describedby={describedBy}
                    />
                  </div>
                </div>
              )}

              <div className="stack-8">
                <label htmlFor="password" className="field-label">Password</label>
                <div className="password-row">
                  <input
                    id="password"
                    className="input"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete={isSignup ? 'new-password' : 'current-password'}
                    maxLength={128}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    aria-invalid={!!error && (isSignup ? !!passwordProblem(password) : !password)}
                    aria-describedby={[isSignup && 'password-hint', describedBy].filter(Boolean).join(' ') || undefined}
                  />
                  <button
                    type="button"
                    className="password-toggle"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-pressed={showPassword}
                    aria-controls="password"
                  >
                    {showPassword ? 'Hide' : 'Show'}
                  </button>
                </div>
                {isSignup && <span id="password-hint" className="field-hint">{PASSWORD_HINT}</span>}
              </div>

              {error && <p id="login-error" className="form-error" role="alert">{error}</p>}

              <button type="submit" className="btn btn--primary" disabled={busy}>
                {busy ? (isSignup ? 'Creating…' : 'Signing in…') : isSignup ? 'Create account' : 'Sign in'}
              </button>

              <p className="muted center">
                {isSignup ? (
                  <>Already have an account? <a href="#/login">Sign in</a></>
                ) : (
                  <>New here? <a href="#/signup">Create an account</a></>
                )}
              </p>
            </form>
          ) : (
            <form className="stack-28" onSubmit={submitCode} noValidate>
              <div className="stack-8">
                <span className="eyebrow">Step 2 of 2</span>
                <h2 className="display login__title">Check your email</h2>
                <p className="muted">We sent a 6-digit code to {sentTo}. It can take a minute; check spam too.</p>
              </div>

              <fieldset className="otp">
                <legend className="field-label">Verification code</legend>
                <div className="otp__grid">
                  {digits.map((d, i) => (
                    <input
                      key={i}
                      ref={(el) => (digitRefs.current[i] = el)}
                      className="input otp__digit"
                      type="text"
                      inputMode="numeric"
                      autoComplete={i === 0 ? 'one-time-code' : 'off'}
                      maxLength={i === 0 ? 6 : 1}
                      aria-label={`Digit ${i + 1}`}
                      value={d}
                      onChange={(e) => setDigit(i, e.target.value)}
                      onKeyDown={(e) => onDigitKey(i, e)}
                      onFocus={(e) => e.target.select()}
                    />
                  ))}
                </div>
              </fieldset>

              {error && <p className="form-error" role="alert">{error}</p>}
              {notice && <p className="form-notice" role="status">{notice}</p>}

              <button type="submit" className="btn btn--primary" disabled={busy}>
                {busy ? 'Verifying…' : 'Verify & sign in'}
              </button>

              <div className="login__links">
                <button type="button" className="btn-link" onClick={() => { setError(''); setStep('form'); }}>
                  {isSignup ? '← Change details' : '← Back'}
                </button>
                <button
                  type="button"
                  className="btn-link"
                  disabled={busy}
                  onClick={() => run(async () => { await resendCode(); setNotice('A new code is on its way.'); })}
                >
                  Resend code
                </button>
              </div>
            </form>
          )}
        </div>
      </main>
    </div>
  );
}
