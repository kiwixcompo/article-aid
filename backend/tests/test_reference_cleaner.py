"""
Tests for recall-safe Reference Relevance Cleaner engine and API endpoints:
  - Synonym / stem / acronym matching (ensures important relevant papers are never missed)
  - Recall-safe guardrails (sparse abstract protection, high-citation protection, cited-in-draft protection)
  - POST /api/projects/{id}/references/analyze-relevance
  - POST /api/projects/{id}/references/clean-batch
"""
import json
import os
import sys
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app  # noqa: E402
from services import research_service  # noqa: E402


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_synonym_and_stem_relevance_scoring():
    topic_title = "Machine Learning for Telemedicine Diagnostics in Rural Clinics"

    # Uses synonym/acronym phrasing ("ML", "telehealth", "underserved", "diagnostic")
    synonym_paper = {
        "title": "Deploying ML-Based Telehealth Screening in Underserved Primary Care",
        "abstract": "Diagnostic accuracy of lightweight neural models for remote patients.",
        "journal": "Journal of Digital Health",
    }
    off_topic_paper = {
        "title": "Mineral Composition of Basalt Formations in Coastal Iceland",
        "abstract": "Volcanic rock strata and tectonic geochemistry across northern ridges.",
        "journal": "Earth Science Quarterly",
    }

    syn_score = research_service._topic_relevance_score(synonym_paper, topic_title)
    off_score = research_service._topic_relevance_score(off_topic_paper, topic_title)

    assert syn_score >= 4
    assert off_score == 0


def test_recall_safe_guardrails_in_cleaner():
    project_title = "Federated Learning for Privacy-Preserving Clinical Diagnostics"

    refs = [
        {
            "id": 1,
            "title": "Decentralized Clinical Diagnostics with Differential Privacy",
            "authors": ["Ada Lovelace"],
            "year": 2025,
            "journal": "Medical AI",
            "abstract": "Evaluates federated optimization on multi-hospital diagnostic imaging.",
            "citation_count": 20,
            "is_cited_in_manuscript": False,
        },
        {
            "id": 2,
            "title": "Federated Clinical Screening Protocols",
            "authors": ["Alan Turing"],
            "year": 2024,
            "journal": "Lancet Digital",
            "abstract": "",  # Missing abstract metadata!
            "citation_count": 15,
            "is_cited_in_manuscript": False,
        },
        {
            "id": 3,
            "title": "Foundations of Privacy-Preserving Optimization",
            "authors": ["Grace Hopper"],
            "year": 2021,
            "journal": "NeurIPS",
            "abstract": "Theoretical convergence bounds for distributed gradient updates.",
            "citation_count": 350,  # High-citation foundational work
            "is_cited_in_manuscript": False,
        },
        {
            "id": 4,
            "title": "Sourdough Fermentation Temperature Kinetics",
            "authors": ["Jane Baker"],
            "year": 2023,
            "journal": "Food Chemistry",
            "abstract": "Lactic acid bacteria growth across artisan bread dough samples.",
            "citation_count": 8,
            "is_cited_in_manuscript": False,
        },
    ]

    # Simulate an overly aggressive LLM trying to score #2 and #3 too low
    fake_llm_json = json.dumps([
        {"id": 1, "relevance_score": 92, "verdict": "relevant", "reason": "Direct match on federated clinical diagnostics.", "matched_concepts": ["federated learning", "clinical diagnostics"]},
        {"id": 2, "relevance_score": 30, "verdict": "irrelevant", "reason": "No abstract provided.", "matched_concepts": []},
        {"id": 3, "relevance_score": 38, "verdict": "irrelevant", "reason": "Older optimization theory.", "matched_concepts": ["privacy"]},
        {"id": 4, "relevance_score": 4, "verdict": "irrelevant", "reason": "Unrelated food science paper.", "matched_concepts": []},
    ])

    mock_provider = MagicMock()
    mock_provider.generate.return_value = fake_llm_json

    with patch.dict(
        "services.llm_service.PROVIDER_REGISTRY",
        {"mock_prov": lambda: mock_provider},
    ):
        report = research_service.analyze_references_relevance(
            project_title=project_title,
            references=refs,
            strictness="recall_first",
            provider_name="mock_prov",
            model_name="mock-model",
        )

    by_id = {r["id"]: r for r in report["results"]}
    assert by_id[1]["verdict"] == "relevant"
    assert by_id[1]["recommended_action"] == "keep"

    # Sparse abstract + title match MUST be protected as supporting
    assert by_id[2]["verdict"] == "supporting"
    assert by_id[2]["recommended_action"] == "keep"

    # High-citation foundational work with domain overlap MUST be protected in recall_first mode
    assert by_id[3]["verdict"] == "supporting"
    assert by_id[3]["recommended_action"] == "keep"

    # Truly off-topic food science paper is marked for removal
    assert by_id[4]["verdict"] == "irrelevant"
    assert by_id[4]["recommended_action"] == "remove"


def test_analyze_and_clean_batch_endpoints(client):
    # Create a temporary project with a section that cites one reference
    proj_res = client.post(
        "/api/projects/",
        json={
            "title": "Federated Learning for Rural Telemedicine Diagnostics",
            "sections": [
                {"name": "Introduction", "word_limit": 500},
            ],
        },
    )
    assert proj_res.status_code == 201
    project = proj_res.json()
    project_id = project["id"]
    sections_res = client.get(f"/api/projects/{project_id}/sections")
    assert sections_res.status_code == 200
    section_id = sections_res.json()[0]["id"]

    try:
        # Update section to cite (Baker, 2022) inline
        client.put(
            f"/api/projects/{project_id}/sections/{section_id}",
            json={"content": "Prior context noted unrelated dynamics (Baker, 2022)."},
        )

        # Add 3 references: 1 relevant, 1 cited-in-draft (even if weak match), 1 off-topic uncited
        r_rel = client.post(
            f"/api/projects/{project_id}/references",
            json={
                "title": "Federated Machine Learning in Rural Telehealth Clinics",
                "authors": "Smith, A.",
                "year": 2025,
                "journal": "Telemedicine Journal",
                "metadata_json": json.dumps({
                    "title": "Federated Machine Learning in Rural Telehealth Clinics",
                    "authors": ["Smith, A."],
                    "year": 2025,
                    "journal": "Telemedicine Journal",
                    "abstract": "Privacy-preserving federated learning for remote clinic diagnostics.",
                }),
            },
        ).json()

        r_cited = client.post(
            f"/api/projects/{project_id}/references",
            json={
                "title": "Coastal Rainfall Patterns in Patagonia",
                "authors": "Baker, J.",
                "year": 2022,
                "journal": "Climate Notes",
                "metadata_json": json.dumps({
                    "title": "Coastal Rainfall Patterns in Patagonia",
                    "authors": ["Baker, J."],
                    "year": 2022,
                    "journal": "Climate Notes",
                    "abstract": "Precipitation metrics in southern South America.",
                }),
            },
        ).json()

        r_noise = client.post(
            f"/api/projects/{project_id}/references",
            json={
                "title": "Medieval Pottery Glazing Techniques",
                "authors": "Potter, H.",
                "year": 2021,
                "journal": "Archaeology Today",
                "metadata_json": json.dumps({
                    "title": "Medieval Pottery Glazing Techniques",
                    "authors": ["Potter, H."],
                    "year": 2021,
                    "journal": "Archaeology Today",
                    "abstract": "Lead-based ceramic glazes in 14th-century kilns.",
                }),
            },
        ).json()

        # Analyze relevance using deterministic fallback (mock empty provider registry for fast offline test)
        with patch.dict("services.llm_service.PROVIDER_REGISTRY", {}, clear=True):
            analyze_res = client.post(
                f"/api/projects/{project_id}/references/analyze-relevance",
                json={"strictness": "recall_first", "provider": "nonexistent_fallback"},
            )
        assert analyze_res.status_code == 200
        report = analyze_res.json()
        by_id = {r["id"]: r for r in report["results"]}

        assert by_id[r_rel["id"]]["verdict"] == "relevant"
        assert by_id[r_rel["id"]]["recommended_action"] == "keep"

        # Cited reference MUST be protected
        assert by_id[r_cited["id"]]["is_cited_in_manuscript"] is True
        assert by_id[r_cited["id"]]["recommended_action"] == "keep"

        # Uncited off-topic noise MUST be marked for removal
        assert by_id[r_noise["id"]]["verdict"] == "irrelevant"
        assert by_id[r_noise["id"]]["recommended_action"] == "remove"

        # Run batch clean to eliminate the irrelevant noise reference
        clean_res = client.post(
            f"/api/projects/{project_id}/references/clean-batch",
            json={"remove_ids": [r_noise["id"]]},
        )
        assert clean_res.status_code == 200
        clean_data = clean_res.json()
        assert clean_data["deleted_count"] == 1
        assert clean_data["remaining_count"] == 2

        # Confirm ledger only has the 2 kept references
        list_res = client.get(f"/api/projects/{project_id}/references")
        remaining_ids = {r["id"] for r in list_res.json()}
        assert remaining_ids == {r_rel["id"], r_cited["id"]}
    finally:
        client.delete(f"/api/projects/{project_id}")
