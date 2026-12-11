Feature: AC-02 Leave auto-approve

  Scenario: A three-day annual leave request is auto-approved
    Given an active employee with at least 10 unused annual leave days
    And the team coverage requirement is met for 2026-03-16 through 2026-03-18
    And no blackout period covers those dates
    And the request meets the notice and schedule requirements
    When the employee submits annual leave for 2026-03-16 through 2026-03-18
    Then the request status is auto_approved
    And the leave balance is reduced by 3 calendar days
    And a planned absence exists for the period
    And the company calendar reflects the planned absence
    And the manager veto window is open for 24 hours
    And the decision trace records the policy version, facts, and matched rules
    And an outbox event is stored in the same transaction as the request
    And no manager approval is created

  Scenario: A manager veto inside the window reverses the auto-approval
    Given an annual leave request that was auto-approved for 2026-03-16 through 2026-03-18
    And the 24-hour veto window is open
    When the manager vetoes the request
    Then the request status is vetoed
    And the absence is cancelled
    And the leave balance reservation is restored
    And the veto is recorded in the audit log

  Scenario: A four-day annual leave request needs a manager
    Given an active employee with at least 10 unused annual leave days
    And the team coverage requirement is met for 2026-03-16 through 2026-03-19
    And no blackout period covers those dates
    When the employee submits annual leave for 2026-03-16 through 2026-03-19
    Then the request status is pending_manager
    And no absence is materialized before the decision
    And the decision trace records the threshold rule

  Scenario: A repeated submission with the same idempotency key creates one request
    Given an active employee with sufficient annual leave balance
    When the employee submits the same annual leave request twice with the same Idempotency-Key
    Then exactly one request exists
    And the second response is marked as a replay of the first
