import Dialog from './Dialog.jsx';

const READER_PREFIX = 'https://archive.org/embed/';

// Only Internet Archive's embeddable reader is ever framed.
export function readerSrc(url) {
  return typeof url === 'string' && url.startsWith(READER_PREFIX) && /^[A-Za-z0-9._-]+$/.test(url.slice(READER_PREFIX.length)) ? url : '';
}

export default function ReaderDialog({ book, url, onClose }) {
  const src = readerSrc(url);
  if (!src) return null;
  return <Dialog id="readerDialog" className="reader-dialog" label={`reader for ${book.title}`} onClose={onClose}>
    <div className="reader-heading">
      <div><p className="eyebrow">NOW READING</p><h2>{book.title}</h2></div>
      <a href={src.replace('/embed/', '/details/')} target="_blank" rel="noopener noreferrer">Open in a new tab ↗</a>
    </div>
    {/* The sandbox lets the reader run but stops it navigating or scripting this page. */}
    <iframe id="readerFrame" title={`${book.title}, full text from the Internet Archive`} src={src}
      sandbox="allow-scripts allow-same-origin allow-popups" allow="fullscreen" referrerPolicy="no-referrer" />
    <p className="meta">Free to read, provided by the Internet Archive.</p>
  </Dialog>;
}
