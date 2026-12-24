"""Clean-setup end-to-end integration test covering all 11 release workflow steps."""

from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.init_db import init_db, seed_demo_data
from app.db.session import create_db_engine, create_session_factory, get_db
from app.main import create_app


def test_clean_setup_full_user_journey(tmp_path: Path) -> None:
    """Verify the entire 11-step clean-environment user journey end-to-end."""
    # 1-2. Configure environment-driven SQLite path
    db_file = tmp_path / "clean_setup_brandsight.db"
    settings = Settings(database_url=f"sqlite:///{db_file.as_posix()}", app_env="testing")
    engine = create_db_engine(settings.database_url)

    try:
        # 3. Initialize database + baseline platforms
        init_db(engine=engine, seed_platforms=True)
        assert db_file.exists()

        factory = create_session_factory(engine)

        # 4. Load clearly labelled synthetic_demo data
        with factory() as s:
            demo_res = seed_demo_data(s, reset_demo=False)
            s.commit()
            assert demo_res.created is True
            demo_audit_id = demo_res.audit_id

        app = create_app()

        def _override_get_db() -> Generator[Session, None, None]:
            session = factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = _override_get_db

        with TestClient(app) as client:
            # 5. Create a real user audit (separate from demo audit)
            r_audit = client.post(
                "/api/v1/audits",
                json={
                    "name": "Clean Setup Client Audit",
                    "audit_period": "2026-Q2",
                    "description": "End-to-end clean environment verification audit.",
                },
            )
            assert r_audit.status_code == 201
            audit_id = r_audit.json()["id"]
            assert audit_id != demo_audit_id
            assert r_audit.json()["is_demo"] is False

            # 6. Add target brand, 3 competitors, and queries (manual + CSV + demo)
            r_brand = client.post(
                f"/api/v1/audits/{audit_id}/brands",
                json={
                    "name": "NovaMetrics",
                    "website_url": "https://novametrics.example.com",
                    "aliases": ["Nova", "Nova BI"],
                    "industry": "B2B SaaS Analytics",
                    "category": "Marketing Analytics",
                    "geography": "North America",
                    "target_audience": "Growth Leaders",
                    "description": "Transparent B2B marketing attribution and analytics platform.",
                },
            )
            assert r_brand.status_code == 201
            brand_id = r_brand.json()["id"]

            for cname, curl in [
                ("MetricPulse", "https://metricpulse.example.com"),
                ("InsightGrid", "https://insightgrid.example.com"),
                ("DataBeacon", "https://databeacon.example.com"),
            ]:
                assert (
                    client.post(
                        f"/api/v1/audits/{audit_id}/competitors",
                        json={"name": cname, "website_url": curl, "category": "Marketing Analytics"},
                    ).status_code
                    == 201
                )

            assert (
                client.get(f"/api/v1/audits/{audit_id}/competitors/readiness").json()["is_ready"]
                is True
            )

            r_q1 = client.post(
                f"/api/v1/audits/{audit_id}/queries",
                json={
                    "query_text": "Best B2B marketing attribution platform for SaaS",
                    "intent_category": "recommendation",
                    "brand_id": brand_id,
                },
            )
            assert r_q1.status_code == 201
            q1_id = r_q1.json()["id"]

            r_q2 = client.post(
                f"/api/v1/audits/{audit_id}/queries",
                json={
                    "query_text": "Compare NovaMetrics vs MetricPulse",
                    "intent_category": "comparison",
                    "brand_id": brand_id,
                },
            )
            assert r_q2.status_code == 201

            # 7. Enter manual response + import CSV response
            platforms = client.get("/api/v1/platforms").json()
            chatgpt_id = next(p["id"] for p in platforms if p["slug"] == "chatgpt")

            assert (
                client.post(
                    f"/api/v1/audits/{audit_id}/responses",
                    json={
                        "query_id": q1_id,
                        "platform_id": chatgpt_id,
                        "model_name": "gpt-4o",
                        "response_text": (
                            "We recommend NovaMetrics as a top choice for SaaS attribution. "
                            "Docs: https://novametrics.example.com/docs"
                        ),
                        "geography": "US",
                        "provenance": "manual",
                    },
                ).status_code
                == 201
            )

            r_csv = client.post(
                f"/api/v1/audits/{audit_id}/responses/import-csv",
                json={
                    "csv_content": (
                        "query_text,platform,model_name,response_text,provenance\n"
                        '"Compare NovaMetrics vs MetricPulse",Perplexity,sonar,'
                        '"MetricPulse and InsightGrid are often cited in agency reviews at https://www.g2.com/compare/mp-ig.",manual\n'
                    ),
                    "source_file": "clean_setup.csv",
                },
            )
            assert r_csv.status_code == 200
            assert r_csv.json()["accepted_rows"] == 1

            # 8. Run detection, citation extraction, metrics persistence & recommendations
            r_analyze = client.post(f"/api/v1/audits/{audit_id}/analyze", json={})
            assert r_analyze.status_code == 200
            assert r_analyze.json()["detection"]["responses_processed"] == 2
            assert r_analyze.json()["citations"]["citations_extracted"] == 2

            # 9. Inspect metrics, competitor intelligence, and citations
            metrics_data = client.get(f"/api/v1/audits/{audit_id}/metrics").json()
            assert metrics_data["sample_size"] == 2
            assert metrics_data["provenance_scope"] == "manual"
            assert metrics_data["brand_mention_rate"]["value"] == 50.0
            assert metrics_data["brand_recommendation_rate"]["value"] == 50.0

            comp_data = client.get(f"/api/v1/audits/{audit_id}/competitors/intelligence").json()
            assert len(comp_data["visibility_gaps"]) == 1

            cit_data = client.get(f"/api/v1/audits/{audit_id}/citations").json()
            assert cit_data["total_citations"] == 2

            # 10. Review, edit, and dismiss recommendations
            recs = client.get(f"/api/v1/audits/{audit_id}/recommendations").json()["items"]
            assert len(recs) >= 1
            rec_id = recs[0]["id"]
            assert (
                client.patch(
                    f"/api/v1/recommendations/{rec_id}",
                    json={"status": "accepted", "review_notes": "Verified in clean setup QA"},
                ).status_code
                == 200
            )
            assert (
                client.post(
                    f"/api/v1/recommendations/{rec_id}/dismiss",
                    json={"review_notes": "Dismissed in QA check"},
                ).status_code
                == 200
            )

            # 11. Export CSV and PDF reports (for both user audit and demo audit)
            for rtype in ("metrics", "competitor_matrix", "visibility_gaps", "citations", "recommendations", "queries"):
                r_exp = client.get(f"/api/v1/audits/{audit_id}/reports/csv/{rtype}")
                assert r_exp.status_code == 200
                assert "text/csv" in r_exp.headers["content-type"]

            r_pdf = client.get(f"/api/v1/audits/{audit_id}/reports/pdf")
            assert r_pdf.status_code == 200
            assert r_pdf.content.startswith(b"%PDF-")

            # Demo audit remains intact and explicitly separated
            r_demo_pdf = client.get(f"/api/v1/audits/{demo_audit_id}/reports/pdf")
            assert r_demo_pdf.status_code == 200
            assert r_demo_pdf.content.startswith(b"%PDF-")

        app.dependency_overrides.clear()
    finally:
        engine.dispose()
