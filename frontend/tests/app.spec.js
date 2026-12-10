import { test, expect } from '@playwright/test';

const fantasy = { id: 1, name: 'Fantasy', slug: 'fantasy' };
const mystery = { id: 2, name: 'Mystery', slug: 'mystery' };
const books = Array.from({ length: 30 }, (_, index) => ({
  id: index + 1, title: index === 0 ? 'The Hobbit' : `Story ${String(index + 1).padStart(2, '0')}`,
  authors: ['A Reader'], genres: [index % 2 ? mystery : fantasy], first_publish_year: 1937,
  cover_url: '', link: 'https://openlibrary.org/works/OL1W', rating_count: 2, rating_avg: 4, user_rating: null,
}));

async function mockApi(page) {
  const ratings = new Map();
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
