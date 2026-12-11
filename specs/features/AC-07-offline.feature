Feature: AC-07 Offline demo

  Scenario: All Tier-0 flows complete without LLM keys
    Given OFFLINE=1 and no LLM API key is configured
    When the demo runs hiring, annual leave, sick leave, and offboarding flows
    Then every flow reaches its expected end state
    And natural-language intake is replaced by the structured form path
    And CV parsing returns an explicit offline fallback without citations
    And summaries are generated from deterministic templates without an LLM
    And readiness reports the AI capability as offline
    And no outbound LLM request is made

  Scenario: The offline guard blocks an accidental outbound call
    Given OFFLINE=1
    When a component attempts an external HTTP request
    Then the request is blocked
    And the blocked attempt is logged without request content
    And the flow continues with the deterministic fallback
