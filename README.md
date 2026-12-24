# BrandSight AI — AI Search Intelligence & Brand Visibility Platform

**BrandSight AI** is a B2B analytics platform for auditing how a target brand appears in collected AI-generated answers, benchmarking visibility against competitors, analyzing cited sources, identifying query-level visibility gaps, and generating evidence-linked Generative Engine Optimization (GEO) and Answer Engine Optimization (AEO) recommendations.

> **Integrity principle:** BrandSight AI audits *collected* AI responses using transparent, documented formulas. It does not guarantee AI rankings, scrape platforms in violation of terms, or present `synthetic_demo` records as live observations.

---

## Project Goals

1. Measure whether a target brand is mentioned, recommended, compared, negatively mentioned, or absent across a defined sample of collected AI responses.
2. Benchmark a target brand against 2–5 competitors across identical customer-intent queries.
3. Surface query-level visibility gaps where competitors appear and the target brand does not.
4. Extract and normalize URLs/domains actually cited in collected responses.
5. Convert observed evidence into prioritized, reviewable GEO/AEO recommendations.
6. Present findings through an interactive Streamlit dashboard, FastAPI backend, and exportable CSV/PDF audit reports.

---

## Implemented Capabilities (MVP)

- Brand, alias, competitor, and audit management
- Customer-intent query library across 6 intent categories
- Manual AI response entry and validated CSV import/export (zero paid API requirement)
- Brand/competitor detection and mention classification with human-review flags
- Auditable visibility metrics engine with documented denominators and sample sizes
- Competitor benchmarking and query-level gap analysis
- Citation URL extraction and normalized domain intelligence
- Evidence-linked GEO/AEO recommendation engine
- FastAPI REST API with OpenAPI docs
- 8-page Streamlit analytics dashboard
- Client-ready CSV and PDF audit report exports

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| Language | Python 3.11+ (verified on Python 3.13.5) |
| Database & ORM | SQLite, SQLAlchemy 2.0, Alembic |
| Backend API | FastAPI, Pydantic v2, Uvicorn |
| Analytics & URL Parsing | Pandas, NumPy, `tldextract` |
| Visualization & UI | Plotly, Streamlit |
| Reporting | CSV (`csv`), multi-page PDF (`matplotlib.backends.backend_pdf`) |
| Testing | Pytest, HTTPX |

---

## Project Structure

```text
Brandsight.ai/
├── app/
│   ├── config.py           # Environment-driven settings (pydantic-settings)
│   ├── main.py             # FastAPI application entry point & OpenAPI docs
│   ├── db/                 # Engine, session management, DB init & demo seed
│   ├── models/             # SQLAlchemy 2.0 ORM models (10 core tables)
│   ├── schemas/            # Pydantic v2 validation & analytics schemas
│   ├── services/           # Audit, query, response, detection, metrics, competitor, citation, recommendation & reporting services
│   └── api/                # FastAPI REST routes & structured error handlers
├── dashboard/
│   ├── app.py              # Streamlit 8-page dashboard entry point
│   ├── components/         # Shared layout, sidebar filters, provenance banners
│   └── pages_views/        # 8 interactive Plotly analytics & setup pages
├── data/                   # Local SQLite database directory (gitignored *.db)
├── docs/                   # Architecture, data dictionary, metrics, API guide & trackers
├── tests/                  # Pytest unit, API, AppTest, and clean-setup E2E tests
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Setup Instructions

1. **Create and activate a virtual environment (recommended):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   ```powershell
   Copy-Item .env.example .env
   ```
   By default, the app uses `sqlite:///./data/brandsight.db`.

4. **Initialize the SQLite database:**
   ```powershell
   python -m app.db.init_db
   ```
   To also load the explicitly labelled `synthetic_demo` dataset (safe and repeatable; never overwrites user audits):
   ```powershell
   python -m app.db.init_db --seed-demo
   ```

5. **Run the FastAPI backend:**
   ```powershell
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
   OpenAPI docs: `http://127.0.0.1:8000/docs`

6. **Run the Streamlit dashboard:**
   ```powershell
   streamlit run dashboard/app.py
   ```

7. **Run automated tests:**
   ```powershell
   pytest -v
   ```

---

## Implementation Status

| Component | Status | Notes |
| :--- | :--- | :--- |
| Phase 1 — Repository inspection & plan (`T01`) | Complete | Local workspace & remote verified |
| Phase 2 — Project scaffold & docs (`T02`, `T03`) | Complete | Modular layout, `.gitignore`, `.env.example`, `requirements.txt`, `docs/` |
| Phase 3 — SQLite database & models (`T04`) | Complete | 10 SQLAlchemy 2.0 models, constraints, indexes, safe `init_db` & `--seed-demo`, unit tests |
| Brand, competitor & audit CRUD (`T05`) | Complete | Pydantic v2 validation, URL/alias normalization, 2–5 competitor rules, safe archive |
| Search query intelligence (`T06`) | Complete | 6 intent categories, search/filter, CSV import/export with row errors, 36 labelled demo queries |
| Response collection & CSV import (`T07`) | Complete | Manual entry, CSV template & import summary, dedup policy, disabled API adapter interface |
| Brand detection & classification (`T08`) | Complete | Alias word-boundary detection, 4 mention classes, ambiguity & human-review workflow |
| Visibility metrics engine (`T09`) | Complete | All 6 metrics, filters, zero-denom handling, DB snapshots, hand-calculated tests |
| Competitor intelligence (`T10`) | Complete | Presence matrix, benchmarks, platform/intent slices, visibility gaps, comparability warnings |
| Citation intelligence (`T11`) | Complete | Strict URL extraction, offline domain normalization, dedup, inferred source types |
| GEO/AEO recommendation engine (`T12`) | Complete | Evidence-linked generation, reference validation, review/edit/dismiss/CSV export |
| FastAPI backend (`T13`) | Complete | Validated REST API, pagination, structured errors, OpenAPI docs (`docs/API_GUIDE.md`) |
| Streamlit dashboard (`T14`) | Complete | 8-page Plotly dashboard (`streamlit run dashboard/app.py`) backed by service layer |
| CSV/PDF reporting (`T15`) | Complete | 6 CSV exports + 4-page executive PDF audit report with synthetic-demo disclaimers |
| Full QA & accuracy audit (`T16`–`T17`) | Complete | 39 automated unit/API/AppTest/integration tests passing; entity-scoped classification & filter audits verified |
| GitHub release (`T18`) | Complete | Pushed verified MVP release to `main` (see `SO_FAR.md` for latest SHA) |

---

## End-to-End Demo Walkthrough

1. Initialize the SQLite database and optional labelled demo dataset:
   ```powershell
   python -m app.db.init_db --seed-demo
   ```
2. Launch the dashboard (`streamlit run dashboard/app.py`) or API (`uvicorn app.main:app --reload`).
3. In **8. Audit History and Data Quality**, create a new audit, add a target brand (with canonical URL and aliases) and 2–5 competitors, and enter or CSV-import collected AI responses.
4. In **5. Search Query Analysis**, add custom queries across the 6 intent categories, import via CSV, or load the 36 labelled `[DEMO]` queries.
5. Click **Run Analysis Pipeline** in the sidebar (or `POST /api/v1/audits/{id}/analyze`) to run brand detection, citation extraction, metric snapshots, and recommendation generation.
6. Inspect KPIs, competitor gaps, and cited domains across Pages 1–6; review/edit/dismiss recommendations in Page 7; and download the 4-page PDF audit report or CSV tables from Page 1 (or `/api/v1/audits/{id}/reports/pdf`).

---

## Limitations & Data Provenance

- **Observed sample only:** Metrics describe the collected sample (`n` responses) and do not represent universal AI platform behavior.
- **Explicit provenance:** Every response is tagged `manual`, `api`, or `synthetic_demo`. Synthetic demo audits and responses display visible banners in the UI and exported PDF reports.
- **No ranking guarantees:** GEO/AEO recommendations are evidence-linked hypotheses, never guarantees of future AI mentions, recommendations, or citations.
- **No unauthorized scraping:** Manual entry and CSV import work with zero paid API keys. The optional provider adapter interface (`app/services/provider_adapter.py`) is disabled by default.
- **Not production-deployed:** This release is a verified local/portfolio MVP using SQLite. Cloud deployment, authentication/RBAC, and live Chrome visual capture have not been performed.

---

## Troubleshooting

- **`ModuleNotFoundError: No module named 'app'` when running Streamlit:** Run from the project root (`streamlit run dashboard/app.py`); `dashboard/app.py` also adds the repository root to `sys.path`.
- **SQLite database file not found:** Run `python -m app.db.init_db` to create `data/brandsight.db` and baseline AI platforms.
- **CSV import rejects rows:** Check the row-level `errors` summary returned by the API or dashboard table. Ensure `intent_category` uses one of the 6 exact values and `provenance` is `manual`, `api`, or `synthetic_demo`.
- **Port already in use:** Override `API_PORT` / `STREAMLIT_SERVER_PORT` in `.env` or pass `--port` / `--server.port` on the CLI.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md), [docs/METRICS_METHODOLOGY.md](docs/METRICS_METHODOLOGY.md), [docs/API_GUIDE.md](docs/API_GUIDE.md), and [docs/PROJECT_TRACKER.md](docs/PROJECT_TRACKER.md) for full technical documentation.
