"""Role-aware navigation and the shell context (SPEC/05_UI.md §3.4, §4)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from fastapi import Request

from staffloop.application.administration.demo import (
    ListDemoPersonas,
    ReadDemoLedger,
    ReadDemoState,
)
from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.ports.identity import AccessProfile
from staffloop.i18n.formatting import CHISINAU
from staffloop.interfaces.web.render import (
    UiContext,
    flash_messages,
    locale_options,
    render,
)

ALL_AUTHENTICATED = frozenset({"employee", "manager", "director", "hr", "accountant", "owner"})
EMPLOYEE_ROLES = frozenset({"employee", "manager", "director", "hr", "accountant"})
MANAGER_ROLES = frozenset({"manager", "director"})
HR_ROLES = frozenset({"hr", "director"})
OPERATOR_ROLES = frozenset({"owner", "director"})


@dataclass(frozen=True, slots=True)
class NavItem:
    key: str
    href: str
    icon: str
    group: str
    badge: str | None = None


ALL_ROLES = ALL_AUTHENTICATED
_NAV_DEFS: tuple[tuple[str, str, str, frozenset[str], str], ...] = (
    ("nav.overview", "/me", "grid", ALL_ROLES, "nav.group.workspace"),
    ("nav.profile", "/me/profile", "user", ALL_ROLES, "nav.group.workspace"),
    ("nav.directory", "/directory", "users", ALL_ROLES, "nav.group.workspace"),
    ("nav.requests", "/me/requests", "file", EMPLOYEE_ROLES, "nav.group.workspace"),
    ("nav.requisitions", "/hr/requisitions", "briefcase", HR_ROLES, "nav.group.team"),
    ("nav.candidates", "/hr/candidates", "users", HR_ROLES, "nav.group.team"),
    ("nav.offboarding", "/hr/offboarding", "exit", frozenset({"hr", "director"}), "nav.group.team"),
    ("nav.calendar", "/me/calendar", "calendar", EMPLOYEE_ROLES, "nav.group.workspace"),
    ("nav.schedule", "/me/schedule", "clock", EMPLOYEE_ROLES, "nav.group.workspace"),
    ("nav.inbox", "/manager/inbox", "inbox", MANAGER_ROLES, "nav.group.team"),
    ("nav.team", "/manager/team", "users", MANAGER_ROLES, "nav.group.team"),
    ("nav.team_calendar", "/manager/team-calendar", "calendar", MANAGER_ROLES, "nav.group.team"),
    ("nav.growth", "/me/growth", "growth", EMPLOYEE_ROLES, "nav.group.growth"),
    ("nav.payroll", "/me/payroll", "wallet", EMPLOYEE_ROLES, "nav.group.growth"),
    ("nav.events", "/company/events", "star", ALL_ROLES, "nav.group.company"),
    (
        "nav.company_overview",
        "/company/overview",
        "chart",
        frozenset({"director", "owner"}),
        "nav.group.company",
    ),
    ("nav.hr_workspace", "/hr/workspace", "briefcase", HR_ROLES, "nav.group.company"),
    (
        "nav.finance",
        "/finance/overview",
        "chart",
        frozenset({"accountant", "director"}),
        "nav.group.company",
    ),
    ("nav.demo_ledger", "/demo/ledger", "activity", OPERATOR_ROLES, "nav.group.system"),
)


def nav_for(profile: AccessProfile) -> tuple[NavItem, ...]:
    roles = set(profile.role_codes)
    return tuple(
        NavItem(key=key, href=href, icon=icon, group=group)
        for key, href, icon, allowed, group in _NAV_DEFS
        if roles & allowed
    )


def nav_groups_for(profile: AccessProfile | None) -> tuple[dict[str, object], ...]:
    if profile is None:
        return ()
    groups: list[dict[str, object]] = []
    by_group: dict[str, list[NavItem]] = {}
    for item in nav_for(profile):
        by_group.setdefault(item.group, []).append(item)
    for key, items in by_group.items():
        groups.append({"key": key, "items": tuple(items)})
    return tuple(groups)


def active_nav(path: str) -> str:
    if path == "/me":
        return "/me"
    matches = [
        href
        for _, href, _, _, _ in _NAV_DEFS
        if href != "/me" and (path == href or path.startswith(href.rstrip("/") + "/"))
    ]
    return max(matches, key=len) if matches else ""


def role_label(profile: AccessProfile, ui: UiContext) -> str:
    code = profile.primary_role_code or (profile.role_codes[0] if profile.role_codes else "")
    if not code:
        return ""
    key = f"role.{code}"
    return ui.translator.t(key) if ui.translator.has(key) else code


def initials(display_name: str) -> str:
    parts = [part for part in display_name.split() if part]
    return "".join(part[0].upper() for part in parts[:2]) or "?"


def _demo_personas(
    request: Request, current: SessionContext | None, ui: UiContext
) -> list[dict[str, Any]]:
    settings = request.app.state.settings
    if current is None or not settings.demo_mode:
        return []
    roles = set(current.profile.role_codes)
    if not roles & OPERATOR_ROLES:
        return []
    try:
        roster = ListDemoPersonas(
            request.app.state.uow_factory,
            clock=request.app.state.clock,
            demo_mode=settings.demo_mode,
            is_prod=settings.is_prod,
        ).execute(actor_user_id=current.profile.user_id)
    except Exception:
        return []
    return [
        {
            "user_id": str(persona.user_id),
            "display_name": persona.display_name,
            "email": persona.email,
            "role_code": persona.role_code,
            "role_label": (
                ui.translator.t(f"role.{persona.role_code}")
                if persona.role_code and ui.translator.has(f"role.{persona.role_code}")
                else persona.role_code or ""
            ),
            "active": persona.active,
        }
        for persona in roster
    ]


def _demo_panel(
    request: Request, current: SessionContext | None, ui: UiContext
) -> tuple[object, object, str]:
    settings = request.app.state.settings
    if current is None or not settings.demo_mode:
        return None, None, ""
    if not set(current.profile.role_codes) & OPERATOR_ROLES:
        return None, None, ""
    try:
        state = ReadDemoState(
            request.app.state.uow_factory,
            clock=request.app.state.clock,
            demo_mode=settings.demo_mode,
            is_prod=settings.is_prod,
        ).execute(
            actor_user_id=current.profile.user_id,
            real_now=request.app.state.real_clock.now(),
        )
        ledger = ReadDemoLedger(
            request.app.state.uow_factory,
            clock=request.app.state.clock,
            demo_mode=settings.demo_mode,
            is_prod=settings.is_prod,
        ).execute(
            actor_user_id=current.profile.user_id,
            request_id=getattr(request.state, "request_id", None),
        )
    except Exception:
        return None, None, ""
    return state, ledger.counters, state.now.astimezone(CHISINAU).strftime("%Y-%m-%dT%H:%M")


def shell_context(
    request: Request,
    ui: UiContext,
    *,
    current: SessionContext | None,
    active: str,
    **page: object,
) -> dict[str, object]:
    """Build the shared layout context plus page-specific values."""
    settings = request.app.state.settings
    translator = ui.translator
    profile = current.profile if current is not None else None
    demo_state, demo_counters, demo_now_input = _demo_panel(request, current, ui)
    context: dict[str, object] = {
        "request": request,
        "locale": ui.locale,
        "t": translator.t,
        "has_key": translator.has,
        "fmt": ui.fmt,
        "settings": settings,
        "current": current,
        "profile": profile,
        "nav_items": nav_for(profile) if profile is not None else (),
        "nav_groups": nav_groups_for(profile),
        "active": active,
        "role_label": role_label(profile, ui) if profile is not None else "",
        "initials": initials(profile.display_name) if profile is not None else "",
        "csrf_token": current.csrf_token if current is not None else "",
        "flash_messages": flash_messages(request, translator),
        "locale_options": locale_options(ui.locale),
        "current_path": request.url.path,
        "current_path_with_query": _path_without_lang(request),
        "locale_form_params": [
            (key, value)
            for key, value in request.query_params.multi_items()
            if key not in {"lang", "fragment", "flash"}
        ],
        "demo_mode": bool(settings.demo_mode),
        "demo_operator": bool(profile is not None and set(profile.role_codes) & OPERATOR_ROLES),
        "demo_personas": _demo_personas(request, current, ui),
        "demo_state": demo_state,
        "demo_counters": demo_counters,
        "demo_now_input": demo_now_input,
        "demo_idempotency_key": uuid4().hex,
        "offline": bool(settings.offline),
        "request_id": getattr(request.state, "request_id", ""),
        "app_version": settings.app_version,
        "environment": settings.app_env,
    }
    context.update(page)
    return context


def _path_without_lang(request: Request) -> str:
    pairs = [
        (key, value)
        for key, value in request.query_params.multi_items()
        if key not in {"lang", "fragment", "flash"}
    ]
    if not pairs:
        return request.url.path
    from urllib.parse import urlencode

    return f"{request.url.path}?{urlencode(pairs)}"


def render_page(
    request: Request,
    ui_context: UiContext,
    template: str,
    *,
    current: SessionContext | None,
    active: str = "",
    status_code: int = 200,
    context: Mapping[str, object] | None = None,
) -> Any:
    page = dict(context or {})
    rendered = shell_context(request, ui_context, current=current, active=active, **page)
    return render(request, template, rendered, status_code=status_code)


def render_login(
    request: Request,
    ui_context: UiContext,
    *,
    personas: list[dict[str, Any]],
    error_code: str | None = None,
    error_message: str | None = None,
    next_url: str = "/me",
    status_code: int = 200,
    email: str = "",
) -> Any:
    translator = ui_context.translator
    error_key = f"auth.{error_code}" if error_code else None
    context = {
        "request": request,
        "locale": ui_context.locale,
        "t": translator.t,
        "fmt": ui_context.fmt,
        "settings": request.app.state.settings,
        "current": None,
        "profile": None,
        "personas": personas,
        "error": error_message
        or (translator.t(error_key) if error_key and translator.has(error_key) else None),
        "next_url": next_url,
        "email": email,
        "demo_mode": bool(request.app.state.settings.demo_mode),
        "offline": bool(request.app.state.settings.offline),
        "request_id": getattr(request.state, "request_id", ""),
        "app_version": request.app.state.settings.app_version,
        "flash_messages": flash_messages(request, translator),
        "locale_options": locale_options(ui_context.locale),
        "current_path": request.url.path,
        "current_path_with_query": _path_without_lang(request),
        "locale_form_params": [
            (key, value)
            for key, value in request.query_params.multi_items()
            if key not in {"lang", "fragment", "flash"}
        ],
    }
    return render(
        request,
        "pages/login.html",
        context,
        status_code=status_code,
    )
