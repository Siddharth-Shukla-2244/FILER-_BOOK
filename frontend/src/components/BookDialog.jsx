import { useEffect, useState } from 'react';
import { useAuth } from '../hooks/useAuth.jsx';
import BookCard, { Cover, Stars, ratingSummary, safeUrl } from './BookCard.jsx';
import Dialog from './Dialog.jsx';

export default function BookDialog({ book, books, mergeBooks, onOpen, onRate, pendingRatings, onClose }) {
  const { request, token } = useAuth();
  const [similar, setSimilar] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setSimilar([]);
    setError('');
    request(`/api/books/${book.id}/similar/?limit=8`, { signal: controller.signal }).then(data => {
      if (controller.signal.aborted) return;
      mergeBooks(data.map(item => item.book));
      setSimilar(data.map(item => ({ id: item.book.id, reason: item.reason })));
    }).catch(error => { if (!controller.signal.aborted) setError(error.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [book.id, token, request, mergeBooks]);
  const link = safeUrl(book.link);
  return <Dialog id="bookDialog" className="book-dialog" label="book details" onClose={onClose}>
    <p className="eyebrow">BETWEEN THE COVERS</p>
    <div id="bookDetail"><div className="detail" data-book-id={book.id}>
      <div className="cover"><Cover key={book.id} book={book} /></div>
      <div><h2>{book.title}</h2><p className="meta">{book.authors.join(', ') || 'Unknown author'}</p>
        <p className="meta">{[book.genres.map(genre => genre.name).join(', '), book.first_publish_year && `First published ${book.first_publish_year}`].filter(Boolean).join(' · ')}</p>
        <Stars key={book.id} book={book} onRate={onRate} busy={pendingRatings.has(book.id)} />
        <p className="meta rating-summary">{ratingSummary(book)}</p>
        {link && <a href={link} target="_blank" rel="noopener noreferrer">View on Open Library →</a>}
      </div>
    </div></div>
    <h3>You might also like</h3>
    {loading && <p className="meta" role="status">Finding similar stories…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {!loading && !error && !similar.length && <p className="meta">No similar books yet.</p>}
    <div className="grid compact" id="similar" aria-busy={loading}>{similar.map(item => <BookCard key={item.id} book={books[item.id]} reason={item.reason} onOpen={onOpen} onRate={onRate} busy={pendingRatings.has(item.id)} />)}</div>
  </Dialog>;
}
