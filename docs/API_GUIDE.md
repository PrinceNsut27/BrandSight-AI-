# BrandSight AI — FastAPI Backend Guide

## 1. Starting the API Server

```powershell
# Initialize the SQLite database (optional; lifespan also initializes on startup)
python -m app.db.init_db

# Start FastAPI with Uvicorn
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI documentation is available at:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

---

## 2. Error Response Format

All domain and validation errors return a consistent JSON structure:

```json
{
  "error": {
    "code": "not_found",
    "message": "Audit with id=999 not found.",
    "details": []
  }
}
```

| HTTP Status | Error Code | Meaning |
| :--- | :--- | :--- |
| `400` | `business_rule_violation` | Domain rule violated (e.g., > 5 active competitors) |
| `404` | `not_found` | Requested resource does not exist |
| `409` | `duplicate_resource` | Duplicate brand, competitor, query, or response |
| `422` | `validation_error` / `request_validation_error` | Invalid payload, filter, URL, or evidence reference |

---

## 3. Representative Workflow Examples

### Create an Audit
```http
POST /api/v1/audits
Content-Type: application/json

{
  "name": "Q1 2026 Visibility Audit",
  "audit_period": "2026-Q1"
}
```

### Add Target Brand
```http
POST /api/v1/audits/1/brands
Content-Type: application/json

{
  "name": "Acme Analytics",
  "website_url": "https://acmeanalytics.com",
  "aliases": ["Acme", "Acme BI"],
  "industry": "B2B SaaS",
  "category": "Marketing Analytics"
}
```

### Run Full Audit Analysis (Detection + Citations + Metrics + Recommendations)
```http
POST /api/v1/audits/1/analyze
Content-Type: application/json

{
  "preserve_human_reviewed": true,
  "generate_recommendations": true
}
```

### Retrieve Filtered Visibility Metrics
```http
GET /api/v1/audits/1/metrics?provenance=manual&intent_category=recommendation
```

### Retrieve Paginated Recommendations & Export CSV
```http
GET /api/v1/audits/1/recommendations?priority=high&limit=20&offset=0
GET /api/v1/audits/1/recommendations/export-csv
```
