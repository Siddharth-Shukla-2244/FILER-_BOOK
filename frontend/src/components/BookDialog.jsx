import { useEffect, useRef, useState } from 'react';
import { useAuth } from '../hooks/useAuth.jsx';
import BookCard, { Cover, Stars, ratingSummary, safeUrl } from './BookCard.jsx';
import Dialog from './Dialog.jsx';
import { readerSrc } from './ReaderDialog.jsx';

const LONG_DESCRIPTION = 420;

export default function BookDialog({ book, books, mergeBooks, onOpen, onRate, onRead, pendingRatings, onClose }) {
  const { request, token } = useAuth();
  const [details, setDetails] = useState(null);
  const [detailsFailed, setDetailsFailed] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const onReadRef = useRef(onRead);
  onReadRef.current = onRead;
  useEffect(() => {
    const controller = new AbortController();
    setDetails(null);
    setDetailsFailed(false);
    setExpanded(false);
    request(`/api/books/${book.id}/details/`, { signal: controller.signal }).then(data => {
      if (controller.signal.aborted) return;
      setDetails(data);
      mergeBooks([{ id: data.id, ebook_access: data.ebook_access }]); // keeps the "Free to read" badge in step
      // A readable book opens straight away; closing the reader returns here.
      const url = readerSrc(data.read_url);
      if (url) onReadRef.current({ id: data.id }, url);
    }).catch(() => { if (!controller.signal.aborted) setDetailsFailed(true); });
    return () => controller.abort();
  }, [book.id, request, mergeBooks]);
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
  const description = details?.description || '';
  const long = description.length > LONG_DESCRIPTION;
  const readUrl = readerSrc(details?.read_url);
  const borrowUrl = safeUrl(details?.borrow_url);
  return <Dialog id="bookDialog" className="book-dialog" label="book details" onClose={onClose}>
    <p className="eyebrow">BETWEEN THE COVERS</p>
    <div id="bookDetail"><div className="detail" data-book-id={book.id}>
      <div className="cover"><Cover key={book.id} book={book} /></div>
      <div><h2>{book.title}</h2><p className="meta">{book.authors.join(', ') || 'Unknown author'}</p>
        <p className="meta">{[book.genres.map(genre => genre.name).join(', '), book.first_publish_year && `First published ${book.first_publish_year}`].filter(Boolean).join(' · ')}</p>
        <Stars key={book.id} book={book} onRate={onRate} busy={pendingRatings.has(book.id)} />
        <p className="meta rating-summary">{ratingSummary(book)}</p>
        <div className="detail-actions">
          {readUrl && <button type="button" className="primary" id="readBook" onClick={() => onRead(book, readUrl)}>Read this book</button>}
          {borrowUrl && <a className="ghost" id="borrowBook" href={borrowUrl} target="_blank" rel="noopener noreferrer">Borrow on Open Library ↗</a>}
          {!details && !detailsFailed && <span className="meta" role="status">Opening the book…</span>}
        </div>
        {details && !readUrl && <p className="meta access-note" id="accessNote">{borrowUrl
          ? 'This book is still in copyright, so the full text cannot be shown here. Open Library can lend you a copy.'
          : details.ebook_access === '' ? '' : 'No free online copy of this book could be found, so it cannot be opened here.'}
          {link && !borrowUrl && <> <a id="recordLink" href={link} target="_blank" rel="noopener noreferrer">See its catalogue record ↗</a></>}</p>}
      </div>
    </div>
    <div className="about-book" id="aboutBook" aria-busy={!details && !detailsFailed}>
      {!details && !detailsFailed && <p className="meta" role="status">Looking up this book…</p>}
      {(detailsFailed || (details && !details.complete && !description)) && <p className="meta">More about this book is unavailable right now.</p>}
      {description && <>
        <p className={`description${long && !expanded ? ' clamped' : ''}`} id="description">{description}</p>
        {long && <button type="button" className="link" aria-expanded={expanded} aria-controls="description" onClick={() => setExpanded(value => !value)}>{expanded ? 'Show less' : 'Read more'}</button>}
      </>}
      {details?.complete && !description && <p className="meta">No description is available for this book.</p>}
    </div></div>
    <h3>You might also like</h3>
    {loading && <p className="meta" role="status">Finding similar stories…</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {!loading && !error && !similar.length && <p className="meta">No similar books yet.</p>}
    <div className="grid compact" id="similar" aria-busy={loading}>{similar.map(item => <BookCard key={item.id} book={books[item.id]} reason={item.reason} onOpen={onOpen} onRate={onRate} busy={pendingRatings.has(item.id)} />)}</div>
  </Dialog>;
}
