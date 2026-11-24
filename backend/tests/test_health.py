from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_health_endpoint_returns_expected_contract_without_secrets():
    settings = Settings(_env_file=None)
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "queryguard-backend",
        "environment": "development",
        "llm_model": "gemini-2.5-flash",
        "llm_configured": False,
        "langsmith_enabled": False,
    }


def test_health_endpoint_reflects_configured_flags_without_leaking_keys():
    secret_gemini = "super-secret-google-key"
    secret_langsmith = "super-secret-langsmith-key"
    settings = Settings(
        _env_file=None,
        app_env="staging",
        gemini_model="gemini-2.5-pro",
        google_api_key=secret_gemini,
        langsmith_tracing=True,
        langsmith_api_key=secret_langsmith,
    )
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/health")

    assert response.status_code == 200
    assert secret_gemini not in response.text
    assert secret_langsmith not in response.text
    assert response.json() == {
        "status": "ok",
        "service": "queryguard-backend",
        "environment": "staging",
        "llm_model": "gemini-2.5-pro",
        "llm_configured": True,
        "langsmith_enabled": True,
    }


def test_cors_allows_configured_frontend_origin():
    settings = Settings(_env_file=None, cors_origins="http://localhost:5173")
    client = TestClient(create_app(settings=settings))

    response = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
