import { useEffect, useRef, useState } from 'react';
import { useAuth } from '../hooks/useAuth.jsx';
import Dialog from './Dialog.jsx';
import Icon from './Icon.jsx';

export default function AuthDialog({ message, onClose, onSuccess }) {
  const { request, setSession } = useAuth();
  const [mode, setMode] = useState('login');
  const [error, setError] = useState(message || '');
  const [busy, setBusy] = useState(false);
  const pending = useRef(null);
  const register = mode === 'register';
  useEffect(() => () => pending.current?.abort(), []);
  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError('');
    try {
      const data = await request(`/api/auth/${mode}/`, { method: 'POST', signal: controller.signal,
        body: { username: form.get('username').trim(), password: form.get('password') } });
      if (!controller.signal.aborted) { setSession(data.token, data.user); onSuccess(); }
    } catch (error) {
      if (error.name !== 'AbortError') setError(error.message);
    } finally { if (!controller.signal.aborted) setBusy(false); }
  }
  return <Dialog id="authDialog" className="auth-dialog" labelledBy="authTitle" label="sign in" onClose={onClose}>
    <div className="auth-mark" aria-hidden="true"><Icon name="book" /></div>
    <form id="authForm" onSubmit={submit}>
      <p className="eyebrow">YOUR NEXT CHAPTER</p>
      <h2 id="authTitle">{register ? 'A new chapter.' : 'Welcome back.'}</h2>
      <p className="auth-description">{register ? 'Make yourself at home. Find books that feel like you.' : 'Your next favourite is waiting for you.'}</p>
      <label>Username <input name="username" required autoComplete="username" maxLength={150} placeholder="Your username" /></label>
      <label>Password <input name="password" type="password" required autoComplete={register ? 'new-password' : 'current-password'} placeholder="Your password" /></label>
      <p className="error" id="authError" role="alert" hidden={!error}>{error}</p>
      <button type="submit" className="primary" id="authSubmit" disabled={busy}>{busy ? 'Please wait…' : register ? 'Create account' : 'Sign in'}</button>
      <p className="switch">{register ? 'Already have an account?' : 'New to Filer?'}{' '}
        <button type="button" className="link" id="authSwitch" disabled={busy} onClick={() => { setMode(register ? 'login' : 'register'); setError(''); }}>{register ? 'Sign in' : 'Create an account'}</button>
      </p>
    </form>
  </Dialog>;
}
