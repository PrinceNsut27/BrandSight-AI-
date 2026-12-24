# BrandSight AI — Data Dictionary

**Database Engine (MVP):** SQLite 3 via SQLAlchemy 2.0 (`PRAGMA foreign_keys=ON` enforced on every connection).  
**Timestamps:** All tables include UTC `created_at` and `updated_at` timestamps.

---

## Entity-Relationship Summary

- `audits` (1) → (N) `brands`, `competitors`, `search_queries`, `ai_responses`, `visibility_metrics`, `recommendations`
- `search_queries` (1) → (N) `ai_responses`
- `ai_platforms` (1) → (N) `ai_responses`, `visibility_metrics`
- `ai_responses` (1) → (N) `brand_mentions`, `citations`
- `brands` (1) → (N) `brand_mentions`, `visibility_metrics`, `recommendations`
- `competitors` (1) → (N) `brand_mentions`, `visibility_metrics`

---

## Table Definitions

### 1. `audits`
Top-level container for a brand visibility audit project.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `name` | VARCHAR(200) | NOT NULL, indexed |
| `description` | TEXT | Nullable |
| `status` | VARCHAR(32) | NOT NULL, default `'active'`; CHECK IN (`draft`, `active`, `completed`, `archived`) |
| `audit_period` | VARCHAR(80) | Nullable (e.g. `2026-Q1`) |
| `is_demo` | BOOLEAN | NOT NULL, default `False`, indexed (explicitly marks synthetic demo audits) |
| `notes` | TEXT | Nullable |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

### 2. `brands`
Target brand(s) evaluated within an audit.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `audit_id` | INTEGER | FK → `audits.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `name` | VARCHAR(200) | NOT NULL |
| `canonical_name` | VARCHAR(200) | NOT NULL; UNIQUE with `audit_id` (`uq_brands_audit_canonical`) |
| `aliases_json` | JSON | NOT NULL, default `[]` (list of brand alias strings) |
| `website_url` | VARCHAR(500) | Nullable |
| `domain` | VARCHAR(255) | Nullable, indexed |
| `industry` | VARCHAR(120) | Nullable |
| `category` | VARCHAR(120) | Nullable |
| `geography` | VARCHAR(120) | Nullable |
| `target_audience` | VARCHAR(255) | Nullable |
| `description` | TEXT | Nullable |
| `is_target` | BOOLEAN | NOT NULL, default `True` |
| `is_archived` | BOOLEAN | NOT NULL, default `False`, indexed |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

### 3. `competitors`
Competitor brands benchmarked within an audit (MVP target: 2–5 per audit).

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `audit_id` | INTEGER | FK → `audits.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `name` | VARCHAR(200) | NOT NULL |
| `canonical_name` | VARCHAR(200) | NOT NULL; UNIQUE with `audit_id` (`uq_competitors_audit_canonical`) |
| `aliases_json` | JSON | NOT NULL, default `[]` |
| `website_url` | VARCHAR(500) | Nullable |
| `domain` | VARCHAR(255) | Nullable, indexed |
| `category` | VARCHAR(120) | Nullable |
| `description` | TEXT | Nullable |
| `notes` | TEXT | Nullable |
| `is_archived` | BOOLEAN | NOT NULL, default `False`, indexed |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

### 4. `search_queries`
Customer-intent queries evaluated across AI platforms in an audit.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `audit_id` | INTEGER | FK → `audits.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `brand_id` | INTEGER | FK → `brands.id` (`ON DELETE SET NULL`), nullable, indexed |
| `query_text` | TEXT | NOT NULL |
| `normalized_query` | VARCHAR(500) | NOT NULL; UNIQUE with `audit_id` (`uq_queries_audit_normalized`) |
| `intent_category` | VARCHAR(40) | NOT NULL; CHECK IN (`informational`, `commercial_investigation`, `transactional`, `comparison`, `recommendation`, `local_discovery`) |
| `category` | VARCHAR(120) | Nullable, indexed |
| `persona` | VARCHAR(120) | Nullable |
| `region` | VARCHAR(120) | Nullable |
| `priority` | INTEGER | NOT NULL, default `1`; CHECK `priority BETWEEN 1 AND 5` |
| `is_demo` | BOOLEAN | NOT NULL, default `False`, indexed |
| `is_archived` | BOOLEAN | NOT NULL, default `False`, indexed |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

Indexes: `ix_search_queries_audit_intent (audit_id, intent_category)`.

### 5. `ai_platforms`
Reference registry of AI answer platforms/providers.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `name` | VARCHAR(120) | NOT NULL, UNIQUE |
| `slug` | VARCHAR(80) | NOT NULL, UNIQUE, indexed |
| `provider` | VARCHAR(120) | NOT NULL |
| `default_model` | VARCHAR(120) | Nullable |
| `website_url` | VARCHAR(500) | Nullable |
| `is_active` | BOOLEAN | NOT NULL, default `True` |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

### 6. `ai_responses`
Collected AI-generated responses linked to an audit, query, and platform.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `audit_id` | INTEGER | FK → `audits.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `query_id` | INTEGER | FK → `search_queries.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `platform_id` | INTEGER | FK → `ai_platforms.id` (`ON DELETE RESTRICT`), NOT NULL, indexed |
| `model_name` | VARCHAR(120) | Nullable |
| `response_text` | TEXT | NOT NULL |
| `response_hash` | VARCHAR(64) | NOT NULL, indexed (SHA-256 of normalized response text) |
| `provenance` | VARCHAR(32) | NOT NULL, indexed; CHECK IN (`manual`, `api`, `synthetic_demo`) |
| `collection_method` | VARCHAR(40) | NOT NULL, default `'manual_entry'` |
| `collected_at` | DATETIME (UTC) | NOT NULL |
| `geography` | VARCHAR(120) | Nullable |
| `source_file` | VARCHAR(255) | Nullable |
| `source_metadata_json` | JSON | NOT NULL, default `{}` |
| `notes` | TEXT | Nullable |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

Constraints & Indexes:
- `uq_ai_responses_dedup (audit_id, query_id, platform_id, response_hash)`
- `ix_ai_responses_audit_provenance (audit_id, provenance)`
- `ix_ai_responses_audit_platform (audit_id, platform_id)`

### 7. `brand_mentions`
Detected target-brand or competitor mentions and classifications inside an `ai_response`.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `response_id` | INTEGER | FK → `ai_responses.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `brand_id` | INTEGER | FK → `brands.id` (`ON DELETE CASCADE`), nullable, indexed |
| `competitor_id` | INTEGER | FK → `competitors.id` (`ON DELETE CASCADE`), nullable, indexed |
| `entity_type` | VARCHAR(20) | NOT NULL; CHECK IN (`brand`, `competitor`) |
| `matched_text` | VARCHAR(255) | NOT NULL |
| `matched_alias` | VARCHAR(255) | Nullable (configured brand/competitor name or alias matched) |
| `mention_type` | VARCHAR(32) | NOT NULL; CHECK IN (`mention`, `explicit_recommendation`, `comparison`, `negative_or_cautionary`) |
| `detection_method` | VARCHAR(40) | NOT NULL, default `'rule_based'`; CHECK IN (`rule_based`, `human_reviewed`, `model_assisted`) |
| `sentiment` | VARCHAR(20) | Nullable; CHECK IN (`positive`, `neutral`, `negative`, `mixed`) |
| `position_index` | INTEGER | Nullable; CHECK `position_index >= 0` |
| `snippet` | TEXT | Nullable |
| `confidence` | FLOAT | NOT NULL, default `1.0`; CHECK `confidence >= 0.0 AND confidence <= 1.0` |
| `needs_review` | BOOLEAN | NOT NULL, default `False`, indexed |
| `reviewed_by_human` | BOOLEAN | NOT NULL, default `False` |
| `review_notes` | TEXT | Nullable |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

Constraints & Indexes:
- `ck_brand_mentions_entity_xor`: enforces that `entity_type='brand'` requires `brand_id IS NOT NULL AND competitor_id IS NULL`, and `entity_type='competitor'` requires `competitor_id IS NOT NULL AND brand_id IS NULL`.
- `ix_brand_mentions_response_entity_type (response_id, entity_type, mention_type)`

### 8. `citations`
URLs and normalized domains extracted strictly from collected `ai_responses`.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `response_id` | INTEGER | FK → `ai_responses.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `raw_url` | TEXT | NOT NULL |
| `normalized_url` | TEXT | NOT NULL |
| `domain` | VARCHAR(255) | NOT NULL, indexed |
| `source_title` | VARCHAR(300) | Nullable |
| `position_index` | INTEGER | Nullable; CHECK `position_index >= 0` |
| `is_valid_url` | BOOLEAN | NOT NULL, default `True` |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

Constraints:
- `uq_citations_response_url (response_id, normalized_url)`

### 9. `visibility_metrics`
Persisted audit metric snapshots with explicit numerator, denominator, sample size, and provenance scope.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `audit_id` | INTEGER | FK → `audits.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `brand_id` | INTEGER | FK → `brands.id` (`ON DELETE CASCADE`), nullable, indexed |
| `competitor_id` | INTEGER | FK → `competitors.id` (`ON DELETE CASCADE`), nullable, indexed |
| `platform_id` | INTEGER | FK → `ai_platforms.id` (`ON DELETE SET NULL`), nullable, indexed |
| `intent_category` | VARCHAR(40) | Nullable; CHECK IN 6 intent categories when non-null |
| `metric_name` | VARCHAR(64) | NOT NULL, indexed; CHECK IN (`brand_mention_rate`, `brand_recommendation_rate`, `competitor_mention_rate`, `share_of_ai_voice`, `query_coverage`, `citation_frequency`) |
| `metric_value` | FLOAT | NOT NULL |
| `numerator` | FLOAT | NOT NULL |
| `denominator` | FLOAT | NOT NULL; CHECK `denominator >= 0` |
| `unit` | VARCHAR(32) | NOT NULL, default `'percentage'` |
| `sample_size` | INTEGER | NOT NULL; CHECK `sample_size >= 0` |
| `provenance_scope` | VARCHAR(32) | NOT NULL, default `'all'`; CHECK IN (`manual`, `api`, `synthetic_demo`, `mixed`, `all`) |
| `computed_at` | DATETIME (UTC) | NOT NULL |
| `notes` | TEXT | Nullable |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |

Constraints & Indexes:
- `ck_visibility_metrics_single_entity`: `NOT (brand_id IS NOT NULL AND competitor_id IS NOT NULL)`
- `ix_visibility_metrics_audit_metric_platform (audit_id, metric_name, platform_id)`

### 10. `recommendations`
Evidence-linked, reviewable GEO/AEO recommendations generated for an audit.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | INTEGER | Primary Key |
| `audit_id` | INTEGER | FK → `audits.id` (`ON DELETE CASCADE`), NOT NULL, indexed |
| `brand_id` | INTEGER | FK → `brands.id` (`ON DELETE CASCADE`), nullable, indexed |
| `title` | VARCHAR(255) | NOT NULL |
| `issue_summary` | TEXT | NOT NULL |
| `recommended_action` | TEXT | NOT NULL |
| `business_relevance` | TEXT | NOT NULL |
| `target_metric` | VARCHAR(64) | NOT NULL |
| `priority` | VARCHAR(16) | NOT NULL, indexed; CHECK IN (`high`, `medium`, `low`) |
| `evidence_strength` | VARCHAR(20) | NOT NULL; CHECK IN (`strong`, `moderate`, `limited`, `preliminary`) |
| `evidence_json` | JSON | NOT NULL, default `{}` |
| `status` | VARCHAR(24) | NOT NULL, default `'open'`, indexed; CHECK IN (`open`, `accepted`, `in_progress`, `completed`, `dismissed`) |
| `review_notes` | TEXT | Nullable |
| `created_at` / `updated_at` | DATETIME (UTC) | NOT NULL |
