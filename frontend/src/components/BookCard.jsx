import { useState } from 'react';

export function safeUrl(value) {
  if (!value) return '';
  try {
    const url = new URL(value, location.origin);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : '';
  } catch { return ''; }
}

export function Cover({ book }) {
  const src = safeUrl(book.cover_url);
  const [loadedSrc, setLoadedSrc] = useState(null);
  const [failedSrc, setFailedSrc] = useState(null);
  const colours = ['#234d51', '#4c3666', '#2d4565', '#623d54', '#575135'];
  return <span className={`cover-art${loadedSrc === src ? ' loaded' : ''}`}>
    <span className="fallback" aria-hidden="true" style={{ backgroundColor: colours[Number(book.id) % colours.length] }}>
      <span className="fallback-edition">THE FILER LIBRARY</span>
      <span className="fallback-title">{book.title}</span>
      <span className="fallback-author">{book.authors[0] || 'A story to discover'}</span>
    </span>
    {src && failedSrc !== src && <img src={src} alt="" loading="lazy" decoding="async"
      onLoad={event => event.currentTarget.naturalWidth > 1 ? setLoadedSrc(src) : setFailedSrc(src)} onError={() => setFailedSrc(src)} />}
  </span>;
}

export function ratingSummary(book) {
  return book.rating_count ? `★ ${book.rating_avg.toFixed(1)} · ${book.rating_count} rating${book.rating_count === 1 ? '' : 's'}` : 'No ratings yet';
}

export function Stars({ book, onRate, busy }) {
  const [hover, setHover] = useState(null);
  const [error, setError] = useState('');
  async function rate(score) {
    setError('');
    try { await onRate(book, score); } catch (error) { setError(error.message); }
  }
  return <>
    <div className="stars" role="group" aria-label={`Rate ${book.title}`} onMouseLeave={() => setHover(null)}>
      {[1, 2, 3, 4, 5].map(score => <button key={score} type="button" data-score={score} disabled={busy}
        className={score <= (hover ?? book.user_rating ?? 0) ? 'on' : ''} aria-label={`${score} star${score === 1 ? '' : 's'}`}
        aria-pressed={book.user_rating === score} onMouseEnter={() => setHover(score)} onFocus={() => setHover(score)} onBlur={() => setHover(null)} onClick={() => rate(score)}>★</button>)}
      <button type="button" className="clear" aria-label="Clear my rating" hidden={!book.user_rating} disabled={busy} onClick={() => rate(null)}>clear</button>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
  </>;
}

export default function BookCard({ book, reason, onOpen, onRate, busy }) {
  return <article className="card" data-book-id={book.id}>
    <button className="cover" type="button" aria-label={`Details for ${book.title}`} onClick={() => onOpen(book.id)}><Cover book={book} /><span className="cover-open" aria-hidden="true">↗</span></button>
    <div className="body">
      <button className="title" type="button" title={book.title} onClick={() => onOpen(book.id)}>{book.title}</button>
      <span className="meta">{book.authors.join(', ') || 'Unknown author'}</span>
      <span className="meta book-category">{[book.genres[0]?.name, book.first_publish_year].filter(Boolean).join(' · ')}</span>
      {book.ebook_access?.startsWith('public') && <span className="badge">Free to read</span>}
      {reason && <span className="reason">{reason}</span>}
      <div className="rating-row"><span className="meta rating-summary">{ratingSummary(book)}</span>
        <div className="rating-input"><span className="rating-label">Your rating</span><Stars book={book} onRate={onRate} busy={busy} /></div>
      </div>
    </div>
  </article>;
}
