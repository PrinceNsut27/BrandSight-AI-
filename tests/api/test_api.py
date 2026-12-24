"""End-to-end and edge-case tests for the BrandSight AI FastAPI backend."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.init_db import seed_default_platforms
from app.db.session import create_session_factory, get_db
from app.main import create_app


@pytest.fixture()
def api_client(db_engine) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated per-test SQLite engine."""
    factory = create_session_factory(db_engine)
    with factory() as seed_session:
        seed_default_platforms(seed_session)
        seed_session.commit()

    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_health_and_openapi_docs(api_client: TestClient) -> None:
    resp = api_client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    openapi = api_client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/api/v1/audits" in openapi.json()["paths"]


def test_full_end_to_end_api_workflow(api_client: TestClient) -> None:
    # 1. Create audit
    r_audit = api_client.post(
        "/api/v1/audits",
        json={"name": "API E2E Audit", "audit_period": "2026-Q1"},
    )
    assert r_audit.status_code == 201
    audit_id = r_audit.json()["id"]

    # 2. Create target brand + 2 competitors
    r_brand = api_client.post(
        f"/api/v1/audits/{audit_id}/brands",
        json={
            "name": "Acme Analytics",
            "website_url": "https://acmeanalytics.com",
            "aliases": ["Acme", "Acme BI"],
            "industry": "B2B SaaS",
            "category": "Analytics",
            "description": "Short.",
        },
    )
    assert r_brand.status_code == 201
    brand_id = r_brand.json()["id"]

    for cname, curl in [
        ("MetricPulse", "https://metricpulse.com"),
        ("InsightGrid", "https://insightgrid.com"),
    ]:
        r_comp = api_client.post(
            f"/api/v1/audits/{audit_id}/competitors",
            json={"name": cname, "website_url": curl, "category": "Analytics"},
        )
        assert r_comp.status_code == 201

    r_ready = api_client.get(f"/api/v1/audits/{audit_id}/competitors/readiness")
    assert r_ready.status_code == 200
    assert r_ready.json()["is_ready"] is True

    # 3. Create queries (manual + CSV import)
    r_q1 = api_client.post(
        f"/api/v1/audits/{audit_id}/queries",
        json={
            "query_text": "Best B2B analytics platform for SaaS",
            "intent_category": "recommendation",
            "brand_id": brand_id,
        },
    )
    assert r_q1.status_code == 201
    q1_id = r_q1.json()["id"]

    r_qcsv = api_client.post(
        f"/api/v1/audits/{audit_id}/queries/import-csv",
        json={
            "csv_content": (
                "query_text,intent_category,priority\n"
                "Compare Acme Analytics vs MetricPulse,comparison,1\n"
            ),
            "brand_id": brand_id,
        },
    )
    assert r_qcsv.status_code == 200
    assert r_qcsv.json()["imported_count"] == 1

    # 4. Fetch platforms & submit manual + CSV responses
    platforms = api_client.get("/api/v1/platforms").json()
    chatgpt_id = next(p["id"] for p in platforms if p["slug"] == "chatgpt")

    r_resp1 = api_client.post(
        f"/api/v1/audits/{audit_id}/responses",
        json={
            "query_id": q1_id,
            "platform_id": chatgpt_id,
            "model_name": "gpt-4o",
            "response_text": "We recommend Acme Analytics as the top choice. See https://acmeanalytics.com/docs.",
            "provenance": "manual",
        },
    )
    assert r_resp1.status_code == 201

    r_rcsv = api_client.post(
        f"/api/v1/audits/{audit_id}/responses/import-csv",
        json={
            "csv_content": (
                "query_text,platform,model_name,response_text,provenance\n"
                '"Compare Acme Analytics vs MetricPulse",Perplexity,sonar,'
                '"MetricPulse and InsightGrid are often chosen for agency reporting. https://metricpulse.com/guide",manual\n'
            ),
            "source_file": "api_batch.csv",
        },
    )
    assert r_rcsv.status_code == 200
    assert r_rcsv.json()["accepted_rows"] == 1

    # 5. Run full analysis (detection + citations + metrics snapshot + recommendations)
    r_analyze = api_client.post(f"/api/v1/audits/{audit_id}/analyze", json={})
    assert r_analyze.status_code == 200
    analyze_data = r_analyze.json()
    assert analyze_data["detection"]["responses_processed"] == 2
    assert analyze_data["citations"]["citations_extracted"] == 2
    assert analyze_data["metrics_persisted"] >= 6
    assert analyze_data["recommendations_generated"] >= 2

    # 6. Retrieve metrics, competitor intelligence, and citations
    r_metrics = api_client.get(f"/api/v1/audits/{audit_id}/metrics")
    assert r_metrics.status_code == 200
    assert r_metrics.json()["brand_mention_rate"]["value"] == 50.0
    assert r_metrics.json()["brand_recommendation_rate"]["value"] == 50.0

    r_comp_intel = api_client.get(f"/api/v1/audits/{audit_id}/competitors/intelligence")
    assert r_comp_intel.status_code == 200
    assert len(r_comp_intel.json()["visibility_gaps"]) == 1

    r_cit = api_client.get(f"/api/v1/audits/{audit_id}/citations")
    assert r_cit.status_code == 200
    assert r_cit.json()["total_citations"] == 2

    # 7. Retrieve, edit, dismiss, and export recommendations
    r_recs = api_client.get(f"/api/v1/audits/{audit_id}/recommendations?limit=10&offset=0")
    assert r_recs.status_code == 200
    rec_items = r_recs.json()["items"]
    assert len(rec_items) >= 2

    rec_id = rec_items[0]["id"]
    r_patch = api_client.patch(
        f"/api/v1/recommendations/{rec_id}",
        json={"status": "accepted", "review_notes": "Approved via API"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["status"] == "accepted"

    r_dismiss = api_client.post(
        f"/api/v1/recommendations/{rec_items[1]['id']}/dismiss",
        json={"review_notes": "Not needed this quarter"},
    )
    assert r_dismiss.status_code == 200
    assert r_dismiss.json()["status"] == "dismissed"

    r_export = api_client.get(f"/api/v1/audits/{audit_id}/recommendations/export-csv")
    assert r_export.status_code == 200
    assert "text/csv" in r_export.headers["content-type"]


def test_api_error_handling_duplicates_filters_pagination_and_empty_dataset(
    api_client: TestClient,
) -> None:
    # 404 Not Found
    r_404 = api_client.get("/api/v1/audits/999999")
    assert r_404.status_code == 404
    assert r_404.json()["error"]["code"] == "not_found"

    # 422 Request Validation Error
    r_422 = api_client.post("/api/v1/audits", json={"name": "   "})
    assert r_422.status_code == 422
    assert r_422.json()["error"]["code"] == "request_validation_error"

    # Create 3 audits to test pagination
    audit_ids = []
    for i in range(3):
        res = api_client.post("/api/v1/audits", json={"name": f"Paginated Audit {i}"})
        assert res.status_code == 201
        audit_ids.append(res.json()["id"])

    page1 = api_client.get("/api/v1/audits?limit=2&offset=0").json()
    assert page1["total"] == 3
    assert len(page1["items"]) == 2
    assert page1["has_more"] is True

    page2 = api_client.get("/api/v1/audits?limit=2&offset=2").json()
    assert len(page2["items"]) == 1
    assert page2["has_more"] is False

    aid = audit_ids[0]

    # Empty dataset metrics returns 200 with sample_size=0 and is_defined=False
    empty_metrics = api_client.get(f"/api/v1/audits/{aid}/metrics")
    assert empty_metrics.status_code == 200
    assert empty_metrics.json()["sample_size"] == 0
    assert empty_metrics.json()["citation_frequency"]["is_defined"] is False

    # Invalid filter returns 422
    bad_filter = api_client.get(f"/api/v1/audits/{aid}/metrics?intent_category=invalid")
    assert bad_filter.status_code == 422
    assert bad_filter.json()["error"]["code"] == "validation_error"

    # Duplicate brand returns 409 Conflict
    brand_payload = {
        "name": "DupBrand",
        "website_url": "https://dupbrand.com",
        "industry": "SaaS",
        "category": "Analytics",
    }
    assert api_client.post(f"/api/v1/audits/{aid}/brands", json=brand_payload).status_code == 201
    dup_resp = api_client.post(f"/api/v1/audits/{aid}/brands", json=brand_payload)
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "duplicate_resource"

    # Invalid evidence reference in recommendation returns 422
    bad_rec = api_client.post(
        f"/api/v1/audits/{aid}/recommendations",
        json={
            "title": "Invalid evidence test",
            "issue_summary": "Points to nonexistent query",
            "recommended_action": "Fix documentation",
            "business_relevance": "Improves visibility",
            "target_metric": "query_coverage",
            "evidence_json": {"query_ids": [987654]},
        },
    )
    assert bad_rec.status_code == 422
    assert bad_rec.json()["error"]["code"] == "validation_error"
