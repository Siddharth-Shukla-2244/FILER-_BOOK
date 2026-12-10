import Icon from './Icon.jsx';
import { Cover } from './BookCard.jsx';

export default function Hero({ hidden, books, onOpen, onRecommend }) {
  return <section className="hero" id="hero" hidden={hidden} aria-labelledby="heroTitle">
    <div className="hero-copy">
      <p className="eyebrow hero-eyebrow"><span className="signal-dot" /> A NEW DIMENSION OF DISCOVERY</p>
      <h1 id="heroTitle">A new world.<br />On every <em>page.</em></h1>
      <p className="hero-description">Go beyond the familiar. Discover extraordinary books,<br className="desktop-break" /> follow your curiosity, and find a story that feels like you.</p>
      <div className="hero-actions"><a className="primary" href="#collection">Explore the collection <Icon name="arrow" /></a><button className="text-button" id="heroRecommend" type="button" onClick={onRecommend}>Find my next read <span aria-hidden="true">↗</span></button></div>
      <p className="hero-note"><span className="note-symbol"><Icon name="spark" /></span> Less searching. More finding yourself.</p>
    </div>
    <div className="hero-art">
      <div className="portal-glow" aria-hidden="true" />
      <div className="orbit orbit-one" aria-hidden="true" /><div className="orbit orbit-two" aria-hidden="true" /><div className="orbit orbit-three" aria-hidden="true" />
      <span className="art-star star-one" aria-hidden="true">+</span><span className="art-star star-two" aria-hidden="true">+</span>
      <div className="art-caption"><span className="signal-dot" /> THE DISCOVERY SPACE <span className="art-coordinate" aria-hidden="true">FILER</span></div>
      <div className="featured-books" id="featuredBooks" aria-label="Books to discover">{books.map(book => <button key={book.id} className="featured-book" type="button" title={book.title} aria-label={`Discover ${book.title}`} onClick={() => onOpen(book.id)}><Cover book={book} /></button>)}</div>
      <div className="art-footer"><span className="edition-label">SELECTED FROM THE COLLECTION</span><span className="art-handwriting">Open a book. Enter another world. <Icon name="arrow" /></span></div>
    </div>
  </section>;
}
