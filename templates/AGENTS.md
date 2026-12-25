# templates/AGENTS.md — Frontend rules

Rules for server-rendered templates and static styling. Read the root
`AGENTS.md` first. See `docs/frontend.md` for layout, component, map, and
migration guidance.

## Structure

- Build new screens as Django templates. Every page extends `app_shell.html`
  (sidebar, top bar, message area) via its `content` block; `base.html` holds
  the document head and CDN includes. Django remains the system of record and
  the authorization boundary.
- Use Flowbite components (plain HTML + Tailwind data attributes, no React) for
  interactive primitives such as dropdowns. Put reusable markup in
  `templates/components/` and shared bespoke styling in `static/css/app.css`;
  extend through classes rather than copying screen-specific versions.
- Page-specific scripts (ECharts, MapLibre) load lazily in the page's
  `{% block scripts %}`, not globally.

## Design tokens

- **Public-facing pages** (marketing, authentication, shared public components)
  follow `DESIGN.md` at the repo root: the Forest/Lime/Cream/Ink brand palette,
  editorial typography, authentic-imagery rules, and `.verdant-site` components.
  The rules below govern the **product UI** (dashboards, maps, tables). Keep the
  two surfaces' palettes separate — do not paint dashboards with the brand lime,
  and do not reuse the dense product chrome on marketing pages.
- Use Tailwind CSS design tokens for color, spacing, typography, radius,
  elevation, and breakpoints. Avoid arbitrary values unless the design cannot
  be represented by an existing token.
- Use Inter for product UI. Use a neutral slate palette and one `brand` accent
  token (initially emerald 600, `#059669`) for primary actions, active states,
  and focus treatment. Do not introduce competing accent colors.
- Base layout spacing on an 8 px rhythm. Use a 10 px default component/card
  radius, thin neutral borders, and very subtle shadows. Strong shadows are
  reserved for temporary overlays that need separation.
- Constrain normal application content to 1440 px and center it, while allowing
  an intentional map workspace to use the full available viewport.
- Maintain a clear typography hierarchy and compact professional dashboard
  density. Dense does not mean cramped: labels, units, grouping, and scan paths
  must remain obvious.
- Do not use gradients except in a separately approved marketing hero. Avoid
  glassmorphism, decorative blur, oversized radii, excessive cards, and emojis
  as interface icons.
- Use Lucide icons only. Every icon-only control needs an accessible label;
  icons supplement text and never communicate status by themselves.

## Charts and maps

- Use Apache ECharts for analytical charts. Charts need units, legends,
  accessible summaries/tables, loading/empty/error states, and responsive
  resizing. Do not put authoritative calculations in chart configuration.
- Use MapLibre GL for farm maps. Keep map state/presentation in the browser,
  while permissions, catalog metadata, analysis, and authoritative geometry
  remain server-side. Leaflet is not a second supported map stack.

## Responsive and accessible

- Build mobile-first. Required widths are 320 px, 375 px, 768 px, 1024 px,
  and 1440 px. No page may create accidental horizontal scrolling.
- At narrow widths, collapse navigation, stack forms, turn dense tables into
  cards or controlled horizontal regions, and place map detail in a sheet or
  drawer. Maps and charts need explicit responsive heights.
- Touch targets must be at least 44×44 CSS pixels. Support keyboard operation,
  visible focus, semantic HTML, screen readers, reduced motion, and WCAG 2.2
  AA contrast.
- Provide skeleton/loading, empty, validation, error, offline/poor-network,
  and permission-denied states. Never render a blank map or chart as the only
  failure signal. Reuse the same state components and tone across all screens.
- Optimize for Philippine rural connectivity: route-level code splitting,
  lazy-load maps/charts, compress assets, avoid unnecessary animation, use
  lightweight previews first, and never download a source GeoTIFF to render a
  map.
- Keep server responses tenant-scoped. A hidden button is not authorization;
  the backend must independently enforce every action and asset request.
- Add component tests for interaction and accessibility, plus responsive
  browser tests for critical flows before replacing a prototype screen.
