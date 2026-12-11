Feature: AC-04 Sick record without approval

  Scenario: Sick leave is recorded without approval and split for payroll
    Given an active employee with no employer-paid sick days in 2026
    And a medical certificate recorded for the episode
    When the employee reports sick leave for 2026-03-02 through 2026-03-06
    Then the request status is recorded
    And no approval record is created and no manager decision is required
    And an absence of type sick exists for the period
    And no medical diagnosis is stored
    And five calendar days are employer-paid and zero are CNAS-paid
    And a coverage alert is created for the employee's team
    And payroll export rows for 2026-03 exist with the sick pay split
    And the decision trace records the split and the policy version

  Scenario: Sick leave does not consume annual leave
    Given an active employee with an annual leave balance
    When the employee reports sick leave for 2026-03-02 through 2026-03-04
    Then the annual leave balance is unchanged
    And the sick absence is recorded without approval
