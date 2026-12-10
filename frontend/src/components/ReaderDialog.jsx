import { useEffect, useRef, useState } from 'react';
import Dialog from './Dialog.jsx';
import { streamBookText } from '../lib/bookText.js';

const READER_PREFIX = 'https://archive.org/embed/';
const PHONE = '(max-width: 740px)';
const BATCH = 120; // paragraphs added per step, so even a long novel opens instantly
const FONT_KEY = 'filer.readerFont';
const FONT_SIZES = [15, 17, 19, 21, 24];
const PATIENCE = 10_000; // ms to wait for the first text before showing the scan instead

// Only Internet Archive's embeddable reader is ever framed.
export function readerSrc(url) {
  return typeof url === 'string' && url.startsWith(READER_PREFIX) && /^[A-Za-z0-9._-]+$/.test(url.slice(READER_PREFIX.length)) ? url : '';
}

const stored = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
const store = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* reading still works without storage */ } };

export default function ReaderDialog({ book, url, onClose }) {
  const src = readerSrc(url);
  const archiveId = src.slice(READER_PREFIX.length);
  const phone = useRef(typeof matchMedia === 'function' && matchMedia(PHONE).matches).current;
  // Scanned pages are tiny on a phone, so phones start in text mode; larger screens start with the scan.
  const [mode, setMode] = useState(phone ? 'text' : 'scan');
  // status: idle | loading | ready | unavailable. `complete` turns true when the whole book has arrived.
  const [text, setText] = useState({ status: 'idle', paragraphs: [], complete: false });
  const [wantText, setWantText] = useState(phone); // set once; the download then continues whatever is on screen
  const [slow, setSlow] = useState(false);
  const [shown, setShown] = useState(BATCH);
  const [font, setFont] = useState(() => Math.min(FONT_SIZES.length - 1, Math.max(0, Number(stored(FONT_KEY, 1)) || 0)));
  const scroller = useRef(null);
  const sentinel = useRef(null);
  const restored = useRef(false);
  const saveTimer = useRef(null);
  const positionKey = `filer.position.${archiveId}`;

  // The text is streamed once, the first time text mode is wanted. The
  // Internet Archive's file servers are sometimes slow, so paragraphs are
  // shown as they arrive rather than after the whole book has downloaded.
  useEffect(() => {
    if (!src || !wantText) return;
    const controller = new AbortController();
    setText({ status: 'loading', paragraphs: [], complete: false });
    const unavailable = () => {
      if (controller.signal.aborted) return;
      setText({ status: 'unavailable', paragraphs: [], complete: false });
      setMode('scan');
    };
    streamBookText(archiveId, controller.signal, batch => {
      if (!controller.signal.aborted) setText(current => ({ status: 'ready', paragraphs: current.paragraphs.concat(batch), complete: false }));
    }).then(found => {
      if (controller.signal.aborted) return;
      if (found) setText(current => ({ ...current, complete: true }));
      else unavailable();
    }).catch(() => {
      // A connection that drops part-way keeps what has already arrived.
      if (!controller.signal.aborted) setText(current => current.status === 'ready' ? { ...current, complete: true } : (unavailable(), current));
    });
    return () => controller.abort();
  }, [src, archiveId, wantText]);

  // If no text has arrived after a while, show the scanned pages meanwhile.
  useEffect(() => {
    if (text.status !== 'loading' || mode !== 'text') return;
    const timer = setTimeout(() => { setSlow(true); setMode('scan'); }, PATIENCE);
    return () => clearTimeout(timer);
  }, [text.status, mode]);

  const ready = text.status === 'ready';
  const reading = mode === 'text' && ready;

  // Return to where the reader left off in this book, once that part has arrived.
  useEffect(() => {
    if (!reading || restored.current || !scroller.current) return;
    const position = stored(positionKey, null);
    const wanted = Math.max(BATCH, Number(position?.shown) || 0);
    if (!position?.top) { restored.current = true; return; }
    if (text.paragraphs.length < wanted && !text.complete) return;
    if (shown < Math.min(wanted, text.paragraphs.length)) { setShown(Math.min(wanted, text.paragraphs.length)); return; }
    restored.current = true;
    scroller.current.scrollTop = Number(position.top) || 0;
  }, [reading, positionKey, text.paragraphs.length, text.complete, shown]);

  useEffect(() => { if (mode !== 'text') restored.current = false; }, [mode]); // the text view is rebuilt on return
  useEffect(() => () => clearTimeout(saveTimer.current), []);

  // Add more paragraphs as the end comes into view.
  useEffect(() => {
    if (!reading || !sentinel.current) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) setShown(count => Math.max(count, Math.min(text.paragraphs.length, count + BATCH)));
    }, { root: scroller.current, rootMargin: '1200px' });
    observer.observe(sentinel.current);
    return () => observer.disconnect();
  }, [reading, shown, text.paragraphs.length, text.complete]);

  if (!src) return null;
  function rememberPosition(event) {
    const top = event.currentTarget.scrollTop;
    clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => store(positionKey, { top, shown }), 300);
  }
  function resize(step) {
    const next = Math.min(FONT_SIZES.length - 1, Math.max(0, font + step));
    setFont(next);
    store(FONT_KEY, next);
  }
  const atEnd = text.complete && shown >= text.paragraphs.length;
  function showText() { setWantText(true); setSlow(false); setMode('text'); }

  return <Dialog id="readerDialog" className="reader-dialog" label={`reader for ${book.title}`} onClose={onClose}>
    <div className="reader-heading">
      <div><p className="eyebrow">NOW READING</p><h2>{book.title}</h2></div>
      <a href={src.replace('/embed/', '/details/')} target="_blank" rel="noopener noreferrer">Open in a new tab ↗</a>
    </div>
    <div className="reader-toolbar">
      <div className="reader-modes" role="group" aria-label="How to show the book">
        <button type="button" id="textMode" aria-pressed={mode === 'text'} disabled={text.status === 'unavailable'} onClick={showText}>Text</button>
        <button type="button" id="scanMode" aria-pressed={mode === 'scan'} onClick={() => setMode('scan')}>Scanned pages</button>
      </div>
      {reading && <div className="reader-font" role="group" aria-label="Text size">
        <button type="button" id="fontSmaller" aria-label="Smaller text" disabled={font === 0} onClick={() => resize(-1)}>A−</button>
        <button type="button" id="fontLarger" aria-label="Larger text" disabled={font === FONT_SIZES.length - 1} onClick={() => resize(1)}>A+</button>
      </div>}
    </div>
    {text.status === 'unavailable' && <p className="meta reader-note" id="readerNote" role="status">This book has no clean text version, so its scanned pages are shown. Pinch to zoom on a phone.</p>}
    {slow && text.status !== 'unavailable' && mode === 'scan' && <p className="meta reader-note" id="readerNote" role="status">{ready
      ? 'The text version is ready. Tap Text to read it.'
      : 'The text is taking a while to arrive, so the scanned pages are shown meanwhile.'}</p>}
    {mode === 'text' && !ready && <p className="meta reader-loading" id="readerLoading" role="status">Preparing the text…</p>}
    {reading && <div className="reader-text" id="readerText" ref={scroller} tabIndex={0} aria-label={`Text of ${book.title}`}
      style={{ fontSize: `${FONT_SIZES[font]}px` }} onScroll={rememberPosition}>
      {text.paragraphs.slice(0, shown).map((paragraph, index) => <p key={index}>{paragraph}</p>)}
      {atEnd ? <p className="reader-end">— The end —</p> : <>
        {shown >= text.paragraphs.length && <p className="reader-end" role="status">Loading more of the book…</p>}
        <div ref={sentinel} className="reader-sentinel" aria-hidden="true" />
      </>}
    </div>}
    {/* The sandbox lets the reader run but stops it navigating or scripting this page. */}
    {mode === 'scan' && <iframe id="readerFrame" title={`${book.title}, scanned pages from the Internet Archive`} src={src}
      sandbox="allow-scripts allow-same-origin allow-popups" allow="fullscreen" referrerPolicy="no-referrer" />}
    <p className="meta">{reading ? 'Text recognised from the scanned book, so a few words may be wrong.' : 'Free to read, provided by the Internet Archive.'}</p>
  </Dialog>;
}
