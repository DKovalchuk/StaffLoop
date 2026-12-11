Feature: AC-03 Leave conflict with ranked alternatives

  Scenario: A coverage conflict routes the request to a manager with three ranked alternatives
    Given an active employee with sufficient annual leave balance
    And the team coverage would fall below the minimum on 2026-04-06 through 2026-04-08
    When the employee submits annual leave for 2026-04-06 through 2026-04-08
    Then the request status is pending_manager
    And three alternative date ranges are returned, ranked from 1 to 3
    And every alternative satisfies the balance, coverage, blackout, and duration constraints
    And every alternative includes a coverage explanation
    And the decision trace records the coverage shortfall and the matched conflict rule

  Scenario: Alternative ranking is deterministic
    Given the same employee, request, calendar, and coverage facts
    When the alternatives are evaluated twice
    Then the ranking order and the explanations are identical

  Scenario: The manager selects a ranked alternative
    Given a pending leave request with three ranked alternatives
    When the manager selects alternative 2
    Then the request is re-evaluated for the selected dates
    And the selected alternative and its rank are recorded in the decision trace
