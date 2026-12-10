"""Demo page tests: GET / serves the static page with every demo
element, and the JSON service description lives at GET /v1 now."""
import pytest
from fastapi.testclient import TestClient

from router.app import create_app
from router.config import Settings


@pytest.fixture
def client():
    app = create_app(settings=Settings(), start_background=False)
    return TestClient(app)


def test_root_serves_demo_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    body = resp.text
    assert "Subnet Router" in body
    # Scoreboard strip.
    assert 'id="scoreboard"' in body
    # Chat box wired to the chat route.
    assert 'id="chat-form"' in body
    assert 'id="chat-input"' in body
    assert "/v1/chat/completions" in body
    # Search box wired to the search route.
    assert 'id="search-form"' in body
    assert 'id="search-input"' in body
    assert "/v1/search" in body
    # File drop wired to the file routes.
    assert 'id="file-drop"' in body
    assert "/v1/files/" in body
    # Kill switch wired to the admin route.
    assert 'id="break-subnet-64"' in body
    assert 'id="restore-subnet-64"' in body
    assert "/v1/admin/break-subnet-64" in body
    # The why panel names both verified failures.
    assert "410 Gone" in body
    assert "1 January 2027" in body
    # Honest labels: Fortytwo is not a subnet, the stand-in is
    # labelled as one.
    assert "not a Bittensor subnet" in body
    assert "stand-in" in body


def test_api_root_moved_to_v1(client):
    resp = client.get("/v1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["service"] == "subnet-router"
    assert body["status_endpoint"] == "/v1/status"
    assert body["demo_page"] == "/"


def test_chat_models_endpoint(client):
    resp = client.get("/v1/chat/models")
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "chutes"
    assert body["subnet"] == 64
    assert body["models"] == []
