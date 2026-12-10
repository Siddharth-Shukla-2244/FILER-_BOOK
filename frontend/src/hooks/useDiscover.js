import { useCallback, useEffect, useRef, useState } from 'react';
import { useAuth } from './useAuth.jsx';

export const MIN_DISCOVER_LENGTH = 3;

// Searches every book on Open Library (through our API) for the current query.
// Items are either previews ({ remote: true, ... }) or catalogue books ({ id }).
export default function useDiscover({ query, enabled, mergeBooks }) {
  const { request, token } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState('');
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const active = useRef(null);
  const wanted = enabled && query.length >= MIN_DISCOVER_LENGTH;

  const accept = useCallback(data => {
    const results = data.results.map(item => item.remote ? item : { id: item.book.id });
    mergeBooks(data.results.filter(item => !item.remote).map(item => item.book));
    setHasMore(Boolean(data.has_more));
    return results;
  }, [mergeBooks]);

  useEffect(() => {
    setItems([]);
    setError('');
    setPage(1);
    setHasMore(false);
    setLoadingMore(false);
    if (!wanted) { setLoading(false); active.current = null; return; }
    const controller = new AbortController();
    active.current = controller;
    setLoading(true);
    request(`/api/books/discover/?${new URLSearchParams({ q: query })}`, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setItems(accept(data)); })
      .catch(error => { if (!controller.signal.aborted) setError(error.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [query, wanted, token, request, accept]);

  async function loadMore() {
    const controller = active.current;
    if (!controller || !hasMore || loadingMore) return;
    setLoadingMore(true);
    try {
      const data = await request(`/api/books/discover/?${new URLSearchParams({ q: query, page: page + 1 })}`, { signal: controller.signal });
      if (controller.signal.aborted) return;
      const results = accept(data);
      setItems(previous => {
        const known = new Set(previous.map(item => item.remote ? item.openlibrary_key : `id:${item.id}`));
        return [...previous, ...results.filter(item => !known.has(item.remote ? item.openlibrary_key : `id:${item.id}`))];
      });
      setPage(page + 1);
    } catch (error) {
      if (!controller.signal.aborted) setError(error.message);
    } finally {
      if (!controller.signal.aborted) setLoadingMore(false);
    }
  }

  // A preview that has just been saved to the catalogue becomes a normal book.
  const markSaved = useCallback((key, id) => {
    setItems(previous => previous.map(item => item.remote && item.openlibrary_key === key ? { id } : item));
  }, []);

  return { wanted, items, loading, loadingMore, error, hasMore, loadMore, markSaved };
}
