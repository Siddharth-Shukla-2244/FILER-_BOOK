# Filer

A book recommendation web application with a React + Vite frontend and a
Django REST Framework / PostgreSQL backend. Readers browse and search a catalogue, rate books
from 1 to 5, and get recommendations based on their own ratings and on
readers with similar taste.

## Run it locally

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22.12+, npm, Docker and make.

```bash
make setup   # creates .env, installs dependencies, starts PostgreSQL, migrates, imports 586 books
make seed    # optional: synthetic readers and ratings so recommendations have data
make rn      # build React and start Django at http://127.0.0.1:8000
```

Run `make help` for every command. The same steps without make:

```bash
docker compose up -d --wait                # PostgreSQL on 127.0.0.1:5434
cp .env.example .env                       # local settings (DEBUG on)
uv sync                                    # install dependencies from uv.lock
npm ci --prefix frontend                   # install React/Vite from package-lock.json
npm run build --prefix frontend            # compile the frontend for Django
uv run python manage.py migrate
uv run python manage.py import_books
uv run python manage.py seed_demo_ratings  # optional
uv run python manage.py runserver
```

Open http://127.0.0.1:8000/. Create an admin login with
`make cs` and manage the catalogue at `/admin/`.

Run the tests (they need the database container) with `make test`.

Without uv, `pip install -r requirements.txt` in a virtualenv works too.
After changing dependencies in `pyproject.toml`, run `make lock`.

## React frontend

The UI lives in `frontend/src/`. `App.jsx` owns navigation and the shared book
state; `components/` contains the header, featured books, cards, ratings, and
accessible native dialogs. `useAuth` handles token sessions and API calls;
`useCatalogue` handles browsing, recommendations, pagination, and cancellation
of stale requests. Existing `filer.token` / `filer.user` browser sessions remain
compatible. The responsive dark interface uses cyan accents, layered book cards, and locally
hosted Manrope and Space Grotesk fonts. Decorative animation respects reduced-motion preferences.

For frontend development with hot reload, keep Django running and use a second
terminal:

```bash
make rn                  # terminal 1: Django API + built React app on port 8000
make frontend-dev        # terminal 2: React hot reload on http://127.0.0.1:5173
```

Vite proxies `/api/` to Django, so no CORS changes are necessary. For a different
Django port, use `DJANGO_API_URL=http://127.0.0.1:8010 make frontend-dev`.
`make frontend-build` rebuilds the assets served at Django's root URL.

Production uses one Django service. Vite builds fingerprinted assets and a
manifest in `static/frontend/`; `config/views.py` reads that manifest for the
Django shell. WhiteNoise serves the collected JavaScript and CSS. `render.yaml`
builds React before `collectstatic`. Generated bundles and `node_modules` are
ignored by Git; commit the npm lockfile and rebuild on deployment.

Browser tests use deterministic API fixtures and do not change the database:

```bash
cd frontend
npx playwright install chromium            # first time only
npm test
```

Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to use an existing Chrome/Chromium binary.
Tests cover browsing, pagination, filtering, search races, authentication,
session restoration/expiry, rating synchronization, error recovery, dialogs,
and mobile layouts. Run the Django shell integration tests with
`uv run python manage.py test config`.

## API

All endpoints are under `/api/`. Reading is public; rating needs a token sent
as `Authorization: Token <token>`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/books/` | List books. `search`, `genre` (slug), `ordering` (`popular`, `rating`, `title`, `newest`, `oldest`), `page`, `page_size` |
| GET | `/api/books/{id}/` | One book |
| GET | `/api/books/discover/` | Search every book on Open Library. `q` (3+ characters), `page` (1-10). Catalogue books come back in full, others as previews |
| POST | `/api/books/import/` | Save an Open Library work to the catalogue: `{"openlibrary_key": "/works/OL…W"}`. Returns the book; safe to repeat |
| GET | `/api/books/{id}/details/` | Description, `ebook_access`, `read_url` (free-to-read books only) and `borrow_url`. Fetched from Open Library on first use, then stored |
| GET | `/api/books/{id}/similar/` | Similar books, each with a reason. `limit` |
| PUT | `/api/books/{id}/rating/` | Rate or re-rate: `{"score": 1-5}` |
| DELETE | `/api/books/{id}/rating/` | Clear your rating |
| GET | `/api/genres/` | Genres with book counts |
| GET | `/api/recommendations/` | Personal picks when signed in with ratings, otherwise popular books. `limit` |
| GET | `/api/ratings/` | Your ratings |
| POST | `/api/auth/register/` | `{"username", "password"}` → `{"token", "user"}` |
| POST | `/api/auth/login/` | `{"username", "password"}` → `{"token", "user"}` |
| POST | `/api/auth/logout/` | Revoke the token |
| GET | `/api/auth/me/` | Current user |

## How recommendations work

See `books/recommender.py`. Two signals are blended, 60/40:

- **Collaborative filtering (item-to-item).** Two books are similar when the
  same readers rated both 4 or higher. A candidate scores the sum of its
  similarity to each book you liked.
- **Content.** Your ratings become genre and author weights (a 5 counts for a
  genre, a 1 counts against it), and unread books are scored against them.

New users with no ratings get popular books, ranked by a Bayesian average so
that a single 5-star rating does not top the list. Every recommendation
carries a `reason` explaining why it was picked.

Results are cached (Django's cache, in-process by default): a user's
recommendations until they next rate a book or 5 minutes pass, and a book's
similar titles for 10 minutes. This suits a catalogue of thousands of books.
For a much larger one, precompute the similarities in a scheduled job, and
with several server processes configure a shared cache such as Redis in
`CACHES` so they all see the same entries.

## Any book, and reading it

The catalogue starts with the bundled snapshot but is not limited to it.

- **Search.** A search of 3 or more characters also queries Open Library
  (`/api/books/discover/`), and those results appear under "More from Open
  Library". Searching saves nothing.
- **Save on open.** Opening one of those results saves it to the catalogue
  (`/api/books/import/`). From then on it is an ordinary book: it can be
  rated, appears in local search, and takes part in recommendations. The
  client sends only the Open Library key; the server reads the book's data
  from Open Library itself. Its genres are derived from Open Library's
  subjects (`GENRE_KEYWORDS` in `books/openlibrary.py`).
- **Description.** The first time any book is opened, its description and
  reading availability are fetched and stored (`/api/books/{id}/details/`).
- **Reading.** Clicking a book that is free to read opens it straight away in
  Internet Archive's reader inside the app; closing the reader shows the
  book's page (rating, description, similar books) with a "Read this book"
  button. Books still in copyright cannot be shown in full; they get a
  "Borrow on Open Library" link instead.
- **Text mode.** Scanned pages are hard to read on a phone, so the reader
  also has a text mode (the default on screens up to 740px wide). The browser
  streams the scan's recognised text straight from archive.org, cleans it
  into paragraphs (`frontend/src/lib/bookText.js`) and shows it as it
  arrives, with adjustable text size and a remembered reading position. Books
  whose recognised text is unusable (many non-Latin scans, such as Hindi)
  stay on scanned pages, and so does a download that produces nothing within
  10 seconds, until its text arrives.
- **Internet Archive fallback.** Open Library has no linked scan for many
  books, especially non-English ones (Premchand's *Godan*, for example). For
  those the server searches archive.org directly (`books/archive.py`) and
  uses the most-downloaded open scan whose title and creator match. Because
  archive.org uploads come from the public, this only happens when every
  author of the book is recorded as having died at least 70 years ago;
  otherwise the book stays unreadable. Such books have
  `ebook_access: "public_archive"`.

The server calls Open Library with an 8-second timeout, caches searches for
10 minutes, and rate-limits these endpoints per visitor (`OPENLIBRARY_THROTTLE_RATE`,
default `90/min`; `OPENLIBRARY_IMPORT_THROTTLE_RATE`, default `20/min`). Saving
a book needs no login, so that limit is what bounds how fast visitors can grow
the catalogue. If Open Library is down, the local catalogue keeps working and
the page says the wider search is unavailable.

## Search

Search uses a PostgreSQL full-text index (`Book.search_vector`, GIN) over
title, author names and genre names. Every word must match and each matches
as a prefix, so `conan doy` finds Arthur Conan Doyle.

## Data

`books/data/openlibrary_books.json` is a snapshot of the most-published works
in 12 subjects from [Open Library](https://openlibrary.org/). Refresh it with
`python manage.py import_books --fetch`. Cover images are loaded from Open
Library's cover service at view time. Books that visitors open from the
Open Library search are added on top of the snapshot (see above); re-running
`import_books` leaves them in place.

`seed_demo_ratings` creates fake readers (`demo_reader_NN`, unable to log in)
so the recommender has data in development. Remove them with
`python manage.py seed_demo_ratings --clear` before real users arrive.

## Deployment

`render.yaml` describes a Render web service plus PostgreSQL database.
Production needs `DJANGO_SECRET_KEY`, `DATABASE_URL` and, off Render,
`DJANGO_ALLOWED_HOSTS`.
