Feature: AC-12 Agent tools

  Scenario: Two-phase leave proposal executes exactly once
    Given an employee agent token with the employee scope
    When propose_leave is called with dry_run true
    Then the response contains a preview, a decision trace, and a confirm token
    And no request is created
    And the dry run writes an audit preview row
    When the confirm phase is called with the token, the preview hash, and Idempotency-Key K
    Then exactly one request is created
    And a replay with key K returns the same response without a second request
    And the audit entry records the agent actor, the on-behalf-of user, the tool, the token, and the confirmed outcome

  Scenario: A confirm token cannot be reused after expiry
    Given an expired confirm token
    When the confirm phase is called
    Then the call is rejected as an expired token
    And no request is created

  Scenario: A consumed confirm token is single-use
    Given a confirm token that was already consumed
    When the confirm phase is called again with a different Idempotency-Key
    Then the call is rejected as a consumed token
    And no second request is created

  Scenario: The server re-validates facts at confirm time
    Given a preview created when the balance was sufficient
    And the balance changed before the confirm phase
    When the confirm phase is called with the preview
    Then the server re-evaluates the facts
    And the call is rejected as a stale preview
    And no stale approval is recorded
    And the outcome and reason are recorded in the decision trace

  Scenario: A revoked token cannot call a tool
    Given a revoked agent token
    When propose_leave is called
    Then the call is denied
    And the audit log records the denied attempt with the token state

  Scenario: A tool call is limited to its scope
    Given a token with only the candidate_token scope
    When propose_leave is called
    Then the call is denied
    And the audit log records the denied attempt
