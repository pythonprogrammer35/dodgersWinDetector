import { useEffect, useState } from 'react';
import Logo from '../components/Logo.jsx';
import UserMenu from '../components/UserMenu.jsx';
import { PERKS, fetchMembership, setMembership } from '../api/membership.js';
import './membership.css';

function formatSince(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ''
    : d.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' });
}

function MembershipCard() {
  const [attempt, setAttempt] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const [state, setState] = useState({ loading: true, saving: false, membership: null, error: '', message: '' });

  useEffect(() => {
    let live = true;
    setState({ loading: true, saving: false, membership: null, error: '', message: '' });
    fetchMembership().then(
      (membership) => live && setState({ loading: false, saving: false, membership, error: '', message: '' }),
      (e) => live && setState({ loading: false, saving: false, membership: null, error: e.message, message: '' }),
    );
    return () => {
      live = false;
    };
  }, [attempt]);

  // Wait for the server to confirm before showing the new state.
  async function change(wanted) {
    if (state.saving) return;
    setState((s) => ({ ...s, saving: true, error: '', message: '' }));
    try {
      const membership = await setMembership(wanted);
      setConfirming(false);
      setState((s) => ({
        ...s,
        saving: false,
        membership,
        message: membership.member ? 'You joined the membership.' : 'Your membership was canceled.',
      }));
    } catch (e) {
      setState((s) => ({ ...s, saving: false, error: e.message }));
    }
  }

  const { membership, loading, saving, error } = state;
  const member = membership?.member === true;
  const since = member && membership.since ? formatSince(membership.since) : '';

  if (loading) {
    return (
      <p className="muted" role="status">
        Checking your membership…
      </p>
    );
  }

  if (!membership) {
    return (
      <div className="card" role="alert">
        <p className="mem-error">{error || 'Couldn’t load your membership.'}</p>
        <button type="button" className="btn btn--primary mem-retry" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    );
  }

  return (
    <section className={`card${member ? ' card--next' : ''}`} aria-labelledby="mem-title">
      <div className="card__head">
        <div className="stack-6">
          <h2 id="mem-title" className="card__title">DodgerWin Member</h2>
          <p className="muted">
            {member
              ? since
                ? `You’ve been a member since ${since}.`
                : 'You’re a member.'
              : 'Join to unlock extra features on top of your free alerts.'}
          </p>
        </div>
        <span className={member ? 'pill pill--good' : 'chip-outline'}>{member ? 'Active' : 'Not a member'}</span>
      </div>

      <ul className="mem-perks">
        {PERKS.map((p) => (
          <li key={p.title} className="mem-perk">
            <span className="mem-perk__title">{p.title}</span>
            <span className="muted">{p.text}</span>
          </li>
        ))}
      </ul>

      {error && (
        <p className="mem-error" role="alert">
          {error}
        </p>
      )}

      {!member && (
        <div className="mem-actions">
          <button type="button" className="btn btn--primary mem-btn" onClick={() => change(true)} disabled={saving}>
            {saving ? 'Joining…' : 'Join membership'}
          </button>
        </div>
      )}

      {member && !confirming && (
        <div className="mem-actions">
          <button type="button" className="btn mem-btn mem-btn--quiet" onClick={() => setConfirming(true)}>
            Cancel membership
          </button>
        </div>
      )}

      {member && confirming && (
        <div className="mem-confirm" role="group" aria-label="Confirm cancellation">
          <p>Cancel your membership? You’ll lose the member features above. Your free alerts aren’t affected.</p>
          <div className="mem-actions">
            <button type="button" className="btn btn--primary mem-btn" onClick={() => setConfirming(false)} disabled={saving}>
              Keep membership
            </button>
            <button type="button" className="btn mem-btn mem-btn--quiet" onClick={() => change(false)} disabled={saving}>
              {saving ? 'Canceling…' : 'Yes, cancel'}
            </button>
          </div>
        </div>
      )}

      <span className="sr-only" role="status">
        {state.message}
      </span>
    </section>
  );
}

export default function Membership({ session, onSignOut }) {
  return (
    <div className="app">
      <header className="topbar">
        <div className="container topbar__inner">
          <Logo />
          <nav aria-label="Main" className="topbar__nav">
            <a href="#/stats" className="nav-link">Game stats</a>
            <a href="#/membership" aria-current="page" className="nav-link nav-link--active">Membership</a>
            <UserMenu session={session} />
            <button type="button" className="nav-link" onClick={onSignOut}>Sign out</button>
          </nav>
        </div>
      </header>

      <main className="container page">
        <div className="page__head">
          <div className="stack-6">
            <h1 className="page__title display">Membership</h1>
            <p className="muted">Extra features for fans who want more than the free alerts.</p>
          </div>
        </div>
        <MembershipCard />
      </main>
    </div>
  );
}
