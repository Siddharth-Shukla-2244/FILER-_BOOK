import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';

const AuthContext = createContext(null);
const TOKEN_KEY = 'filer.token';
const USER_KEY = 'filer.user';
const signedOut = { token: null, user: null };

function restoreSession() {
  try {
    const token = localStorage.getItem(TOKEN_KEY);
    return token ? { token, user: JSON.parse(localStorage.getItem(USER_KEY)) } : signedOut;
  } catch { return signedOut; }
}

export function errorMessage(data) {
  if (!data || typeof data !== 'object') return '';
  return Object.values(data).flat().filter(value => typeof value === 'string').join('\n');
}

export function AuthProvider({ children }) {
  const [session, updateSession] = useState(restoreSession);
  const sessionRef = useRef(session);

  const setSession = useCallback((token, user) => {
    const next = token ? { token, user } : signedOut;
    sessionRef.current = next;
    updateSession(next);
    try {
      if (token) {
        localStorage.setItem(TOKEN_KEY, token);
        localStorage.setItem(USER_KEY, JSON.stringify(user));
      } else {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(USER_KEY);
      }
    } catch { /* The app can still work for this session if storage is disabled. */ }
  }, []);

  const request = useCallback(async function request(path, { method = 'GET', body, signal, anonymous = false } = {}) {
    const token = anonymous ? null : sessionRef.current.token;
    const headers = {};
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (token) headers.Authorization = `Token ${token}`;
    const response = await fetch(path, { method, headers, signal, body: body === undefined ? undefined : JSON.stringify(body) });
    if (response.status === 401 && token) {
      // An old request must never clear a newer login.
      if (sessionRef.current.token === token) setSession(null, null);
      return request(path, { method, body, signal, anonymous: true });
    }
    const data = response.status === 204 ? null : await response.json().catch(() => null);
    if (!response.ok) throw new Error(errorMessage(data) || `Request failed (${response.status})`);
    return data;
  }, [setSession]);

  useEffect(() => {
    const token = sessionRef.current.token;
    if (!token) return;
    const controller = new AbortController();
    request('/api/auth/me/', { signal: controller.signal }).then(user => {
      if (!controller.signal.aborted && sessionRef.current.token === token) setSession(token, user);
    }).catch(() => {}); // A rejected token is cleared by request; network errors preserve the session.
    return () => controller.abort();
  }, [request, setSession]);

  return <AuthContext.Provider value={{ ...session, request, setSession }}>{children}</AuthContext.Provider>;
}

export function useAuth() { return useContext(AuthContext); }
