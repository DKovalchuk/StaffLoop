"""Jinja2 rendering helpers for the server-rendered UI (SPEC/05_UI.md §2)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

from staffloop.application.ports.identity import ApplicationError
from staffloop.i18n.catalog import (
    CatalogSet,
    Translator,
    load_catalogs,
    resolve_locale,
)
from staffloop.i18n.formatting import Formatters, formatters

ROOT = Path(__file__).resolve().parents[4]
TEMPLATES_DIR = ROOT / "templates"
STATIC_DIR = ROOT / "static"

ENV = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(("html", "xml")),
    trim_blocks=True,
    lstrip_blocks=True,
)
ENV.globals["product_name"] = "StaffLoop"

LOCALE_LABELS = {"ru": "Русский", "ro": "Română", "en": "English"}

FLASH_KEYS = {
    "signed_in": "auth.signed_in",
    "signed_out": "auth.signed_out",
    "request_created": "requests.flash.created",
    "request_decided": "requests.flash.decided",
    "sick_recorded": "requests.flash.sick_recorded",
    "demo_reset": "demo.flash.reset",
    "demo_clock": "demo.flash.clock",
    "user_toggled": "demo.flash.user_toggled",
    "resignation_created": "resignation.flash.created",
    "candidate_created": "hiring.flash.candidate_created",
    "candidate_profile_saved": "hiring.candidates.flash.profile_saved",
    "interview_created": "hiring.interview.flash.created",
    "scorecard_submitted": "hiring.scorecard.flash.submitted",
    "cv_parsed": "hiring.candidates.flash.cv_parsed",
    "offboarding_task_completed": "offboarding.flash.task_completed",
    "requisition_created": "hiring.flash.created",
}


@dataclass(frozen=True, slots=True)
class UiContext:
    locale: str
    translator: Translator
    fmt: Formatters
    locale_from_query: bool


def _catalogs(request: Request) -> CatalogSet:
    catalogs = getattr(request.app.state, "catalogs", None)
    if catalogs is None:
        catalogs = load_catalogs()
        request.app.state.catalogs = catalogs
    return catalogs


def resolve_ui(
    request: Request,
    *,
    preferred_locale: str | None = None,
) -> UiContext:
    """Resolve the UI locale: ``?lang`` -> cookie -> profile -> default -> en."""
    settings = request.app.state.settings
    requested = request.query_params.get("lang")
    if requested is not None and requested not in {"ru", "ro", "en"}:
        raise ApplicationError("invalid_locale", status=422)
    from_query = requested is not None
    candidate = (
        requested
        or request.cookies.get("sl_locale")
        or preferred_locale
        or getattr(settings, "default_locale", "ru")
    )
    locale = resolve_locale(candidate)
    translator = Translator(
        _catalogs(request),
        locale,
        strict=bool(getattr(settings, "strict_i18n", False)),
    )
    return UiContext(
        locale=locale,
        translator=translator,
        fmt=formatters(locale, translator),
        locale_from_query=from_query,
    )


def render(
    request: Request,
    template: str,
    context: dict[str, object],
    *,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    """Render a full page or an HTMX partial with the standard cache headers."""
    context.setdefault("url_for", request.app.url_path_for)
    try:
        body = ENV.get_template(template).render(**context)
    except Exception:
        # A template bug must not take down the process; the exception handler renders 500.
        raise
    response = HTMLResponse(body, status_code=status_code, headers=headers)
    response.headers.setdefault("Vary", "HX-Request, Accept")
    response.headers.setdefault("Cache-Control", "no-store")
    locale = context.get("locale")
    if isinstance(locale, str):
        response.headers["Content-Language"] = locale
    if status_code < 400:
        set_locale_cookie(response, request, locale if isinstance(locale, str) else None)
    return response


def set_locale_cookie(
    response: HTMLResponse,
    request: Request,
    locale: str | None,
) -> None:
    if locale is None or request.query_params.get("lang") != locale:
        return
    response.set_cookie(
        "sl_locale",
        locale,
        max_age=365 * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )


def flash_messages(request: Request, translator: Translator) -> list[dict[str, str]]:
    """Map an allow-listed ``?flash=`` code to a translated toast; never echo free text."""
    code = request.query_params.get("flash")
    key = FLASH_KEYS.get(code or "")
    if key is None:
        return []
    return [{"kind": "success", "text": translator.t(key)}]


def locale_options(locale: str) -> list[dict[str, str]]:
    return [
        {"code": code, "label": LOCALE_LABELS[code], "current": "true" if code == locale else ""}
        for code in ("ru", "ro", "en")
    ]
