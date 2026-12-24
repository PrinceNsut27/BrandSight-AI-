# BrandSight AI — Architecture

## 1. System Overview

BrandSight AI is a layered Python analytics platform built around an auditable SQLite data store, a modular domain/analytics service layer, a FastAPI REST backend, and a Streamlit dashboard.

```text
+---------------------------------------------------------------+
|  Presentation Layer                                           |
|  - Streamlit Multi-Page Dashboard (dashboard/)                |
|  - CSV / PDF Audit Report Exporter (app/services/)            |
+------------------------------+--------------------------------+
                               |
                               v
+---------------------------------------------------------------+
|  API Layer (Upcoming: Phase 12)                               |
|  - FastAPI REST Endpoints (app/api/routes/)                   |
|  - Pydantic v2 Validation Schemas (app/schemas/)              |
+------------------------------+--------------------------------+
                               |
                               v
+---------------------------------------------------------------+
|  Domain & Analytics Services (Upcoming: Phases 4–11, 14)      |
|  - Audit / Brand / Competitor Management                      |
|  - Search Query Intelligence (6 intent categories)            |
|  - Response Ingestion & CSV Validation                        |
|  - Brand Detection & Mention Classification                   |
|  - Visibility Metrics, Competitor & Citation Engines          |
|  - Evidence-Linked GEO/AEO Recommendation Engine              |
+------------------------------+--------------------------------+
                               |
                               v
+---------------------------------------------------------------+
|  Data Layer (Implemented: Phase 3)                            |
|  - SQLAlchemy 2.0 ORM Models (app/models/) — 10 core tables   |
|  - Session / Engine / PRAGMA foreign_keys=ON (app/db/)        |
|  - Idempotent DB Init & Explicit Demo Seeder (app/db/init_db) |
|  - SQLite Database (data/brandsight.db, gitignored)           |
+---------------------------------------------------------------+
```

## 2. Architectural Principles

1. **Strict Provenance Tracking:** Every record in `ai_responses` must specify `provenance` as exactly one of `manual`, `api`, or `synthetic_demo`. Demo audits and demo queries are explicitly flagged (`is_demo = True`) so synthetic data can never be mistaken for live observations.
2. **Zero Paid-API Requirement:** Manual response entry and CSV import/export are first-class ingestion workflows.
3. **Single Source of Truth:** FastAPI endpoints, the Streamlit dashboard, and report generators consume the same persisted SQLite database and service layer—never hardcoded or fabricated metrics.
4. **Relational Integrity on SQLite:** Foreign-key enforcement (`PRAGMA foreign_keys=ON`) is enabled on every SQLite connection via a SQLAlchemy `connect` event listener, combined with database-level `CHECK` and `UNIQUE` constraints.
5. **Environment-Driven Configuration:** `app/config.py` uses `pydantic-settings` to load `DATABASE_URL` and runtime settings from environment variables or `.env`, with safe local defaults.

## 3. Database Initialization & Migration Strategy

- **MVP Initialization:** `app/db/init_db.py` creates parent directories for file-backed SQLite URLs, runs `Base.metadata.create_all(bind=engine)` idempotently, and seeds baseline `ai_platforms` records without overwriting existing rows.
- **Explicit Demo Seeding:** `python -m app.db.init_db --seed-demo` runs `seed_demo_data()`, which creates a clearly labelled `synthetic_demo` audit only if it does not already exist (and never modifies or deletes non-demo user audits).
- **Schema Evolution Path:** `alembic` is included in `requirements.txt` and all SQLAlchemy models use explicit naming conventions and declarative metadata (`app/db/base.py`), enabling seamless Alembic migrations when schema changes occur after MVP freeze.

## 4. Scope & Limitations

- BrandSight AI analyzes *collected* AI responses only; it does not scrape AI platforms or reverse-engineer proprietary ranking models.
- Small response samples are explicitly surfaced with `sample_size` and comparability warnings; metrics are scoped to the audited sample rather than universal platform behavior.
- Recommendations are evidence-linked hypotheses for GEO/AEO improvements, never guarantees of future AI mentions or citations.
