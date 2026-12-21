"""
Tests for two-step Publication Count Discovery & Full Year-Range Retrieval:
  - POST /api/research/discover-count announces counts across sources within year range
  - auto_research_topic_detailed(..., fetch_all=False) fetches > 8 (25 by default)
  - auto_research_topic_detailed(..., fetch_all=True) paginates until all matching papers in range are found
"""
import os
import sys
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app  # noqa: E402
from services import research_service  # noqa: E402


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _make_fake_papers(start_idx: int, count: int, year: int = 2024):
    return [
        {
            "title": f"Federated Learning Study #{i} in Telemedicine",
            "authors": [f"Author {i}"],
            "year": year,
            "journal": "Medical AI Journal",
            "abstract": "Federated learning evaluation for rural clinic diagnostics.",
            "doi": f"10.1000/fl.{i}",
            "url": f"https://doi.org/10.1000/fl.{i}",
            "citation_count": i,
            "source": "openalex",
        }
        for i in range(start_idx, start_idx + count)
    ]


def test_discover_count_endpoint_announces_range_counts(client):
    proj = client.post(
        "/api/projects/",
        json={"title": "Federated Learning for Rural Telemedicine"},
    ).json()
    project_id = proj["id"]

    try:
        mock_counts = {
            "search_query": "Federated Learning Rural Telemedicine",
            "year_from": 2022,
            "year_to": 2026,
            "has_year_range": True,
            "counts": {
                "openalex": 42,
                "semantic_scholar": 19,
                "arxiv": 6,
                "total_found": 67,
            },
        }
        with patch("services.research_service.discover_publication_counts", return_value=mock_counts):
            res = client.post(
                "/api/research/discover-count",
                json={
                    "project_id": project_id,
                    "year_from": 2022,
                    "year_to": 2026,
                },
            )

        assert res.status_code == 200
        data = res.json()
        assert data["counts"]["total_found"] == 67
        assert data["has_year_range"] is True
        assert "Found 67 publications" in data["announcement"]
        assert "2022–2026" in data["announcement"]
    finally:
        client.delete(f"/api/projects/{project_id}")


def test_search_fetches_more_than_8_and_fetch_all_exhausts_year_range():
    # Simulate 3 pages from OpenAlex: 100 + 100 + 35 = 235 papers in 2022-2026
    def fake_openalex(query, limit=25, page=1, year_from=None, year_to=None):
        if page == 1:
            return _make_fake_papers(1, min(limit, 100), year=2024)
        if page == 2:
            return _make_fake_papers(101, min(limit, 100), year=2025)
        if page == 3:
            return _make_fake_papers(201, min(limit, 35), year=2026)
        return []

    with (
        patch("services.research_service.search_openalex", side_effect=fake_openalex),
        patch("services.research_service.search_semantic_scholar", return_value=[]),
        patch("services.research_service.search_arxiv", return_value=[]),
    ):
        # 1. Default search (without fetch_all) retrieves 25 (> 8)
        default_res = research_service.auto_research_topic_detailed(
            title="Federated Learning for Rural Telemedicine",
            limit=25,
            fetch_all=False,
        )
        assert len(default_res["papers"]) == 25

        # 2. Year-range fetch_all retrieves ALL 235 papers across all 3 pages without stopping early
        all_res = research_service.auto_research_topic_detailed(
            title="Federated Learning for Rural Telemedicine",
            year_from=2022,
            year_to=2026,
            fetch_all=True,
        )
        assert len(all_res["papers"]) == 235
        assert all_res["sources_exhausted"] is True
        assert all_res["pages_scanned"] == 3
