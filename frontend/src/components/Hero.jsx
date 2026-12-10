import Icon from './Icon.jsx';
import { Cover } from './BookCard.jsx';

export default function Hero({ hidden, books, onOpen, onRecommend }) {
  return <section className="hero" id="hero" hidden={hidden} aria-labelledby="heroTitle">
    <div className="hero-copy">
      <p className="eyebrow"><span className="tiny-line" /> FOR THE LOVE OF A GOOD BOOK</p>
      <h1 id="heroTitle">Your next chapter<br />starts <em>here.</em></h1>
      <p className="hero-description">Some books find you at just the right time.<br /> Discover the stories you’ll want to get lost in.</p>
      <div className="hero-actions"><a className="primary" href="#collection">Explore the collection <Icon name="arrow" /></a><button className="text-button" id="heroRecommend" type="button" onClick={onRecommend}>Find my next read <span aria-hidden="true">↗</span></button></div>
      <p className="hero-note"><Icon name="spark" /> A world of books. A little more you.</p>
    </div>
    <div className="hero-art">
      <div className="orbit orbit-one" aria-hidden="true" /><div className="orbit orbit-two" aria-hidden="true" />
      <span className="art-star star-one" aria-hidden="true">✳</span><span className="art-star star-two" aria-hidden="true">✧</span>
      <p className="art-caption">GOOD STORIES STAY WITH YOU</p>
      <div className="featured-books" id="featuredBooks" aria-label="Books to discover">{books.map(book => <button key={book.id} className="featured-book" type="button" title={book.title} aria-label={`Discover ${book.title}`} onClick={() => onOpen(book.id)}><Cover book={book} /></button>)}</div>
      <div className="art-footer"><span className="edition-label">THE FILER COLLECTION</span><span className="art-handwriting">One more page.</span></div>
    </div>
  </section>;
}
