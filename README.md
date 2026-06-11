# Timor-Leste CCMIS

Climate Change Management Information System for the **National Directorate for
Climate Change (NDCC)**, Secretariat of State for Environment — Timor-Leste's
GCF National Designated Authority (NDA).

This is the **walking-skeleton MVP**: core data model on PostGIS, the three
spatial business rules, role-based access (RBAC), and a national Leaflet map
dashboard. Data entry is driven through the GeoDjango admin.

## Stack
- Django 5 + Django REST Framework + GeoDjango
- PostgreSQL 15 + PostGIS (mandatory)
- Leaflet (admin map widgets + dashboard)

## Run with Docker (recommended)

Docker handles the GDAL/GEOS/PROJ native toolchain, which is awkward to install
natively on Windows.

```bash
cp .env.example .env          # adjust SECRET_KEY etc.
docker compose up --build     # starts PostGIS + Django, runs migrations
```

Then, in a second terminal:

```bash
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_users         # one user per RBAC role
docker compose exec web python manage.py seed_portfolio     # full demo portfolio: 10 funders, 29 risk zones,
                                                            # 100 projects in all 14 municipalities with
                                                            # budgets, alignments and progress reports
# Load the 14 Timor-Leste municipalities (incl. RAEOA Oe-Cusse) from the bundled GeoJSON:
docker compose exec web python manage.py load_admin_boundaries static/tls.geojson --name-field NAME_1
# Load the full administrative hierarchy (65 posts + 442 sucos, with official TLS codes):
docker compose exec web python manage.py load_areas_sql static/areas.sql
```

- **Management UI (main app)**: http://localhost:8000/manage/
- National GIS dashboard: http://localhost:8000/manage/gis/
- Browsable API: http://localhost:8000/api/
- Django admin (ADMIN/superuser fallback): http://localhost:8000/admin/

## Management UI (`/manage/`)

A custom, Bootstrap-styled Django application — the primary way staff work with
the system (the Django admin is kept only as a superuser fallback). Server-rendered,
role-aware pages:

- **Projects** — split-view map (status-colored markers + risk-zone overlay)
  synced with the list; detail page with location map, progress timeline
  chart, risk exposure, budgets, updates, documents, alignments; create/edit
  with a Leaflet point-picker.
- **Progress Tracking** — climate-fund monitoring cockpit: physical progress
  vs budget utilization vs time elapsed per project, on-track / behind /
  stalled flags, filter by funding organization (GCF, GEF, AF…).
- **Funding Partners** — climate finance organizations with portfolio
  totals (projects, committed, disbursed); budget lines link to a funder.
- **Budgets / Updates / Documents / Strategic alignments** — managed from each
  project's detail page.
- **Risk zones & Administrative boundaries** — ADMIN-only CRUD with polygon
  editing.
- **Users & roles** — ADMIN-only; assign role + ministry unit (PRD §8.1 RBAC).
- **Audit Trail** — ADMIN/AUDITOR; full change history (who/what/when, old
  values via django-simple-history) across projects, budgets, progress
  reports, documents, GIS layers and users, plus authentication events
  (logins/logouts/failures) and CSV export (PRD §8.2 / §14).

Access is enforced by role at the view level via mixins in
`apps/management/mixins.py`: read for any authenticated role, write for
`OFFICER`/`ADMIN`, reference-data and user management for `ADMIN` only.

## Running natively (Windows)

Install GDAL/GEOS/PROJ via **OSGeo4W**, point `GDAL_LIBRARY_PATH` /
`GEOS_LIBRARY_PATH` at the OSGeo4W DLLs in your settings, run a local
PostgreSQL+PostGIS, set `DATABASE_URL` in `.env`, then:

```powershell
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

## Key API endpoints
| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/api/projects/` | Project CRUD |
| GET | `/api/projects/map/` | GeoJSON of project locations |
| GET | `/api/projects/in-risk-zones/` | Rule 1 — projects inside a risk zone |
| GET | `/api/projects/nearby/?lat=&lng=&radius=` | Rule 2 — proximity |
| GET | `/api/risk-zones/map/` | GeoJSON of risk zones |
| GET | `/api/municipalities/{id}/risk-summary/` | Rule 3 — municipal aggregation |
| GET | `/api/budgets/summary/` | Budget totals by funding source |
| POST | `/api/auth-token/` | Obtain an auth token |

## Tests

```bash
docker compose run --rm web python manage.py test apps
```

Covers business rules (tracking status, GCF fiscal-year window, spatial
rules), the RBAC matrix, HTMX flows, report exports and audit capture.

## RBAC roles
`ADMIN` (full), `OFFICER` (write projects), `VIEWER` (read-only),
`AUDITOR` (read-only; export reserved for a later milestone).

`seed_users` creates one demo account per role (password `ccmis12345`):

| Username | Role | Superuser | Unit |
|---|---|---|---|
| `admin_ndcc` | ADMIN | ✅ (Django `/admin/` access) | National Directorate for Climate Change (NDCC) |
| `officer_ndcc` | OFFICER | — | NDCC — Project Management Unit |
| `analyst_view` | VIEWER | — | Secretariat of State for Environment |
| `auditor_gcf` | AUDITOR | — | National Audit / GCF reporting |

## Out of scope (next milestones)
React SPA · Redis caching · PDF/Excel/GeoJSON exports · full analytical
dashboards · audit-log trail · satellite/AI/offline features.
