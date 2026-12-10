import { test, expect } from '@playwright/test';

const fantasy = { id: 1, name: 'Fantasy', slug: 'fantasy' };
const mystery = { id: 2, name: 'Mystery', slug: 'mystery' };
const books = Array.from({ length: 30 }, (_, index) => ({
  id: index + 1, title: index === 0 ? 'The Hobbit' : `Story ${String(index + 1).padStart(2, '0')}`,
  authors: ['A Reader'], genres: [index % 2 ? mystery : fantasy], first_publish_year: 1937,
  cover_url: '', link: 'https://openlibrary.org/works/OL1W', rating_count: 2, rating_avg: 4, user_rating: null,
}));

const dracula = { id: 101, title: 'Dracula', authors: ['Bram Stoker'], genres: [{ id: 3, name: 'Horror', slug: 'horror' }], first_publish_year: 1897,
  cover_url: '', link: 'https://openlibrary.org/works/OL85892W', rating_count: 0, rating_avg: 0, user_rating: null, ebook_access: 'public' };
const modern = { ...dracula, id: 102, title: 'A Modern Vampire', authors: ['Someone Living'], first_publish_year: 2019, link: 'https://openlibrary.org/works/OL2W', ebook_access: 'borrowable' };
const remote = { '/works/OL85892W': dracula, '/works/OL2W': modern };
const preview = (key, book) => ({ remote: true, openlibrary_key: key, title: book.title, authors: book.authors, first_publish_year: book.first_publish_year, cover_url: '', ebook_access: book.ebook_access });
const longDescription = 'A count leaves his castle in Transylvania for London. '.repeat(12).trim();

async function mockApi(page) {
  const ratings = new Map();
  const saved = new Map(); // books imported from Open Library during the test
  await page.route('**/api/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const signedIn = request.headers().authorization === 'Token test-token';
    const book = item => ({ ...item, user_rating: signedIn ? ratings.get(item.id) ?? null : null });
    const respond = (body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    if (path === '/api/genres/') return respond([fantasy, mystery]);
    if (['/api/auth/register/', '/api/auth/login/'].includes(path)) {
      if (request.postDataJSON().password === 'wrong') return respond({ detail: 'Invalid username or password.' }, 400);
      return respond({ token: 'test-token', user: { id: 1, username: request.postDataJSON().username } });
    }
    if (path === '/api/auth/me/') return respond(signedIn ? { id: 1, username: 'reader' } : { detail: 'Invalid token.' }, signedIn ? 200 : 401);
    if (path === '/api/auth/logout/') return route.fulfill({ status: 204 });
    if (/\/rating\/$/.test(path)) {
      if (!signedIn) return respond({ detail: 'Sign in required.' }, 401);
      const id = Number(path.split('/')[3]);
      if (request.method() === 'DELETE') ratings.delete(id);
      else ratings.set(id, request.postDataJSON().score);
      return respond({ user_rating: ratings.get(id) ?? null, rating_count: ratings.has(id) ? 3 : 2, rating_avg: ratings.has(id) ? (8 + ratings.get(id)) / 3 : 4 });
    }
    if (path === '/api/books/discover/') {
      const found = url.searchParams.get('q').toLowerCase().includes('dracula');
      return respond({ count: found ? 2 : 0, page: 1, has_more: false, results: found ? Object.entries(remote).map(([key, item]) =>
        saved.has(item.id) ? { remote: false, book: book(item) } : preview(key, item)) : [] });
    }
    if (path === '/api/books/import/') {
      const item = remote[request.postDataJSON().openlibrary_key];
      if (!item) return respond({ openlibrary_key: ['Enter a valid value.'] }, 400);
      const created = !saved.has(item.id);
      saved.set(item.id, item);
      return respond(book(item), created ? 201 : 200);
    }
    if (/\/details\/$/.test(path)) {
      const id = Number(path.split('/')[3]);
      if (id === dracula.id) return respond({ id, description: longDescription, ebook_access: 'public', read_url: 'https://archive.org/embed/dracula00stok_8', borrow_url: '', complete: true });
      if (id === modern.id) return respond({ id, description: 'A short blurb.', ebook_access: 'borrowable', read_url: '', borrow_url: modern.link, complete: true });
      return respond({ id, description: '', ebook_access: 'no_ebook', read_url: '', borrow_url: '', complete: true });
    }
    if (/\/similar\/$/.test(path)) return respond(books.slice(1, 4).map(item => ({ book: book(item), reason: 'By the same author' })));
    if (path === '/api/recommendations/') return respond({ personalised: ratings.size > 0, results: books.filter(item => !ratings.has(item.id)).slice(0, 6).map(item => ({ book: book(item), reason: 'Popular with readers' })) });
    if (path === '/api/books/' || path === '/api/ratings/') {
      let results = books.filter(item => path !== '/api/ratings/' || ratings.has(item.id));
      if (url.searchParams.get('search')) results = results.filter(item => item.title.toLowerCase().includes(url.searchParams.get('search').toLowerCase()));
      if (url.searchParams.get('genre')) results = results.filter(item => item.genres[0].slug === url.searchParams.get('genre'));
      if (url.searchParams.get('ordering') === 'title') results = [...results].sort((a, b) => a.title.localeCompare(b.title));
      const offset = url.searchParams.get('page') === '2' ? 24 : 0;
      return respond({ count: results.length, next: results.length > offset + 24 ? 'http://127.0.0.1:8000/api/books/?page=2' : null,
        results: results.slice(offset, offset + 24).map(item => path === '/api/ratings/' ? { book: book(item), score: ratings.get(item.id) } : book(item)) });
    }
    return respond({ detail: 'Not found' }, 404);
  });
}

async function ready(page) { await expect(page.locator('#grid')).toHaveAttribute('aria-busy', 'false'); }

test.beforeEach(async ({ page }) => {
  await mockApi(page);
  await page.goto('/');
  await ready(page);
});

test('browse, pagination, search, genre, sorting, and layout controls', async ({ page }) => {
  await expect(page.locator('#grid article')).toHaveCount(24);
  await expect(page.locator('.featured-book')).toHaveCount(3);
  await page.locator('#more').click();
  await expect(page.locator('#grid article')).toHaveCount(30);
  await page.locator('#search').fill('hobbit');
  await expect(page.locator('#grid article')).toHaveCount(1);
  await expect(page.locator('#resultsLabel')).toContainText('hobbit');
  await page.locator('#search').fill('no-such-book');
  await expect(page.locator('#status')).toHaveText('No books found.');
  await page.locator('#emptyAction').click();
  await page.locator('[data-slug="mystery"]').click();
  await expect(page.locator('#grid article')).toHaveCount(15);
  await expect(page.locator('#hero')).toBeHidden();
  await page.locator('#ordering').selectOption('title');
  await ready(page);
  await expect(page.locator('#grid .title').first()).toHaveText('Story 02');
  await page.locator('#listView').click();
  await expect(page.locator('#grid')).toHaveClass('grid list-view');
  await page.locator('#gridView').click();
  await page.locator('#resetFilters').click();
  await expect(page.locator('#hero')).toBeVisible();
  await page.keyboard.press('/');
  await expect(page.locator('#search')).toBeFocused();
});

test('register, persist session, synchronize ratings, clear ratings, and logout', async ({ page }) => {
  await page.locator('#grid .stars button[data-score="5"]').first().click();
  await expect(page.locator('#authDialog')).toBeVisible();
  await page.locator('#authSwitch').click();
  await expect(page.locator('input[name="password"]')).toHaveAttribute('autocomplete', 'new-password');
  await page.locator('input[name="username"]').fill('reader');
  await page.locator('input[name="password"]').fill('a-long-password-9');
  await page.locator('#authSubmit').click();
  await expect(page.locator('#account')).toContainText('reader');
  await ready(page);
  await page.locator('#grid .stars button[data-score="5"]').first().click();
  await expect(page.locator('#grid .stars button[data-score="5"]').first()).toHaveAttribute('aria-pressed', 'true');
  await page.locator('#grid .cover').first().click();
  await page.locator('#bookDetail [data-score="3"]').click();
  await expect(page.locator('#bookDetail [data-score="3"]')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('#grid .stars button[data-score="3"]').first()).toHaveAttribute('aria-pressed', 'true');
  await page.keyboard.press('Escape');
  await page.reload();
  await expect(page.locator('#account')).toContainText('reader');
  await page.locator('[data-view="ratings"]').click();
  await expect(page.locator('#grid article')).toHaveCount(1);
  await page.locator('#grid .clear').click();
  await expect(page.locator('#status')).toHaveText('You have not rated any books yet.');
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page.locator('#status')).toHaveText('Sign in to see the books you have rated.');
  expect(await page.evaluate(() => localStorage.getItem('filer.token'))).toBeNull();
});

test('login errors, recommendation prompts, and expired tokens', async ({ page }) => {
  await page.locator('[data-view="foryou"]').click();
  await expect(page.locator('#notice')).toContainText('Sign in and rate');
  await expect(page.locator('#filters')).toBeHidden();
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.locator('input[name="username"]').fill('reader');
  await page.locator('input[name="password"]').fill('wrong');
  await page.locator('#authSubmit').click();
  await expect(page.locator('#authError')).toHaveText('Invalid username or password.');
  await page.keyboard.press('Escape');
  await page.evaluate(() => { localStorage.setItem('filer.token', 'expired'); localStorage.setItem('filer.user', JSON.stringify({ username: 'old-reader' })); });
  await page.reload();
  await expect(page.locator('#account')).toHaveText('Sign in');
  await ready(page);
  await expect(page.locator('#grid article')).toHaveCount(24);
});

test('failed catalogue requests recover and stale searches cannot replace newer results', async ({ page }) => {
  await page.route('**/api/books/?**', route => route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"Temporarily unavailable"}' }));
  await page.locator('#ordering').selectOption('newest');
  await expect(page.locator('#status')).toContainText('Temporarily unavailable');
  await page.unroute('**/api/books/?**');
  await page.locator('#emptyAction').click();
  await expect(page.locator('#grid article')).toHaveCount(24);
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route('**/api/books/?**search=slow**', async route => { await gate; await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ count: 1, next: null, results: [books[2]] }) }).catch(() => {}); });
  await page.locator('#search').fill('slow');
  await expect(page.locator('#resultsLabel')).toContainText('slow');
  await page.locator('#search').fill('hobbit');
  await expect(page.locator('#grid .title')).toHaveText('The Hobbit');
  release();
  await expect(page.locator('#grid .title')).toHaveText('The Hobbit');
});

test('responsive layout, keyboard dialogs, and covers without images', async ({ page }) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  for (const width of [1440, 1024, 768, 640, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  await page.locator('.featured-book').first().click();
  await expect(page.locator('#bookDetail .fallback-title')).toHaveText('The Hobbit');
  await page.keyboard.press('Escape');
  await expect(page.locator('#bookDialog')).toHaveCount(0);
  await expect(page.locator('.featured-book').first()).toBeFocused();
  expect(errors).toEqual([]);
});

test('rating a related book does not change the count of unrelated recommendations', async ({ page }) => {
  await page.evaluate(() => { localStorage.setItem('filer.token', 'test-token'); localStorage.setItem('filer.user', JSON.stringify({ username: 'reader' })); });
  await page.reload();
  await page.locator('[data-view="foryou"]').click();
  await expect(page.locator('#collectionCount')).toHaveText('6 picks');
  await page.route('**/api/books/*/similar/?*', route => route.fulfill({ contentType: 'application/json', body: JSON.stringify([{ book: books[29], reason: 'A related story' }]) }));
  await page.locator('#grid .cover').first().click();
  await page.locator('#similar .cover').click();
  await expect(page.locator('#bookDetail h2')).toHaveText('Story 30');
  await page.locator('#bookDetail [data-score="5"]').click();
  await expect(page.locator('#bookDetail [data-score="5"]')).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('#collectionCount')).toHaveText('6 picks');
});

test('search reaches Open Library, saves a book on open, and reads public-domain books in the app', async ({ page }) => {
  const framed = [];
  await page.route('https://archive.org/**', route => { framed.push(route.request().url()); return route.fulfill({ contentType: 'text/html', body: '<p>reader</p>' }); });
  await page.locator('#search').fill('dr');
  await ready(page);
  await expect(page.locator('#discover')).toHaveCount(0); // too short to search the wider catalogue
  await page.locator('#search').fill('dracula');
  await expect(page.locator('#discoverGrid .remote-card')).toHaveCount(2);
  await expect(page.locator('#status')).toContainText('Open Library has it');
  await expect(page.locator('#discoverGrid .remote-card').first().locator('.badge')).toHaveText('Free to read');
  await expect(page.locator('#discoverGrid .remote-card').nth(1).locator('.badge')).toHaveCount(0);

  // Clicking a readable book opens its content directly, with no page in between.
  await page.locator('#discoverGrid .remote-card .title').first().click();
  await expect(page.locator('#readerDialog')).toBeVisible();
  await expect(page.locator('#readerDialog h2')).toHaveText('Dracula');
  await expect(page.locator('#readerFrame')).toHaveAttribute('src', 'https://archive.org/embed/dracula00stok_8');
  await page.keyboard.press('Escape');
  await expect(page.locator('#readerDialog')).toHaveCount(0);

  // Closing the reader leaves the book's own page, and it does not reopen by itself.
  await expect(page.locator('#bookDetail h2')).toHaveText('Dracula');
  await expect(page.locator('#description')).toContainText('A count leaves his castle');
  await expect(page.locator('#description')).toHaveClass(/clamped/);
  await page.getByRole('button', { name: 'Read more' }).click();
  await expect(page.locator('#description')).not.toHaveClass(/clamped/);
  await expect(page.locator('#borrowBook')).toHaveCount(0);
  await expect(page.locator('#recordLink')).toHaveCount(0);
  await expect(page.locator('#readerDialog')).toHaveCount(0);

  await page.locator('#readBook').click();
  await expect(page.locator('#readerDialog')).toBeVisible();
  await expect(page.locator('#readerFrame')).toHaveAttribute('src', 'https://archive.org/embed/dracula00stok_8');
  await expect(page.locator('#readerFrame')).toHaveAttribute('sandbox', 'allow-scripts allow-same-origin allow-popups');
  await expect.poll(() => [...new Set(framed)]).toEqual(['https://archive.org/embed/dracula00stok_8']);
  await page.keyboard.press('Escape');
  await expect(page.locator('#readerDialog')).toHaveCount(0);
  await expect(page.locator('#bookDialog')).toBeVisible(); // only the reader closed
  await page.keyboard.press('Escape');

  // The saved book is now an ordinary catalogue book that can be rated.
  await expect(page.locator('#discoverGrid .remote-card')).toHaveCount(1);
  await expect(page.locator('#discoverGrid [data-book-id="101"] .stars')).toBeVisible();

  await page.locator('#discoverGrid .remote-card .title').click();
  await expect(page.locator('#bookDetail h2')).toHaveText('A Modern Vampire');
  await expect(page.locator('#borrowBook')).toHaveAttribute('href', 'https://openlibrary.org/works/OL2W');
  await expect(page.locator('#readBook')).toHaveCount(0);
  await expect(page.locator('#accessNote')).toContainText('still in copyright');
  await expect(page.locator('#readerDialog')).toHaveCount(0); // nothing to open for a book in copyright
  await page.keyboard.press('Escape');

  // A catalogue book with no free copy anywhere says so instead of opening anything.
  await page.locator('#search').fill('hobbit');
  await page.locator('#grid .title').click();
  await expect(page.locator('#accessNote')).toContainText('No free online copy');
  await expect(page.locator('#recordLink')).toHaveAttribute('href', 'https://openlibrary.org/works/OL1W');
  await expect(page.locator('#readerDialog')).toHaveCount(0);
});

test('a scan found on the Internet Archive opens like any free book', async ({ page }) => {
  await page.route('https://archive.org/**', route => route.fulfill({ contentType: 'text/html', body: '<p>reader</p>' }));
  await page.route('**/api/books/1/details/', route => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 1, description: '', ebook_access: 'public_archive', read_url: 'https://archive.org/embed/Godan-Hindi', borrow_url: '', complete: true }) }));
  await page.locator('#grid .cover').first().click();
  await expect(page.locator('#readerFrame')).toHaveAttribute('src', 'https://archive.org/embed/Godan-Hindi');
  await page.keyboard.press('Escape');
  await expect(page.locator('#readBook')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('#grid [data-book-id="1"] .badge')).toHaveText('Free to read');
});

test('Open Library failures are explained and never frame an unexpected address', async ({ page }) => {
  await page.route('**/api/books/import/', route => route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"This book could not be loaded from Open Library."}' }));
  await page.locator('#search').fill('dracula');
  await page.locator('#discoverGrid .remote-card .cover').first().click();
  await expect(page.locator('#importError')).toContainText('could not be loaded');
  await expect(page.locator('#bookDialog')).toHaveCount(0);
  await page.unroute('**/api/books/import/');

  await page.route('**/api/books/101/details/', route => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 101, description: '', ebook_access: 'public', read_url: 'https://evil.example/embed/x', borrow_url: 'javascript:alert(1)', complete: true }) }));
  await page.locator('#discoverGrid .remote-card .cover').first().click();
  await expect(page.locator('#bookDetail h2')).toHaveText('Dracula');
  await expect(page.locator('#aboutBook')).toContainText('No description is available');
  await expect(page.locator('#readBook')).toHaveCount(0);
  await expect(page.locator('#borrowBook')).toHaveCount(0);
  await page.keyboard.press('Escape');

  await page.route('**/api/books/discover/**', route => route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"Open Library is not responding right now."}' }));
  await page.locator('#search').fill('dracula again');
  await expect(page.locator('#discoverError')).toContainText('not responding');
  await expect(page.locator('#status')).toHaveText('No books found.');
});
