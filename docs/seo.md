# SEO, social, and answer-engine metadata

How Verdant's **public-facing** pages are made findable by search engines and
answer engines (Google, Bing, and LLM answer engines that read structured
data). This covers the marketing landing page only; the product UI
(`app_shell.html`) and authentication pages are deliberately kept out of the
index.

Status: **implemented**. Scope is the single public landing page today; extend
the same scaffold when more public pages (about, legal, blog) are added.

## Canonical site identity

Absolute links (canonical, Open Graph, sitemap, JSON-LD) are built from one
setting so staging never emits production URLs:

- `SITE_URL` — `base.py`, from `DJANGO_SITE_URL` (default `https://verdant.ph`,
  no trailing slash). **Set this per environment.** In production it is wired
  through `render.yaml`.
- `SITE_NAME` — `"Verdant"`.

Both are exposed to every template by
`apps/core/context_processors.py:site_meta`, registered in `TEMPLATES`. Never
hard-code a hostname in a template; build on `{{ SITE_URL }}`.

## Head metadata (`templates/base.html`)

Every page inherits an overridable metadata scaffold via template blocks:

| Block | Default | Purpose |
|-------|---------|---------|
| `title` | Verdant + tagline | `<title>` |
| `meta_description` | product summary | search snippet |
| `meta_robots` | `index, follow` | crawl directive |
| `canonical` | `{{ SITE_URL }}{{ request.path }}` | duplicate-URL defense |
| `og_type` / `og_title` / `og_description` / `og_url` / `og_image` / `og_image_alt` | sensible defaults | Open Graph (Facebook, LinkedIn, Messenger, Viber) |
| `twitter_title` / `twitter_description` / `twitter_image` | sensible defaults | Twitter/X `summary_large_image` card |
| `head_extra` | empty | per-page JSON-LD and other head tags |

`og:locale` is `en_PH`. The social image defaults to `img/hero-plantation.jpg`
(a dedicated 1200×630 share image can replace it later).

### Private pages are not indexed

`app_shell.html` (all dashboards, maps, tables) and `accounts/login.html`
override `meta_robots` with `noindex, nofollow`. Only the marketing page is
crawlable. This is a crawl hint, **not** an authorization boundary — tenancy
scoping in `apps/core/access.py` remains the real control.

## Structured data (`templates/marketing/landing.html`)

The landing page emits one JSON-LD `@graph` in `head_extra`:

- **Organization** — name, logo, area served (Philippines), contact email.
- **WebSite** — publisher link, `inLanguage: en-PH`.
- **Service** — the imagery catalog, with an `OfferCatalog` listing the
  products (NDVI crop health, drought/water stress, tree counts, agronomist
  review).
- **FAQPage** — five Q&As that answer engines can quote directly.

**Honesty rule (see `DESIGN.md` §8 and `apps/AGENTS.md` §5):** structured data
must match the current phase. The FAQ states plainly that Verdant does **not**
fly drones and that analysis is decision support needing field verification. Do
not add schema for photogrammetry, auto-diagnosis, prescriptions, fake ratings,
or review counts the product does not have.

## Crawler files

- `GET /robots.txt` — `TemplateView` over `templates/robots.txt`
  (`text/plain`). Allows `/`, disallows every app/admin/api/media path, and
  points to the sitemap.
- `GET /sitemap.xml` — `TemplateView` over `templates/sitemap.xml`
  (`application/xml`). Lists the landing page today; add a `<url>` per public
  page as the public surface grows.

Both resolve `SITE_URL` at render time, so each environment advertises its own
origin.

## When adding a new public page

1. Extend `base.html`; override `meta_description`, the `og_*`, and
   `twitter_*` blocks with page-specific copy.
2. Add page-appropriate JSON-LD in `head_extra` (keep claims honest).
3. Add a `<url>` entry to `templates/sitemap.xml`.
4. Leave `meta_robots` at the default so it is indexed; set `noindex, nofollow`
   only for private or thin pages.
