"""
Tests for Saved Topics CRUD (/api/topics) and Google Trends / LLM keyword endpoints (/api/research).
"""
import sys
import os
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app  # noqa: E402


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_saved_topics_crud(client):
    unique_title = "Federated Learning for Rural Telemedicine Diagnostics Test"

    # Create
    res = client.post(
        "/api/topics/",
        json={
            "title": unique_title,
            "keywords": "federated learning, telemedicine, rural health",
            "topic_type": "applied_solution",
            "target_focus": "rural clinics",
            "archetype": "Applied System Architecture",
            "benefit_summary": "Enables privacy-preserving diagnostics in low-bandwidth clinics.",
            "trend_source": "llm_keywords",
        },
    )
    assert res.status_code == 201
    created = res.json()
    topic_id = created["id"]
    assert created["title"] == unique_title
    assert created["status"] == "saved"

    # List
    list_res = client.get("/api/topics/")
    assert list_res.status_code == 200
    assert any(t["id"] == topic_id for t in list_res.json())

    # Update notes & status
    patch_res = client.patch(
        f"/api/topics/{topic_id}",
        json={"notes": "Target IEEE JBHI", "status": "in_progress"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["notes"] == "Target IEEE JBHI"
    assert patch_res.json()["status"] == "in_progress"

    # Delete
    del_res = client.delete(f"/api/topics/{topic_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True


def test_google_trends_rss_parsing():
    from services import trends_service

    sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:ht="https://trends.google.com/trending/rss">
      <channel>
        <item>
          <title>AI Agents</title>
          <ht:approx_traffic>50000+</ht:approx_traffic>
          <pubDate>Mon, 30 Nov 2026 10:00:00 +0000</pubDate>
          <ht:news_item>
            <ht:news_item_title>AI Agents Transform Workflows</ht:news_item_title>
            <ht:news_item_url>https://example.com/ai-agents</ht:news_item_url>
            <ht:news_item_source>TechDaily</ht:news_item_source>
          </ht:news_item>
        </item>
      </channel>
    </rss>"""

    mock_resp = MagicMock()
    mock_resp.text = sample_xml
    mock_resp.raise_for_status = MagicMock()

    with patch("services.trends_service.httpx.get", return_value=mock_resp):
        items = trends_service.fetch_google_trends_daily(geo="US", limit=5)

    assert len(items) == 1
    assert items[0]["title"] == "AI Agents"
    assert items[0]["traffic"] == "50000+"
    assert items[0]["news_source"] == "TechDaily"


def test_suggest_keywords_endpoint(client):
    mock_result = {
        "seed_keyword": "federated learning",
        "geo": "US",
        "trends_context": {
            "google_trends_entities": [],
            "google_suggest_queries": ["federated learning healthcare"],
            "daily_trends_sample": [],
        },
        "keywords": [
            {
                "keyword": "differential privacy",
                "category": "Trending Now",
                "trend_relevance": "Frequently paired with federated learning for medical compliance.",
            }
        ],
    }

    with patch(
        "services.trends_service.suggest_related_trending_keywords",
        return_value=mock_result,
    ):
        res = client.post(
            "/api/research/suggest-keywords",
            json={"seed_keyword": "federated learning", "existing_keywords": ["federated learning"]},
        )

    assert res.status_code == 200
    data = res.json()
    assert data["seed_keyword"] == "federated learning"
    assert len(data["keywords"]) == 1
    assert data["keywords"][0]["keyword"] == "differential privacy"


def test_topic_categories_and_gap_topics_endpoint(client):
    from services import research_service

    # Verify new scholarly categories exist
    for cat in ("applied_solution", "gap_driven", "empirical", "methodological", "comparative", "systematic_review", "policy_ethics", "all"):
        assert cat in research_service.TOPIC_TYPE_CONFIGS

    sample_papers = [
        {
            "title": "Federated Learning in Rural Clinics: Pilot Evaluation",
            "authors": ["Ada Lovelace", "Alan Turing"],
            "year": 2025,
            "journal": "Journal of Medical AI",
            "abstract": "We evaluated federated learning across two clinics. Limitations include small sample size and high edge latency.",
            "doi": "10.1000/test-fl-2025",
            "url": "https://doi.org/10.1000/test-fl-2025",
            "citation_count": 12,
            "source": "openalex",
        }
    ]

    with (
        patch("services.research_service.search_openalex", return_value=sample_papers),
        patch("services.research_service.search_semantic_scholar", return_value=[]),
        patch("services.research_service.search_arxiv", return_value=[]),
        patch.dict("services.llm_service.PROVIDER_REGISTRY", {}, clear=True),
    ):
        res = client.post(
            "/api/research/gap-topics",
            json={
                "keywords": "federated learning, rural clinics",
                "year_from": 2024,
                "limit": 8,
                "topic_type": "gap_driven",
                "provider": "nonexistent_fallback_test",
            },
        )

    assert res.status_code == 200
    payload = res.json()
    assert payload["articles_count"] == 1
    assert len(payload["extracted_gaps"]) >= 1
    assert len(payload["topics"]) >= 1
    assert "addressed_gap" in payload["topics"][0]
    assert "quality_checks" in payload["topics"][0]

