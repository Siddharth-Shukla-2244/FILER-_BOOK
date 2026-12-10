import { useCallback, useEffect, useRef, useState } from 'react';
import { useAuth } from './hooks/useAuth.jsx';
import useCatalogue from './hooks/useCatalogue.js';
import Header from './components/Header.jsx';
import Hero from './components/Hero.jsx';
import Icon from './components/Icon.jsx';
import BookCard from './components/BookCard.jsx';
import BookDialog from './components/BookDialog.jsx';
import AuthDialog from './components/AuthDialog.jsx';

const headings = {
  browse: ['THE BOOKSHELF', 'Find your next great read.', 'Old favourites, new perspectives, and everything in between.'],
  foryou: ['A LITTLE MORE YOU', 'Your next favourite awaits.', 'Discover more of what moves you, one good book at a time.'],
  ratings: ['YOUR READING STORY', 'The books that left a mark.', 'Your ratings help the next great story find its way to you.'],
};

export default function App() {
  const { request, user, token } = useAuth();
  const [view, setView] = useState('browse');
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [genre, setGenre] = useState('');
  const [genres, setGenres] = useState([]);
  const [genreError, setGenreError] = useState(false);
  const [ordering, setOrdering] = useState('popular');
  const [layout, setLayout] = useState('grid');
  const [books, setBooks] = useState({});
  const [selectedId, setSelectedId] = useState(null);
  const [authMessage, setAuthMessage] = useState(null);
  const [revision, setRevision] = useState(0);
  const [pendingRatings, setPendingRatings] = useState(new Set());
  const ratingRequests = useRef(new Set());
  const sessionToken = useRef(token);
  const collectionRef = useRef(null);
  const mergeBooks = useCallback(items => setBooks(previous => {
    const next = { ...previous };
    for (const book of items) next[book.id] = { ...next[book.id], ...book };
    return next;
  }), []);
  const catalogue = useCatalogue({ view, search, genre, ordering, revision, mergeBooks });
  const currentView = useRef(view);
  currentView.current = view;

  useEffect(() => {
    const controller = new AbortController();
    request('/api/genres/', { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setGenres(data);
    }).catch(() => { if (!controller.signal.aborted) setGenreError(true); });
    return () => controller.abort();
  }, [request]);

  useEffect(() => {
    if (searchInput.trim() === search) return;
    const timer = setTimeout(() => { setSearch(searchInput.trim()); setView('browse'); }, 250);
    return () => clearTimeout(timer);
  }, [searchInput, search]);

  useEffect(() => {
    if (sessionToken.current === token) return;
    sessionToken.current = token;
    // User-specific scores must not survive logout or switching accounts.
    setBooks(previous => Object.fromEntries(Object.entries(previous).map(([id, book]) => [id, { ...book, user_rating: null }])));
  }, [token]);

  function selectView(next) { setSearchInput(''); setSearch(''); setView(next); }
  function resetFilters() { setGenre(''); selectView('browse'); }
  function recommend() {
    selectView('foryou');
    requestAnimationFrame(() => collectionRef.current?.scrollIntoView({ block: 'start' }));
  }
  async function rate(book, score) {
    if (!user) { setAuthMessage('Sign in to rate books and get recommendations.'); return; }
    if (ratingRequests.current.has(book.id)) return;
    const currentToken = token;
    ratingRequests.current.add(book.id);
    setPendingRatings(new Set(ratingRequests.current));
    try {
      const result = await request(`/api/books/${book.id}/rating/`, { method: score ? 'PUT' : 'DELETE', ...(score ? { body: { score } } : {}) });
      if (currentToken !== sessionToken.current) return;
      setBooks(previous => ({ ...previous, [book.id]: { ...previous[book.id], ...result } }));
      if (currentView.current === view && ((view === 'ratings' && !score) || view === 'foryou')) catalogue.removeItem(book.id);
    } finally {
      ratingRequests.current.delete(book.id);
      setPendingRatings(new Set(ratingRequests.current));
    }
  }
  const browse = view === 'browse';
  const filtered = Boolean(search || genre);
  const [eyebrow, title, description] = headings[view];
  const genreName = genres.find(item => item.slug === genre)?.name;
  const resultsLabel = browse ? [search ? `Results for “${search}”` : '', genreName].filter(Boolean).join(' · ') || 'All books' : view === 'foryou' ? 'Picked for your next chapter' : 'Your rated books';
  let emptyText = '', emptyLabel = '', emptyAction;
  if (!catalogue.loading) {
    if (catalogue.error) { emptyText = `Could not load books: ${catalogue.error}`; emptyLabel = 'Try again'; emptyAction = () => setRevision(value => value + 1); }
    else if (view === 'ratings' && !user) { emptyText = 'Sign in to see the books you have rated.'; emptyLabel = 'Sign in to your bookshelf'; emptyAction = () => setAuthMessage(''); }
    else if (!catalogue.items.length) {
      emptyText = view === 'ratings' ? 'You have not rated any books yet.' : view === 'foryou' ? 'Nothing to recommend yet.' : 'No books found.';
      if (filtered || view !== 'browse') { emptyLabel = view === 'ratings' ? 'Find a book to rate' : 'Explore all books'; emptyAction = resetFilters; }
    }
  }

  return <>
    <a className="skip-link" href="#collection">Skip to books</a>
    <Header view={view} onView={selectView} search={searchInput} onSearch={setSearchInput} onSignIn={setAuthMessage} />
    <main>
      <Hero hidden={!browse || filtered} books={catalogue.featured.map(id => books[id]).filter(Boolean)} onOpen={setSelectedId} onRecommend={recommend} />
      <section className="discovery-note" aria-label="About Filer">
        <p><Icon name="book" /> A home for curious readers</p><span className="note-divider" aria-hidden="true" />
        <p>Explore something new. Rate what you love. Find more of your kind.</p>
        <button type="button" id="howItWorks" className="text-button" onClick={recommend}>Make it personal <span aria-hidden="true">↗</span></button>
      </section>
      <section ref={collectionRef} id="collection" className="collection" aria-labelledby="collectionTitle" tabIndex={-1}>
        <div className="section-heading"><div><p className="eyebrow" id="sectionEyebrow">{eyebrow}</p><h2 id="collectionTitle">{title}</h2><p className="section-description" id="sectionDescription">{description}</p></div>
          <span className="collection-count" id="collectionCount" aria-live="polite">{!catalogue.loading && !catalogue.error && (view !== 'ratings' || user) ? `${catalogue.count.toLocaleString()} ${view === 'foryou' ? 'picks' : catalogue.count === 1 ? 'book' : 'books'}` : ''}</span>
        </div>
        <section className="filters" id="filters" aria-label="Filter books" hidden={!browse}>
          <div className="chips" id="genres" aria-label="Filter by genre">{genreError ? <span className="meta">Genres are unavailable right now. You can still search for a book.</span> : [{ name: 'All books', slug: '' }, ...genres].map(item =>
            <button key={item.slug} className="chip" type="button" data-slug={item.slug} aria-pressed={genre === item.slug} onClick={() => setGenre(item.slug)}>{item.name}</button>)}</div>
        </section>
        <div className="collection-toolbar"><div className="results-description"><span id="resultsLabel">{resultsLabel}</span><button type="button" className="reset-button" id="resetFilters" hidden={!browse || !filtered} onClick={resetFilters}>Clear filters <span aria-hidden="true">×</span></button></div>
          <div className="display-controls"><label className="sort" id="sortControl" hidden={!browse}>Sort by <select id="ordering" value={ordering} onChange={event => setOrdering(event.target.value)}>{[['popular', 'Most popular'], ['rating', 'Highest rated'], ['title', 'Title A–Z'], ['newest', 'Newest'], ['oldest', 'Oldest']].map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <div className="view-switch" role="group" aria-label="Book layout">{['grid', 'list'].map(value => <button key={value} type="button" id={`${value}View`} aria-label={`${value === 'grid' ? 'Grid' : 'List'} view`} aria-pressed={layout === value} onClick={() => setLayout(value)}><Icon name={value} /></button>)}</div>
          </div>
        </div>
        <p className="notice" id="notice" role="status" hidden={!catalogue.notice}>{catalogue.notice}</p>
        <div className={`grid${layout === 'list' ? ' list-view' : ''}`} id="grid" aria-label="Books" aria-busy={catalogue.loading}>
          {catalogue.loading ? Array.from({ length: 6 }, (_, index) => <div key={index} className="card skeleton" aria-hidden="true"><div className="cover" /><div className="skeleton-line" /><div className="skeleton-line" /></div>)
            : catalogue.items.map(item => <BookCard key={item.id} book={books[item.id]} reason={item.reason} onOpen={setSelectedId} onRate={rate} busy={pendingRatings.has(item.id)} />)}
        </div>
        <div className="empty-state" id="emptyState" hidden={!emptyText}><Icon name="book" /><p className="status" id="status" role="status" hidden={!emptyText}>{emptyText}</p><button type="button" className="ghost" id="emptyAction" hidden={!emptyLabel} onClick={emptyAction}>{emptyLabel}</button></div>
        <button className="more" id="more" type="button" hidden={!catalogue.next || catalogue.loading} disabled={catalogue.loadingMore} onClick={catalogue.loadMore}>{catalogue.loadingMore ? 'Finding more books…' : 'Discover more books'} <span aria-hidden="true">↓</span></button>
      </section>
      <aside className="personal-banner"><span className="banner-icon" aria-hidden="true">✧</span><div><h2>Good taste deserves good recommendations.</h2><p>Rate the books you’ve read. We’ll help you find the ones you’ll love.</p></div><button type="button" className="primary" id="personalize" onClick={recommend}>Discover your picks <Icon name="arrow" /></button></aside>
    </main>
    <footer className="footer"><a href="/" className="brand">filer<span className="brand-dot">.</span></a><p>A little less scrolling. A little more reading.</p><a href="https://openlibrary.org/" target="_blank" rel="noopener noreferrer">Books from Open Library <span aria-hidden="true">↗</span></a></footer>
    {selectedId !== null && books[selectedId] && <BookDialog book={books[selectedId]} books={books} mergeBooks={mergeBooks} onOpen={setSelectedId} onRate={rate} pendingRatings={pendingRatings} onClose={() => setSelectedId(null)} />}
    {authMessage !== null && <AuthDialog message={authMessage} onClose={() => setAuthMessage(null)} onSuccess={() => { setAuthMessage(null); setSelectedId(null); }} />}
  </>;
}
