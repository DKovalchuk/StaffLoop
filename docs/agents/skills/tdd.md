# TDD playbook

Normative: [`TEST_QUALITY.md`](../../engineering/TEST_QUALITY.md), [`TESTING.md`](../../engineering/TESTING.md),
[`RULES.md`](../../engineering/RULES.md).

## Before writing code

1. Read the AC and the feature. Write down the behaviour in one sentence.
2. Fill the matrix cells for the change: happy, negative, boundary, side effects, error contract.
3. Find the test level: domain unit, application unit with fakes, integration with Postgres,
   acceptance through pytest-bdd, e2e through Playwright.
4. Write the failing test and run it. Save the command and the failure line.

```bash
uv run pytest tests/unit/domain/test_x.py -q
```

## While implementing

- Make the smallest change that passes the test; do not edit the assertion.
- Add the next case (negative, boundary) before adding more code.
- Side effects are part of the behaviour: assert the audit row, the event/outbox row, the
  idempotency record, the notification.
- Use a fixed `Clock`, fixed UUIDs only where identity matters, and fakes at ports.
- No `time.sleep`, no network, no wall clock, no `pytest.skip` for a green path.

## After green

```bash
uv run pytest -m unit
uv run pytest -m integration
uv run pytest -m acceptance
uv run python tools/check_test_quality.py
uv run python tools/check_clock.py
make coverage
```

Fill the PR matrix: behaviour, happy, negative, boundary, side effects, AC, coverage.

## Common mistakes

- A test that asserts the mock was called instead of the observable result.
- A test that passes because the exception type is too broad.
- A happy-path-only test for a calculator with caps and dates.
- A regression test that would pass with the bug reintroduced.
- A test that relies on execution order or on the development database.
- Coverage raised with assertion-free tests.

## Definition of done for a behaviour

- [ ] Failing test existed and its failure reason is recorded.
- [ ] Happy, negative, and boundary cases where applicable.
- [ ] Side effects asserted.
- [ ] Tests deterministic and isolated.
- [ ] Matrix filled and coverage gates green.
