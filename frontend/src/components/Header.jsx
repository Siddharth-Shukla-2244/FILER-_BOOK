import { useEffect, useRef, useState } from 'react';
import { useAuth } from '../hooks/useAuth.jsx';
import Icon from './Icon.jsx';

export default function Header({ view, onView, search, onSearch, onSignIn }) {
  const { user, request, setSession } = useAuth();
  const searchRef = useRef(null);
  const [signingOut, setSigningOut] = useState(false);
  useEffect(() => {
    function shortcut(event) {
      if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey && !event.target.closest('input, textarea, select, [contenteditable], dialog') && !document.querySelector('dialog[open]')) {
        event.preventDefault(); searchRef.current?.focus();
      }
    }
    document.addEventListener('keydown', shortcut);
    return () => document.removeEventListener('keydown', shortcut);
  }, []);
  async function logout() {
    setSigningOut(true);
    try { await request('/api/auth/logout/', { method: 'POST' }); }
    catch { /* Always allow this browser to sign out, including when offline. */ }
    finally { setSession(null, null); setSigningOut(false); }
  }
  return <header className="topbar"><div className="header-inner">
    <a className="brand" href="/" aria-label="Filer home"><span className="brand-mark"><Icon name="book" /></span>filer<span className="brand-dot">.</span></a>
    <nav className="tabs" aria-label="Main navigation">{[['browse', 'Discover'], ['foryou', 'For you'], ['ratings', 'My ratings']].map(([key, label]) =>
      <button key={key} type="button" data-view={key} aria-current={view === key ? 'page' : undefined} onClick={() => onView(key)}>{label}{key === 'foryou' && <span className="nav-spark" aria-hidden="true"> ✧</span>}</button>)}
    </nav>
    <div className="header-tools">
      <label className="search-box"><Icon name="search" /><input ref={searchRef} type="search" id="search" value={search} onChange={event => onSearch(event.target.value)} placeholder="Search books, authors…" aria-label="Search books, authors, or genres" autoComplete="off" /><kbd aria-hidden="true">/</kbd></label>
      <div className="account" id="account">{user ? <><span className="name">{user.username}</span><button className="ghost" type="button" disabled={signingOut} onClick={logout}>Sign out</button></> : <button className="primary" type="button" onClick={() => onSignIn('')}>Sign in</button>}</div>
    </div>
  </div></header>;
}
