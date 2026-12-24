import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import main
from backend.config import settings
from backend.db import Base


@pytest.fixture
def api(tmp_path, monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(main, "Session", factory)
    monkeypatch.setattr(main, "init_db", lambda: Base.metadata.create_all(engine))
    monkeypatch.setattr(settings, "inline_worker", False)
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings,"fixture_access",True)
    monkeypatch.setattr(settings, "pilot_password", "")
    monkeypatch.setattr(settings, "nvidia_api_key", "test-provider-key")
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with TestClient(main.app, headers={"X-Requested-With": "ResearchPilot"}) as client:
        yield client, factory
    engine.dispose()


def pytest_addoption(parser):
    parser.addoption(
        "--check-api-routes",
        action="store_true",
        help="Require a successful response for every public API operation in the full suite.",
    )


@pytest.fixture(scope="session", autouse=True)
def audit_http_routes(request):
    if not request.config.getoption("--check-api-routes"):
        yield
        return
    from starlette.routing import compile_path

    routes = {
        (method.upper(), path): compile_path(path)[0]
        for path, methods in main.app.openapi()["paths"].items()
        if path.startswith("/api/v1/")
        for method in methods
    }
    covered = set()
    original = TestClient.send

    def observe(self, req, *args, **kwargs):
        response = original(self, req, *args, **kwargs)
        if self.app is main.app and response.is_success:
            for operation, pattern in routes.items():
                if operation[0] == req.method and pattern.fullmatch(req.url.path):
                    covered.add(operation)
                    break
        return response

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(TestClient, "send", observe)
        yield
    missing = routes.keys() - covered
    assert not missing, f"No successful HTTP test for {sorted(missing)}"
