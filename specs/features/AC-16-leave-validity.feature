Feature: AC-16 Leave validity

  Scenario: Annual leave before six months of continuous work is rejected
    Given an employee in the first year with five months of continuous work
    When annual leave is requested
    Then the request is rejected
    And the reason cites the six-month eligibility rule
    And no leave balance is consumed

  Scenario: Annual leave is available after six months
    Given an employee in the first year with six months of continuous work
    When annual leave is requested
    Then the request passes eligibility validation

  Scenario: Maternity leave is not blocked by the six-month annual leave rule
    Given an employee in the first year with three months of continuous work
    And a medical certificate recorded for the maternity case
    When maternity leave of 126 calendar days is requested
    Then the request is not rejected by the annual six-month rule
    And it is routed for the maternity order

  Scenario: A split with a part of at least fourteen calendar days is accepted
    Given an employee with 28 calendar days of annual leave
    When the leave is split into 14 and 14 calendar days
    Then both parts pass validity validation

  Scenario: A split with one short and one long part is accepted
    Given an employee with 28 calendar days of annual leave
    When the leave is split into 13 and 15 calendar days
    Then both parts pass validity validation

  Scenario: A split with no part of at least fourteen calendar days is rejected
    Given an employee with 28 calendar days of annual leave
    When the leave is split into 10, 10 and 8 calendar days
    Then the split is rejected
    And the reason cites the minimum 14-day part rule

  Scenario: Unpaid leave of 120 calendar days is accepted
    Given the employer has consented to unpaid leave
    When unpaid leave of 120 calendar days is requested
    Then the request passes validity validation

  Scenario: Unpaid leave above 120 calendar days is rejected
    Given the employer has consented to unpaid leave
    When unpaid leave of 121 calendar days is requested
    Then the request is rejected
    And the reason cites the 120-day limit

  Scenario: Maternity duration follows the clinical classification
    Given a medical certificate is recorded for each maternity case
    And the following maternity classifications:
      | classification | expected calendar days |
      | uncomplicated | 126 |
      | complicated or twins | 140 |
      | three or more fetuses | 182 |
    When maternity leave is validated for each classification
    Then each duration is accepted as within the maternity entitlement
    And the classification and duration are recorded in the decision trace

  Scenario: Time off is policy-only and not a statutory entitlement
    Given the absence type time_off is marked policy_only
    When an employee requests time off
    Then the request is evaluated by policy
    And it is not presented as a statutory right
    And no statutory accrual or legal citation is attached
