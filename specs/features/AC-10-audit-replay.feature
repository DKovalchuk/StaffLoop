Feature: AC-10 Audit replay

  Scenario: Replaying a recorded decision reproduces its outcome
    Given a recorded annual leave decision with a decision trace
    And the trace contains the policy version and the facts snapshot
    When the decision is replayed from the trace
    Then the outcome and explanation are identical
    And the replay reads no current mutable request or balance state
    And the audit hash chain verifies

  Scenario: A recorded decision keeps its policy version after a policy change
    Given a decision recorded under policy version leave_approval@1
    And a newer policy version is active at replay time
    When the decision is replayed
    Then the replay uses leave_approval@1
    And the newer version does not change the recorded outcome

  Scenario: Tampering with the audit chain is detected
    Given an audit entry whose payload or previous hash has been modified
    When the audit chain is verified
    Then verification fails
    And the first broken entry is reported
