"""Pure availability engine (SPEC/14).

This is a domain-service package: calendar, schedule, duration, coverage, blackout, conflict
and accrual calculations over read-model DTOs. It owns no aggregate and no table. The People
context owns the real ``WorkSchedule`` aggregate; this package receives a snapshot and returns
facts/conflicts. Absences and application use cases compose it and write the ``DecisionTrace``.
"""
