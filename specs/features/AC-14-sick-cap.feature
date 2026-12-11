Feature: AC-14 Sick leave split cap

  Scenario: The first five calendar days of an episode are employer-paid
    Given an employee with no employer-paid sick days in 2026
    When sick leave is recorded for 2026-03-02 through 2026-03-06
    Then five days are employer-paid and zero are CNAS-paid
    And no approval is required

  Scenario: The annual cap of fifteen employer-paid days applies
    Given an employee with thirteen employer-paid sick days in 2026
    When sick leave is recorded for 2026-09-07 through 2026-09-11
    Then two days are employer-paid and three are CNAS-paid
    And no approval is required
    And the payroll split is recorded for 2026-09

  Scenario: A sick episode that crosses the calendar year restarts the cap
    Given an employee with fifteen employer-paid sick days in 2026
    When sick leave is recorded for 2026-12-29 through 2027-01-02
    Then the 2026 days are CNAS-paid
    And the 2027 days are employer-paid up to the 2027 cap
    And the split is allocated by calendar year

  Scenario: Sick leave never consumes annual leave or waits for an approver
    Given an employee with an annual leave balance
    And no manager or director is available
    When sick leave is recorded for 2026-03-02 through 2026-03-06
    Then the absence is recorded
    And the annual leave balance is unchanged
    And a coverage alert is created
