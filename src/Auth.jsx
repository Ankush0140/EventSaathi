import React, { useEffect, useRef, useState } from 'react';
import { AudioLines } from 'lucide-react';
import { api, jsonOptions } from './api';

function IdentityPanel({ title, children }) {
  return <main className="identity-shell">
    <section className="panel identity-panel">
      <div className="identity-brand"><span className="brand-icon"><AudioLines size={22} /></span><strong>EventSaathi</strong></div>
      <h1>{title}</h1>
      {children}
    </section>
  </main>;
}

function SignIn({ onSignIn, expired }) {
  const [enrolling, setEnrolling] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault();
    const form = event.target;
    const payload = Object.fromEntries(new FormData(form));
    setError('');
    setBusy(true);
    try {
      const { csrf_token } = await api('auth/csrf');
      const session = await api(enrolling ? 'auth/enroll' : 'auth/login', jsonOptions('POST', payload, csrf_token));
      onSignIn(session);
    } catch (error) {
      setError(error.message);
    } finally {
      form.elements.password.value = '';
      setBusy(false);
    }
  }

  return <IdentityPanel title={enrolling ? 'Join your event team' : 'Sign in'}>
    {expired && <p role="status">Your session has ended. Sign in to continue.</p>}
    {error && <p className="notice" role="alert">{error}</p>}
    <form className="identity-form" onSubmit={submit} key={enrolling ? 'enroll' : 'login'}>
      {enrolling && <label>Enrollment code<input name="code" required minLength={43} maxLength={43} autoComplete="off" spellCheck="false" /></label>}
      {enrolling && <label>Display name<input name="display_name" autoComplete="name" required maxLength={80} /></label>}
      <label>Username<input name="username" autoComplete="username" autoCapitalize="none" spellCheck="false" required maxLength={40} /></label>
      <label>Password<input type="password" name="password" autoComplete={enrolling ? 'new-password' : 'current-password'}
        required minLength={enrolling ? 12 : 1} maxLength={128} /></label>
      <button className="identity-primary" type="submit" disabled={busy}>
        {busy ? 'Please wait…' : enrolling ? 'Create account' : 'Sign in'}
      </button>
    </form>
    <button className="plain-action" type="button" disabled={busy} onClick={() => {
      setEnrolling(!enrolling);
      setError('');
    }}>{enrolling ? 'Back to sign-in' : 'Join with an enrollment code'}</button>
  </IdentityPanel>;
}

export function AccountGate({ children }) {
  const [session, setSession] = useState(undefined);
  const [expired, setExpired] = useState(false);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [eventId, setEventId] = useState(null);
  const currentSession = useRef(session);
  currentSession.current = session;

  useEffect(() => {
    const controller = new AbortController();
    api('auth/session', { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) setSession(value);
    }).catch(error => {
      if (controller.signal.aborted) return;
      if (error.status === 401) setSession(null);
      else setError(error.message);
    });
    return () => controller.abort();
  }, [attempt]);

  function expire() {
    if (currentSession.current?.csrf_token !== session?.csrf_token) return;
    setExpired(true);
    setError('');
    setEventId(null);
    setSession(null);
  }

  useEffect(() => {
    if (!session) return;
    const expiresIn = session.expires_in * 1000;
    const timer = window.setTimeout(expire, Math.max(0, expiresIn));
    return () => window.clearTimeout(timer);
  }, [session]);

  async function logout() {
    try {
      await api('auth/logout', jsonOptions('POST', undefined, session.csrf_token));
    } catch (error) {
      if (error.status !== 401) {
        setError('Sign-out failed. Try again.');
        return;
      }
    }
    if (currentSession.current?.csrf_token !== session.csrf_token) return;
    setExpired(false);
    setError('');
    setEventId(null);
    setSession(null);
  }

  if (session === undefined) {
    return <IdentityPanel title={error ? 'Connection unavailable' : 'Checking your session'}>
      {error && <><p role="alert">{error}</p><button className="plain-action" type="button" onClick={() => {
        setError('');
        setAttempt(a => a + 1);
      }}>Retry</button></>}
    </IdentityPanel>;
  }
  if (!session) return <SignIn expired={expired} onSignIn={value => {
    setSession(value);
    setExpired(false);
  }} />;
  const event = session.events.find(item => item.id === eventId) || session.events[0];
  if (!event) return <IdentityPanel title="No event access">
    <p>{session.user.display_name}, ask an event manager for access.</p>
    {error && <p role="alert">{error}</p>}
    <button className="plain-action" type="button" onClick={logout}>Sign out</button>
  </IdentityPanel>;
  return children({ session, event, changeEvent: setEventId, expire, logout, error });
}

export function EnrollmentCode({ teams, request }) {
  const [teamId, setTeamId] = useState('');
  const [code, setCode] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function generate(event) {
    event.preventDefault();
    setError('');
    setCode(null);
    setBusy(true);
    try {
      const result = await request('enrollment-codes', 'POST', { team_id: teamId });
      setCode(result.code);
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="panel info-panel enrollment-panel">
    <h2>Enroll a team member</h2>
    <form className="enrollment-form" onSubmit={generate}>
      <label>Team <select value={teamId} onChange={event => {
        setTeamId(event.target.value);
        setCode(null);
      }} required>
        <option value="">Select a team</option>
        {teams.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}
      </select></label>
      <button className="identity-primary" disabled={busy || !teamId} type="submit">Generate code</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {code && <div role="status"><p>Share privately. This code expires in 30 minutes and works once.</p><code>{code}</code></div>}
  </section>;
}
