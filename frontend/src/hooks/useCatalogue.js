import { useCallback, useEffect, useRef, useState } from 'react';
import { useAuth } from './useAuth.jsx';

export default function useCatalogue({ view, search, genre, ordering, revision, mergeBooks }) {
  const { request, token, user } = useAuth();
  const [items, setItems] = useState([]);
  const [featured, setFeatured] = useState([]);
  const [count, setCount] = useState(0);
  const [next, setNext] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const active = useRef(null);
  const paging = useRef(false);
  const signedIn = Boolean(user);

  useEffect(() => {
    const controller = new AbortController();
    active.current = controller;
    paging.current = false;
    setLoading(true);
    setLoadingMore(false);
    setItems([]);
    setNext(null);
    setCount(0);
    setError('');
    setNotice('');
    async function load() {
      try {
        if (view === 'ratings' && !signedIn) return;
        const params = new URLSearchParams();
        if (search) params.set('search', search);
        if (genre) params.set('genre', genre);
        if (!(search && ordering === 'popular')) params.set('ordering', ordering);
        const url = view === 'browse' ? `/api/books/?${params}` : view === 'ratings' ? '/api/ratings/' : '/api/recommendations/?limit=36';
        const data = await request(url, { signal: controller.signal });
        if (controller.signal.aborted) return;
        const results = data.results.map(item => view === 'browse' ? { book: item } : item);
        mergeBooks(results.map(item => item.book));
        setItems(results.map(item => ({ id: item.book.id, reason: item.reason })));
        setCount(data.count ?? results.length);
        setNext(data.next || null);
        if (view === 'browse' && !search && !genre) setFeatured(previous => previous.length ? previous : results.slice(0, 3).map(item => item.book.id));
        if (view === 'foryou') setNotice(data.personalised
          ? 'Picked for you from your ratings and from readers with similar taste.'
          : `${signedIn ? 'Rate' : 'Sign in and rate'} a few books to get personal recommendations. Until then, here is what readers like most.`);
      } catch (error) {
        if (!controller.signal.aborted) setError(error.message);
      } finally { if (!controller.signal.aborted) setLoading(false); }
    }
    load();
    return () => controller.abort();
  }, [view, search, genre, ordering, revision, token, signedIn, request, mergeBooks]);

  async function loadMore() {
    if (!next || paging.current || !active.current) return;
    const controller = active.current;
    paging.current = true;
    setLoadingMore(true);
    try {
      // Keep requests on this origin when Django generates an absolute next URL.
      const url = new URL(next, location.origin);
      const data = await request(url.pathname + url.search, { signal: controller.signal });
      if (controller.signal.aborted) return;
      const results = data.results.map(item => view === 'ratings' ? item.book : item);
      mergeBooks(results);
      setItems(previous => {
        const known = new Set(previous.map(item => item.id));
        return [...previous, ...results.filter(book => !known.has(book.id)).map(book => ({ id: book.id }))];
      });
      setCount(data.count);
      setNext(data.next || null);
      setNotice('');
    } catch (error) {
      if (!controller.signal.aborted) setNotice(`Could not load more books: ${error.message}`);
    } finally {
      if (!controller.signal.aborted) { paging.current = false; setLoadingMore(false); }
    }
  }

  const removeItem = useCallback(id => {
    if (!items.some(item => item.id === id)) return;
    setItems(previous => previous.filter(item => item.id !== id));
    setCount(previous => Math.max(0, previous - 1));
  }, [items]);

  return { items, featured, count, next, loading, loadingMore, error, notice, loadMore, removeItem };
}
