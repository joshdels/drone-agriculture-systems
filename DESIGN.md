# DESIGN.md — Verdant visual identity

Permanent design standards for Verdant. Read this before building or restyling
any **public-facing** page (marketing, authentication, shared public
components). It complements, and does not replace, the product-UI rules in
`templates/AGENTS.md` (dashboards, maps, tables).

Verdant is a Philippine agricultural imagery catalog. The brand communicates
**agriculture first, technology second**: real plantations, editorial calm,
restrained software. The reference language is OneSoil's editorial agri-tech
feel, expressed through Verdant's own identity — never a copy of its assets.

---

## 1. Two surfaces

| Surface | Where | Character |
|---------|-------|-----------|
| **Public site** | Landing, auth, public pages | Editorial, photographic, spacious. Scoped under `.verdant-site`. |
| **Product UI** | `app_shell.html` dashboards, maps | Functional, map-first, information-dense. Emerald brand, `templates/AGENTS.md`. |

The two palettes are intentionally separate. Public-site tokens live scoped
under `.verdant-site` in `static/css/app.css` and must not leak into the app.

---

## 2. Color

Public-site palette (the "brand direction"):

| Token | Hex | Use |
|-------|-----|-----|
| Forest | `#173F35` | Headings, dark sections, primary brand green |
| Forest deep | `#0F2C25` | Deepest backgrounds, CTA base |
| Lime | `#C9E65A` | **Primary CTA only**, small accent markers, dot in wordmark |
| Lime deep | `#B7D842` | Lime hover, eyebrow accent on light |
| Cream | `#F4F3EB` | Default page background |
| Ink | `#202820` | Body text on light, footer background |
| Muted | `#5B6B61` | Secondary body text |
| White | `#FFFFFF` | Screenshot/card surfaces |

Rules:
- **Lime is a highlight, not a theme.** One lime element per viewport as a rule
  (the primary button). Never lime backgrounds for large areas, never lime body
  text on cream (fails contrast).
- Forest on cream and cream on forest are the two core text pairings; both meet
  WCAG 2.2 AA.
- No gradients (the hero is photography, not a gradient), no gradient text, no
  glassmorphism. The only backdrop blur allowed is the sticky header on scroll.

Product UI keeps emerald `#059669`/`#138a62` per `templates/AGENTS.md`. Do not
repaint dashboards with the public palette.

---

## 3. Typography

- **Inter** (already loaded) for everything. No second family.
- Display headings: weight 740–780, letter-spacing `-0.03em` to `-0.045em`,
  line-height 0.94–1.05. Tight, confident, lowercase-friendly.
- Hero: `clamp(3rem, 9vw, 6.6rem)`. Section H2: `clamp(2rem, 4.6vw, 3.4rem)`.
- Body: 1.0–1.3rem, line-height ~1.65, color muted/ink. Max line length ~60ch.
- Eyebrows: 0.78rem, uppercase, letter-spacing `0.14em`, weight 700.
- Wordmark is lowercase **`verdant.`** — the trailing dot is lime.

---

## 4. Layout & spacing

- Content shell: `min(100% - 40px, 1200px)`, centered (`.v-shell`). Hero image
  may widen to 1320px for impact.
- 8px spacing rhythm; section padding `clamp(72px, 10vw, 128px)`.
- **Asymmetry over grids.** Alternate image/text rows (`.v-row` /
  `.v-row-reverse`). Avoid uniform 3-up card walls — if you reach for a
  three-column card grid, reconsider.
- Radii: 14–24px on photos and screenshots; 999px pills/buttons. No oversized
  blob radii.
- Borders: a single hairline `rgba(23,63,53,0.14)`. Shadows only for the
  floating product screenshots over the dark section.

---

## 5. Imagery (non-negotiable)

- **Only authentic, licensed photography** of real plantations, drones, and
  Philippine agricultural landscapes. No AI-generated or fabricated imagery.
- **Never fabricate** orthomosaics, farm maps, dashboard statistics, customer
  data, or analysis results and present them as real. Removed assets: the old
  fake map illustration and invented stat tiles.
- Prefer, in order: real Verdant processing outputs and app screenshots →
  licensed stock (Pexels/Unsplash/Wikimedia). Log every file in
  `static/img/CREDITS.md` with source + license. Show a one-line license note
  in the footer.
- Optimize: resize to display width, strip EXIF, progressive JPEG (q68–82),
  `loading="lazy"` except the hero (`fetchpriority="high"`). Respect rural
  bandwidth — keep hero under ~600KB.
- Every `<img>` needs meaningful `alt`; decorative backgrounds use `alt=""`.

---

## 6. Components

- **Buttons** (`.v-btn`): pill. Primary = `.v-btn-lime` (lime fill, forest
  text). Secondary = `.v-btn-ghost` (hairline border). Min height 44px.
- **Capability pills** (`.v-pill`): label features honestly — `.v-pill-on`
  "Available" vs `.v-pill-soon` "In development". Keep marketing claims matched
  to the current phase (`docs/product-roadmap.md`); never imply photogrammetry,
  auto-diagnosis, or prescriptions the product does not do.
- **Header**: sticky, transparent over hero, cream + blur on scroll
  (`.is-scrolled`). Collapses to a hamburger below 900px.
- **Dark sections** (`.v-product`, `.v-cta`, footer): forest/ink grounds for
  product proof and closing CTA.

---

## 7. Motion & accessibility

- Subtle and purposeful only: header background transition, button hover lift
  (1px). No parallax, no autoplay, no decorative loops.
- Honor `prefers-reduced-motion` (already disables transitions site-wide).
- Mobile-first; verified at 320/375/768/1024/1440. No horizontal scroll.
- Semantic landmarks (`header/main/section/footer`), visible focus, keyboard
  operability, AA contrast. Icon-only controls carry `aria-label`.

---

## 8. Copy voice

Straight to the point. No eyebrow kickers / section labels above headings, no
filler or throat-clearing phrases ("Built for X", "Welcome back", "Inside the
workspace"), no generic SaaS filler ("revolutionary", "AI-powered insights"),
no fake metrics. Lead with the headline itself.

Plain, confident, specific to plantation work. Agriculture first. State what
Verdant does and, just as clearly, what it does not (it does not fly drones or
build orthomosaics). Short headlines; one idea each. Prefer cutting a word to
adding one.

---

## 9. Where it lives

- Markup: `templates/marketing/landing.html` (reference implementation).
- Styles: `.verdant-site` block in `static/css/app.css`.
- Assets + provenance: `static/img/` and `static/img/CREDITS.md`.

When building another public page (auth, legal, about), extend these tokens and
components rather than inventing new ones, and keep the product UI untouched.
