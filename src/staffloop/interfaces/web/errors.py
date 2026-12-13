"""HTML error pages (SPEC/05_UI.md §5.19) for non-API routes."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse

from staffloop.i18n.catalog import Translator, load_catalogs
from staffloop.i18n.formatting import formatters
from staffloop.interfaces.web.render import UiContext, render, resolve_ui

STATUS_KEYS: dict[int, tuple[str, str]] = {
    401: ("errors.forbidden.title", "auth.session_expired"),
    403: ("errors.forbidden.title", "errors.forbidden.detail"),
    404: ("errors.not_found.title", "errors.not_found.detail"),
    409: ("errors.conflict.title", "errors.conflict.detail"),
    422: ("errors.validation.title", "errors.validation.detail"),
    429: ("errors.rate_limited.title", "errors.rate_limited.detail"),
    500: ("errors.internal.title", "errors.internal.detail"),
    503: ("errors.unavailable.title", "errors.unavailable.detail"),
}

SPECIAL_DETAIL_KEYS = {
    "user_disabled": "auth.user_disabled",
    "csrf_failed": "errors.csrf.detail",
    "invalid_locale": "errors.invalid_locale.detail",
    "unknown_fragment": "errors.unknown_fragment.detail",
    "authentication_required": "auth.session_expired",
    "session_expired": "auth.session_expired",
}


def _safe_ui(request: Request) -> UiContext:
    try:
        return resolve_ui(request)
    except Exception:
        settings = request.app.state.settings
        locale = getattr(settings, "default_locale", "ru")
        catalogs = getattr(request.app.state, "catalogs", None) or load_catalogs()
        translator = Translator(catalogs, locale)
        return UiContext(
            locale=locale,
            translator=translator,
            fmt=formatters(locale, translator),
            locale_from_query=False,
        )


def html_error(
    request: Request,
    *,
    code: str,
    status: int,
    detail: str | None = None,
    retry_after: int | None = None,
) -> HTMLResponse:
    """Render the shared error page with a copyable code and request id."""
    ui = _safe_ui(request)
    translator = ui.translator
    title_key, detail_key = STATUS_KEYS.get(
        status, ("errors.internal.title", "errors.internal.detail")
    )
    title = translator.t(title_key)
    special = SPECIAL_DETAIL_KEYS.get(code)
    message = translator.t(special) if special else translator.t(detail_key)
    context = {
        "locale": ui.locale,
        "t": translator.t,
        "fmt": ui.fmt,
        "status": status,
        "code": code,
        "title": title,
        "message": message,
        "detail": detail,
        "request_id": getattr(request.state, "request_id", ""),
        "settings": request.app.state.settings,
        "retry_after": retry_after,
        "current_path": request.url.path,
    }
    response = render(request, "errors/error.html", context, status_code=status)
    if retry_after is not None:
        response.headers["Retry-After"] = str(retry_after)
    return response
