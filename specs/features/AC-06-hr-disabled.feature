Feature: AC-06 HR disabled anchor

  Scenario: All flows complete while the HR account is disabled
    Given the seeded HR specialist is on maternity leave for 126 calendar days
    And the HR user account is disabled
    And the HR approval rights are delegated to the director for the leave period
    When a candidate is hired, a conflicting leave request is decided, and a resignation is processed
    Then each flow reaches its expected end state without the HR user
    And the director acts as the approver for the delegated decisions
    And the audit log records the delegation and the acting approver for each decision
    And no request remains pending because the HR account is disabled

  Scenario: The HR maternity request is routed before the account is disabled
    Given the HR specialist submits a maternity leave request for 126 calendar days
    When the request is evaluated
    Then the approval is routed to the director
    And the HR specialist can see the request before the account is disabled

  Scenario: The HR maternity absence is a real absence
    Given the seeded HR specialist reports maternity leave
    When the absence is materialized
    Then an absence of type maternity exists for 126 calendar days
    And the HR user account is disabled for the absence period
    And the absence is visible in the company calendar
