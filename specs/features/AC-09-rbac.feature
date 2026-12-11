Feature: AC-09 RBAC, segregation of duties, and delegation

  Scenario: No one approves their own request
    Given a manager who submitted their own annual leave request
    When the manager attempts to decide that request
    Then the decision is rejected
    And the request status is unchanged
    And the denied attempt is recorded in the audit log

  Scenario: A manager is limited to the org-unit subtree
    Given a manager of the Technology org unit
    And a leave request from an employee in the Sales org unit
    When the manager requests the Sales request or attempts a decision
    Then access is denied
    And no request data is returned
    And the denied attempt is recorded in the audit log

  Scenario: A director's request routes to the owner
    Given a director who submits an annual leave request
    When the request is evaluated
    Then the approval is routed to the owner
    And the director cannot approve it

  Scenario: An HR request routes to the director
    Given an HR specialist who submits an annual leave request
    When the request is evaluated
    Then the approval is routed to the director
    And the HR specialist cannot approve it

  Scenario: An absent approver falls back through the chain
    Given a manager on leave and an unavailable manager.manager
    And an available director
    When a team request requires approval
    Then the request is routed to the director
    And the fallback is recorded in the decision trace

  Scenario: The owner is the final fallback
    Given no manager or director is available
    When a request requires approval
    Then the request is routed to the owner

  Scenario: The accountant sees absence categories but not medical details
    Given an accountant exporting payroll rows
    When the export includes a sick absence
    Then the absence category and pay code are present
    And the medical certificate and diagnosis are absent
