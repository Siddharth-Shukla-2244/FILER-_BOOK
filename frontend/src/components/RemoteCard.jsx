import { Cover } from './BookCard.jsx';

// A book that Open Library knows about but that is not in our catalogue yet.
// Opening it saves it to the catalogue, after which it behaves like any book.
export default function RemoteCard({ item, onOpen, busy }) {
  const book = { id: Number(item.openlibrary_key.replace(/\D/g, '')) || 0, title: item.title, authors: item.authors, cover_url: item.cover_url };
  return <article className="card remote-card" data-openlibrary-key={item.openlibrary_key} aria-busy={busy}>
    <button className="cover" type="button" disabled={busy} aria-label={`Details for ${item.title}`} onClick={() => onOpen(item)}><Cover book={book} /></button>
    <div className="body">
      <button className="title" type="button" disabled={busy} title={item.title} onClick={() => onOpen(item)}>{item.title}</button>
      <span className="meta">{item.authors.join(', ') || 'Unknown author'}</span>
      <span className="meta book-category">{[item.first_publish_year, 'Open Library'].filter(Boolean).join(' · ')}</span>
      {item.ebook_access === 'public' && <span className="badge">Free to read</span>}
      <span className="meta remote-hint" role={busy ? 'status' : undefined}>{busy ? 'Adding to Filer…' : 'Open to add it to Filer'}</span>
    </div>
  </article>;
}
