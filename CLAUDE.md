# Climate Change Management Information System (CCMIS)

## System Context

Government-grade Climate Change Management Information System for the
National Directorate for Climate Change (NDCC), Timor-Leste — the GCF
National Designated Authority. Used for:

* Climate project tracking & progress monitoring (M&E)
* Budget management (national and donor-funded projects, USD)
* GIS mapping of environmental data (PostGIS / Leaflet)
* Funding-partner (GCF, GEF, AF…) portfolio tracking
* Risk and disaster tracking
* Policy, compliance and donor reporting

The UI must be enterprise-grade, clean, and suitable for government use —
like a national climate platform or a UN / World Bank reporting system.

---

## UI Stack (do not deviate)

* **Bootstrap 5 only** — no TailwindCSS, no Material UI
* **Django template system** — server-rendered pages
* **ModernAdmin theme** (vendored at `static/modernadmin/`) provides the
  layout shell, components and dark mode
* **`static/css/ccmis.css`** — the design-token override layer; ALL global
  styling changes go here, never edit the vendored theme files
* **HTMX** for partial page updates (pagination, filters, live search)
* **Leaflet** for maps, **Chart.js** for charts
* **Bootstrap Icons** (`bi-*`)

---

## Design Tokens

* Font: **Inter** (Google Fonts; theme font vars overridden in ccmis.css)
* Background: light `#f5f7fb`; dark mode via the theme's `data-theme="dark"`
* Cards: **borderless, soft shadow, rounded-4 (1rem)** — handled globally by
  ccmis.css; just write `<div class="card">`
* Buttons: `rounded-3`; primary actions `btn btn-primary rounded-3 px-4`
  (blue, controlled use); secondary `btn btn-outline-secondary rounded-3`
* Money: **always USD** — `${{ value|floatformat:0|intcomma }}` in templates
  (`django.contrib.humanize` is installed), `'$' + Number(v).toLocaleString()`
  in JS

---

## Layout Structure

Every management page extends `templates/management/base.html`:

1. Top header (`.header`) — branding, theme toggle, user, logout
2. Left sidebar (`.sidebar` / `.sidebar-nav`) — icon navigation, submenus via
   `has-submenu` + `nav-submenu`, active state required
3. Main content (`.main` > `.main-content`)
4. Offcanvas (right) for drill-down details; map control panels float on maps

Start page content with the page-header partial:

```django
{% include "management/_page_header.html" with page_title=_("Title") header_action_url=... header_action_label=... %}
```

---

## Component Inventory (reuse, don't reinvent)

| Need | Use |
| --- | --- |
| KPI stat card (dashboards) | theme `card stat-card card-lift` or `card widget-stat` in `dashboard-grid dashboard-grid-4` |
| Compact KPI chip (list pages) | `.card.kpi-chip` pattern (see progress/project list) |
| Tracking status badge | `{% include "management/_tracking_badge.html" with status=... %}` |
| Status/role badges | `badge text-bg-*` — ccmis.css renders them as **soft pill chips** automatically |
| Progress bars | `.progress` (rounded pills via tokens), thin variant `height:6–8px` |
| Activity feed | theme `activity-item / activity-icon / activity-content` |
| Milestones | theme `milestone-item / milestone-date / milestone-info` |
| Workload bars | theme `workload-item / workload-bar` |
| Empty results | `.empty-state` block (icon + message + hint), never a bare text row |

---

## Tables

```html
<div class="table-responsive">
  <table class="table align-middle table-hover">
```

* Headers are styled globally as quiet uppercase labels — keep `thead` plain
* No `table-bordered`; soft row hover comes from tokens
* Lists must be **paginated (default 10 rows, selectable 10/25/50/100)**,
  **searchable**, and **filterable**

---

## HTMX Interaction Rules

* Pagination, filters and search swap a **panel partial**, not the page:
  view returns the partial when `request.headers.get("HX-Request")`
* Always set `hx-push-url="true"` so URLs stay shareable
* Live search: `hx-trigger="input changed delay:400ms, search"`
* Loading feedback: `hx-indicator` on the swapped panel (tokens dim it)
* Filter-aware stats live INSIDE the swapped panel so they update together
* Destructive actions: `hx-post` + `hx-confirm="…?"` — base.html renders the
  question in the shared `#confirmModal` (never the native browser dialog)
* Child-record forms open in the shared offcanvas (`hx-get` into `#ocFormBody`,
  `hx-post` back; success returns 204 + `HX-Refresh`)

---

## GIS / Map Rules

* Full-width map layout; the national dashboard (`/dashboard/`) is full-bleed
* Floating elements on the map: KPI chips (top-left), layer/filter control
  panel (top-right), legend (bottom-left); all dark-mode aware
* Project markers: `circleMarker` colored by status —
  ACTIVE `#16a34a`, PLANNED `#0ea5e9`, ON_HOLD `#f59e0b`, COMPLETED `#64748b`
* Risk zones: FLOOD `#2563eb`, LANDSLIDE `#b45309`, COASTAL `#0891b2`,
  FOREST_FIRE `#dc2626`, DROUGHT `#ca8a04`
* Boundaries served simplified (`/manage/areas/boundaries/`); choropleth
  modes for project count / budget
* Leaflet in a hidden container must init on reveal + `invalidateSize()`
* All spatial data SRID 4326

---

## Charts (Chart.js)

* `Chart.defaults.font.family = "'Inter', system-ui, sans-serif"`
* Bar charts for budgets (Allocated `#3b82f6` vs Spent `#10b981`,
  `borderRadius: 4`), line charts for progress/trends (0–100% axis),
  doughnut only when necessary (`cutout: '62%'`, legend bottom)
* Pass data via `{{ data|json_script:"id" }}`, never inline JS construction

---

## Forms

* `BootstrapModelForm` auto-applies form classes; labels are semibold
* Spacing `mb-3`/`mb-4`; comfortable inputs (tokens add padding)
* Geometry fields use the Leaflet widget (`{{ form.media }}` /
  `{% leaflet_css/js plugins="forms" %}`)
* Save = `btn btn-primary rounded-3 px-4`; include validation messages

---

## UX Rules

* Reduce cognitive load; data clarity first; minimize clicks
* Every list: search + filters + pagination; every long wait: indicator;
  every empty result: `.empty-state`
* Keep map ↔ list ↔ detail interactions synchronized where shown together
* Dark mode must work on every new component (`[data-theme="dark"]` overrides)
* i18n: wrap user-facing strings in `{% trans %}` (Tetum/Portuguese/English)
* RBAC in templates: gate actions with `user.is_admin_role` /
  `user.can_write_projects`; enforcement stays in views/mixins

---

## What to Avoid

* Default Bootstrap admin look; solid loud badges (tokens make them soft)
* Overcrowded dashboards — split analytics (Dashboard) from operations (List)
* Tiny fonts/buttons, excess borders, flashy animations (≤200ms ease only)
* Full-page reloads where HTMX panels exist
* Editing vendored theme files (`static/modernadmin/`)
* Duplicating rules — `.cursorrules` is a pointer to this file
