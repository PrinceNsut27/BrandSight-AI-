# BrandSight AI — Metrics Methodology

**Status:** Implemented and verified via hand-calculated unit tests (`tests/unit/test_metrics_engine.py`, `tests/unit/test_competitor_and_citations.py`).  
**Implementation:** `app/services/metrics_service.py`, `app/services/competitor_service.py`, `app/services/citation_service.py`, `app/services/analytics_helpers.py`.

---

## 1. Shared Counting, Filtering & Integrity Rules

1. **Supported Filters (`AnalyticsFilter`):**
   - `audit_id` (required)
   - `platform_id` (optional)
   - `intent_category` (optional; one of the 6 exact customer-intent categories)
   - `date_from` / `date_to` (optional UTC `collected_at` bounds)
   - `provenance` (optional; `manual`, `api`, or `synthetic_demo`)
2. **Treatment of Missing / Invalid Responses:**
   - Blank or whitespace-only `response_text` is rejected at ingestion and defensively excluded by `load_filtered_responses()`.
   - Malformed citation URLs are ignored during extraction and counted in `malformed_urls_ignored` (never fabricated).
3. **Zero-Denominator Behavior:**
   - Whenever `denominator == 0`, the metric returns `value = 0.0` with `is_defined = False` (no `ZeroDivisionError`) and attaches an explicit caveat (`"No collected responses match the current filters (denominator = 0)."`).
4. **Counting Unit Consistency:**
   - Every metric explicitly declares its `counting_unit` (`responses`, `entity_response_appearances`, `queries`, or `unique_response_citations`), `numerator`, `denominator`, `unit`, `sample_size`, and `provenance_scope`. Incompatible counting units are never silently mixed.
5. **Sample Size & Comparability Caveats:**
   - Slices with `sample_size < 10` automatically emit a small-sample directional caveat.
   - Mixed provenance (`manual` + `synthetic_demo`), mixed collection methods, uneven platform sample sizes, and non-overlapping platform query sets emit explicit comparability warnings.

---

## 2. Implemented Metric Formulas

| Metric (`metric_name`) | Formula | Numerator | Denominator | Unit | Counting Unit | Duplicate Handling |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `brand_mention_rate` | `(N_brand_resp / N_resp) * 100` | Distinct filtered responses with >= 1 `BrandMention` for target brand (includes all 4 classes: `mention`, `explicit_recommendation`, `comparison`, `negative_or_cautionary`) | Total valid filtered responses (`N_resp`) | `percentage` | `responses` | Max 1 per `(response_id, brand_id)` |
| `brand_recommendation_rate` | `(N_brand_rec_resp / N_resp) * 100` | Distinct filtered responses with >= 1 `BrandMention` where `mention_type = 'explicit_recommendation'` for target brand | Total valid filtered responses (`N_resp`) | `percentage` | `responses` | Max 1 per `(response_id, brand_id)` |
| `competitor_mention_rate` | `(N_comp_resp / N_resp) * 100` | Distinct filtered responses with >= 1 `BrandMention` for competitor `C` | Total valid filtered responses (`N_resp`) | `percentage` | `responses` | Max 1 per `(response_id, competitor_id)` |
| `share_of_ai_voice` | `(N_entity_resp / Sum_all_entities) * 100` | Distinct filtered responses where entity `E` appears | Sum of distinct response-level appearances across target brand + all active competitors in scope | `percentage` | `entity_response_appearances` | Max 1 per `(response_id, entity)` |
| `query_coverage` | `(Q_brand / Q_total) * 100` | Distinct `query_id` in scope where target brand appears in >= 1 filtered response | Distinct `query_id` with >= 1 filtered response (`Q_total`) | `percentage` | `queries` | Distinct `query_id` |
| `citation_frequency` | `C_unique / N_resp` | Total valid, deduplicated `(response_id, normalized_url)` citations across filtered responses | Total valid filtered responses (`N_resp`) | `citations_per_response` | `unique_response_citations` | Max 1 per `(response_id, normalized_url)` |

---

## 3. Citation & Source-Type Rules

- Only `http://` / `https://` URLs actually present in `AIResponse.response_text` are extracted; fragments and trailing punctuation are stripped, original `raw_url` is preserved, and `domain` is normalized via offline `tldextract`.
- Within a single response, duplicate `normalized_url` occurrences count once; multiple distinct URLs on the same domain are stored separately and reflected in both `total_citations` and `distinct_responses`.
- Inferred source types are explicitly prefixed (`inferred:brand_owned`, `inferred:competitor_owned`, `inferred:review_or_directory`, `inferred:community_or_ugc`, `inferred:reference_or_institutional`, `inferred:unclassified_third_party`) and never imply that a citation caused an AI recommendation.
