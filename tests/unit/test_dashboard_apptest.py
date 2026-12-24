"""Automated Streamlit AppTest verification executing all 8 dashboard pages."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from app.config import get_settings
from app.db.init_db import init_db, seed_demo_data
from app.db.session import create_db_engine, session_scope
import app.db.session as db_session_module

ALL_PAGE_LABELS = [
    "1. Executive Overview",
    "2. Brand Visibility Analytics",
    "3. AI Platform Comparison",
    "4. Competitor Intelligence",
    "5. Search Query Analysis",
    "6. Citation Intelligence",
    "7. GEO/AEO Recommendations",
    "8. Audit History and Data Quality",
]


def test_streamlit_all_eight_pages_render_and_filter_empty_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Execute dashboard/app.py via Streamlit AppTest across all 8 pages and an empty filter."""
    db_file = tmp_path / "apptest_brandsight.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    # Seed isolated DB and point app config/session singleton to it
    engine = create_db_engine(db_url)
    init_db(engine=engine, seed_platforms=True)
    with session_scope(engine) as s:
        seed_demo_data(s, reset_demo=False)
    engine.dispose()

    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    db_session_module._default_engine = None
    db_session_module._default_session_factory = None

    try:
        at = AppTest.from_file("dashboard/app.py", default_timeout=20)
        at.run()
        assert not at.exception, f"Page 1 raised exception: {at.exception}"

        # Page 1: Executive Overview should show synthetic demo banner and 4 KPI metrics
        markdown_text = " ".join(m.value for m in at.markdown)
        assert "Synthetic / Demo Data Notice" in markdown_text
        assert len(at.metric) == 4

        # Navigate through all remaining 7 pages via sidebar radio
        for label in ALL_PAGE_LABELS[1:]:
            at.sidebar.radio(key="nav_page").set_value(label).run()
            assert not at.exception, f"Page '{label}' raised exception: {at.exception}"

        # Test empty-slice filter: filter Data Provenance to 'manual' on synthetic-only demo audit
        at.sidebar.radio(key="nav_page").set_value("1. Executive Overview")
        at.sidebar.selectbox(key="filter_provenance").set_value("manual").run()
        assert not at.exception, f"Empty-filter view raised exception: {at.exception}"
        info_text = " ".join(i.value for i in at.info)
        assert "No collected AI responses match the current filters" in info_text
    finally:
        if db_session_module._default_engine is not None:
            db_session_module._default_engine.dispose()
        db_session_module._default_engine = None
        db_session_module._default_session_factory = None
        get_settings.cache_clear()
