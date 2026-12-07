import { useEffect, useRef, useState } from 'react';
import { SUBSCRIPTION_ENABLED, fetchEmailAlerts, setEmailAlerts } from '../api/subscription.js';
import usePopover from '../usePopover.js';

// "My alerts" button in the top bar; opens a panel with the email-alerts switch.
// Settings load the first time the panel opens and are kept while the page is open.
// The switch waits for the server to confirm before showing the new state.
export default function AlertsMenu({ email }) {
  const { open, setOpen, rootRef, buttonRef } = usePopover();
  const [state, setState] = useState({ loading: false, saving: false, settings: null, error: '', message: '' });
  const { loading, saving, settings, error, message } = state;
  const mounted = useRef(true);
  useEffect(() => () => {
    mounted.current = false;
  }, []);

  async function load() {
    setState((s) => ({ ...s, loading: true, error: '' }));
    try {
      const next = await fetchEmailAlerts();
      if (mounted.current) setState((s) => ({ ...s, loading: false, settings: next }));
    } catch (e) {
      if (mounted.current) setState((s) => ({ ...s, loading: false, error: e.message }));
    }
  }

  function toggleOpen() {
    if (!open && !settings && !loading) load();
    setOpen((o) => !o);
  }

  if (!SUBSCRIPTION_ENABLED) return null;

  const on = settings?.emailSubscribed === true;
  const verified = settings?.emailVerified === true;

  async function toggle() {
    if (saving || !settings) return;
    setState((s) => ({ ...s, saving: true, error: '', message: '' }));
    try {
      const saved = await setEmailAlerts(!on);
      setState((s) => ({
        ...s,
        saving: false,
        settings: { ...s.settings, emailSubscribed: saved },
        message: saved ? 'Email alerts are on.' : 'Email alerts are off.',
      }));
    } catch (e) {
      setState((s) => ({ ...s, saving: false, error: e.message }));
    }
  }

  let detail = null;
  if (loading) detail = 'Checking your alert settings…';
  else if (settings && !verified) detail = 'Verify your email address to turn on alerts.';
  else if (settings && on) detail = `We’ll email ${email || 'you'} the Panda Express code after each Dodgers home win.`;
  else if (settings) detail = 'Get the Panda Express code by email after each Dodgers home win.';

  return (
    <div className="user-menu" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="nav-link user-menu__button"
        aria-expanded={open}
        aria-controls="alerts-panel"
        onClick={toggleOpen}
      >
        My alerts
        <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>
      {open && (
        <div id="alerts-panel" className="user-menu__panel alerts-panel" role="region" aria-label="My alerts">
          <span className="eyebrow eyebrow--sm">My alerts</span>
          <div className="alerts-panel__row">
            <span id="alerts-email-label" className="alerts-panel__label">Email me win alerts</span>
            {settings && (
              <button
                type="button"
                role="switch"
                className="switch"
                aria-checked={on}
                aria-labelledby="alerts-email-label"
                aria-describedby={detail ? 'alerts-detail' : undefined}
                aria-busy={saving}
                disabled={saving || !verified}
                onClick={toggle}
              >
                <span className="switch__track" aria-hidden="true">
                  <span className="switch__thumb" />
                </span>
                <span className="switch__label">{saving ? 'Saving…' : on ? 'On' : 'Off'}</span>
              </button>
            )}
          </div>
          {detail && (
            <p id="alerts-detail" className="alerts-panel__detail">
              {detail}
            </p>
          )}
          {error && (
            <p className="alerts-panel__error" role="alert">
              {error}{' '}
              {!settings && (
                <button type="button" className="btn-link" onClick={load}>
                  Try again
                </button>
              )}
            </p>
          )}
        </div>
      )}
      <span className="sr-only" role="status">
        {message}
      </span>
    </div>
  );
}
