# StaffLoop browser e2e pack

Full UI/UX coverage for the T07 page set, the rich demo workspace, role desks, theme,
language persistence, calendar UX and shared shell/error pages.
It uses `pytest-playwright` (sync API) and talks to a real seeded application over HTTP.

## Run

```bash
make e2e-prepare                 # migrations + demo reset + document templates/demo doc
BASE_URL=http://127.0.0.1:8000 make test-e2e
```

`e2e-prepare` is required: the demo seed is synthetic and resettable, and the destructive
reset test at the end restores the same seed. In CI the same two steps run after the compose
app becomes healthy. If `BASE_URL` is unset all tests skip; if the seed is missing the
session fixture skips with a clear message instead of failing on a blank login page.

For local runs with the Playwright browser bundle in `.playwright/`:

```bash
PLAYWRIGHT_BROWSERS_PATH="$PWD/.playwright" \
BASE_URL=http://127.0.0.1:8000 pytest -m e2e -q

# Targeted offboarding / HR-disabled slice
BASE_URL=http://127.0.0.1:8000 \
PLAYWRIGHT_BROWSERS_PATH="$PWD/.playwright" \
pytest -m e2e tests/e2e/test_offboarding.py tests/e2e/test_hr_disabled.py -q

# Targeted hire flow
BASE_URL=http://127.0.0.1:8000 \
PLAYWRIGHT_BROWSERS_PATH="$PWD/.playwright" \
pytest -m e2e tests/e2e/test_hiring.py -q
```

## Scope

| File | What it proves |
|---|---|
| `test_auth_shell.py` | sign-in, disabled persona, demo/password auth, logout, 403 next, role-based nav, role switcher, locale switcher, skip link, no overflow |
| `test_cabinet.py` | balance cards, empty/upcoming/document states, request count, conditional trace links, quick actions, owner/accountant variants |
| `test_requests.py` | list + filters, leave/sick forms, auto-approval result, pay split, inline validation, HTMX submit, no-JS fallback, CSRF 403, role gates |
| `test_calendars.py` | month grid, holiday/absence reason labels, color legend, today `aria-current`, HTMX month swap with URL stable, day panel, keyboard arrows, mobile width, team heatmap, invalid month, role gates |
| `test_manager.py` | routed inbox, veto, decision, stale-version 409, accessible decision controls, impact/veto regions, role gates |
| `test_trace.py` | facts, rules/guard, effects, raw JSON, replay, foreign-request 404, no dead trace link |
| `test_demo.py` | demo bar, +1 day/absolute date with session survival, due jobs, ledger counters/entries, user toggle disable/restore, role gate |
| `test_zz_demo_reset.py` | destructive reset, session invalidation, reseed and clock restore |
| `test_i18n.py` | ru/ro/en catalogs, plurals, dates, localized inbox/ledger, no raw keys, invalid locale |
| `test_locale_theme.py` | instant select switch (no Apply), localStorage, server DB preference on a fresh device, anonymous persistence, light/dark toggle, reload persistence, dark contrast, no-JS fallback, system dark |
| `test_workspace.py` | rich overview, grouped role sidebar, profile, directory search/detail, payroll, growth, schedule, events, team/HR/finance/company desks, mock badges, role gates |
| `test_hiring.py` | S02/AC-01: blind scorecard completion, F-13 two-step offer wizard, one-time accept link, P13 metadata/DOCX/accept form, anonymous 409/422/404 negatives, hired candidate |
| `test_offboarding.py` | P03 resignation form/result, P09 director board + checklist completion, scoped manager tasks, employee role gate |
| `test_hr_disabled.py` | AC-06 anchor: disabled HR (covered in `test_auth_shell`), director delegation banner + HR task completion, employee gate |
| `test_accessibility.py` | one h1/main/nav, duplicate ids, labels, alt text, accessible button names, error focus, skip link, mobile overflow, key contrast, workspace pages and dark mode |
| `test_errors.py` | 404/403/422/429 contracts, localized 404, no traceback/SQL leakage |

## Conventions

- Every test starts logged out (`login_as`) and uses its own persona; no ordering dependency.
  `login_as` seeds the `sl_locale=ru` cookie so tests that assert Russian copy are not
  affected by another test changing the persisted user locale.
- Requests use unique dates and the request id from `data-testid`/URL; assertions avoid
  hardcoded database UUIDs except seeded fixtures.
- Because the demo clock is virtual, session lifetime intentionally follows **real** time in
  demo mode. This keeps the operator signed in when the clock jumps by 1/7/30 days.
- The request forms opt into HTMX (`hx-post`, `hx-target`, `hx-swap`); 422 form fragments
  are swapped via `static/app.js` (`htmx:beforeSwap`) and the error summary receives focus.
- The no-JS tests use a separate browser context with JavaScript disabled; they assert the
  303/full-page fallback rather than HTMX.
- Locale changes are instant: the select POSTs to `/ui/locale`, stores the DB preference for
  authenticated users and localStorage for the browser, then reloads. The Apply button is a
  no-JS fallback and is hidden by `theme.js` adding the `js` class.
- Theme selection is stored in `localStorage` (`staffloop.theme`); the head script applies it
  before first paint and CSS tokens have a dark palette. Every workspace mock is marked with
  a visible demo chip and non-functional actions are disabled.
- `make e2e-prepare` is the only supported way to get deterministic data; tests must not
  assume an empty audit log. The hiring flow mutates the candidate/offer fixture and reseeds
  the demo in its teardown so later files stay deterministic.

## Artifacts / debugging

Run with `--screenshot=only-on-failure --tracing=retain-on-failure` (140 tests); CI uploads
`test-results/` and `playwright-report/`. The compose job prints container logs on failure.
