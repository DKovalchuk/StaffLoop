"""Request and correlation ids at the HTTP boundary (SPEC/20, T23)."""

from __future__ import annotations

import re
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from structlog.contextvars import get_contextvars

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.settings import Settings

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


def _probe_app(settings: Settings) -> FastAPI:
    """Build the real app plus a route that exposes the request tracing state."""

    app = create_app(settings)
    app.state.probe_calls = []

    @app.get("/_test/tracing", response_model=None)
    def tracing_probe(request: Request) -> JSONResponse:
        app.state.probe_calls.append("called")
        return JSONResponse(
            {
                "request_id": request.state.request_id,
                "correlation_id": str(request.state.correlation_id),
                "context": dict(get_contextvars()),
            }
        )

    return app


@pytest.mark.unit
def test_supplied_request_and_correlation_ids_are_echoed_and_bound(
    settings: Settings,
) -> None:
    request_id = "trace-request-0001"
    correlation_id = uuid4()
    with TestClient(_probe_app(settings)) as client:
        response = client.get(
            "/_test/tracing",
            headers={"X-Request-ID": request_id, "X-Correlation-ID": str(correlation_id).upper()},
        )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == request_id
    assert response.headers["X-Correlation-ID"] == str(correlation_id)
    body = response.json()
    assert body["request_id"] == request_id
    assert body["correlation_id"] == str(correlation_id)
    assert body["context"] == {
        "request_id": request_id,
        "correlation_id": str(correlation_id),
    }


@pytest.mark.unit
def test_absent_correlation_id_is_derived_from_the_request_id(settings: Settings) -> None:
    request_id = "trace-request-0002"
    with TestClient(_probe_app(settings)) as client:
        first = client.get("/_test/tracing", headers={"X-Request-ID": request_id})
        second = client.get("/_test/tracing", headers={"X-Request-ID": request_id})

    assert first.status_code == 200
    assert second.status_code == 200
    derived = UUID(first.headers["X-Correlation-ID"])
    assert first.headers["X-Correlation-ID"] == second.headers["X-Correlation-ID"]
    assert first.json()["correlation_id"] == str(derived)
    assert first.json()["context"]["correlation_id"] == str(derived)


@pytest.mark.unit
def test_invalid_correlation_id_is_rejected_before_the_route(settings: Settings) -> None:
    request_id = "trace-request-0003"
    pii = "ivan.petrov@example.com"
    app = _probe_app(settings)
    with TestClient(app) as client:
        response = client.get(
            "/_test/tracing",
            headers={"X-Request-ID": request_id, "X-Correlation-ID": pii},
        )

    assert app.state.probe_calls == []
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "validation_failed"
    assert body["status"] == 400
    assert body["request_id"] == request_id
    assert UUID(body["correlation_id"])
    assert body["correlation_id"] == response.headers["X-Correlation-ID"]
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert body["errors"] == [
        {
            "pointer": "X-Correlation-ID",
            "code": "invalid_format",
            "detail": "X-Correlation-ID must be an RFC 4122 UUID",
        }
    ]
    assert pii not in response.text
    assert pii not in response.headers["X-Correlation-ID"]


@pytest.mark.unit
def test_non_canonical_uuid_text_is_rejected(settings: Settings) -> None:
    malformed = [uuid4().hex, f"{{{uuid4()}}}", f"urn:uuid:{uuid4()}", ""]
    with TestClient(_probe_app(settings)) as client:
        for raw in malformed:
            response = client.get("/_test/tracing", headers={"X-Correlation-ID": raw})
            assert response.status_code == 400
            assert response.json()["code"] == "validation_failed"
            assert UUID(response.headers["X-Correlation-ID"])


@pytest.mark.unit
def test_request_id_boundaries_and_invalid_formats(settings: Settings) -> None:
    with TestClient(_probe_app(settings)) as client:
        for raw in ("a" * 8, "a" * 128):
            accepted = client.get("/_test/tracing", headers={"X-Request-ID": raw})
            assert accepted.headers["X-Request-ID"] == raw
        for raw in ("short", "a" * 7, "a" * 129, "bad id!"):
            rejected = client.get("/_test/tracing", headers={"X-Request-ID": raw})
            generated = rejected.headers["X-Request-ID"]
            assert generated != raw
            assert REQUEST_ID_PATTERN.fullmatch(generated)


@pytest.mark.unit
def test_application_error_problem_details_carry_both_ids(settings: Settings) -> None:
    request_id = "trace-request-0020"
    correlation_id = uuid4()
    with TestClient(create_app(settings)) as client:
        response = client.get(
            "/api/v1/admin/roles",
            headers={"X-Request-ID": request_id, "X-Correlation-ID": str(correlation_id)},
        )

    assert response.status_code == 401
    body = response.json()
    assert body["request_id"] == request_id
    assert body["correlation_id"] == str(correlation_id)
    assert response.headers["X-Correlation-ID"] == str(correlation_id)
    assert response.headers["X-Request-ID"] == request_id
