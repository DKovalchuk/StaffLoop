Feature: AC-05 Offboarding lifecycle

  Scenario: Resignation creates an offboarding case with notice and settlement
    Given an active employee with six unused annual leave days
    When the employee submits a resignation on 2026-05-04
    Then an offboarding case is initiated with trigger resignation
    And the notice period is 14 calendar days
    And the last working day is computed from the notice period
    And the unused leave compensation covers all six unused annual leave days
    And lifecycle tasks for handover, asset return, access revocation, and final settlement are created
    And the case status is notice_running

  Scenario: Access is revoked and pending requests are resolved on the last working day
    Given an offboarding case in handover status with the settlement recorded
    And the employee has one pending leave request and one active agent token
    When the offboarding case reaches the last working day
    Then the user account is disabled
    And the active agent token is revoked
    And the pending leave request is cancelled or reassigned
    And the offboarding case status is terminated
    And the employee status is terminated

  Scenario: The archived case turns the employee into an alumnus
    Given an offboarding case in terminated status with all lifecycle tasks complete
    When the offboarding case is archived
    Then the offboarding case status is archived
    And the employee status is alumni
    And the employee appears in the alumni roster

  Scenario: Resignation can be withdrawn within seven calendar days
    Given a resignation submitted on 2026-05-04
    When the employee withdraws the resignation on 2026-05-10
    Then the offboarding case is cancelled
    And the employee remains active
    And the withdrawal is recorded in the audit log

  Scenario: Probation failure ends employment without severance or statutory notice
    Given an employee in a probation period
    When the employer issues an order before the probation expires
    Then the offboarding case is initiated with trigger probation_fail
    And the case status is terminated
    And no severance is paid
    And no statutory notice period is applied
    And all unused annual leave is compensated
    And the order is recorded in the audit log

  Scenario: A head of unit has a one-month notice period
    Given an active employee who is a head of unit
    When the employee submits a resignation on 2026-05-04
    Then the notice period is one month
    And the last working day is computed from that notice period
    And the case status is notice_running
