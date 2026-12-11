Feature: AC-15 Effective-dated policy

  Scenario: A 2026 request uses the 2026 policy version
    Given leave_approval@1 is effective from 2026-01-01 with 28 calendar days
    When an annual leave request is evaluated on 2026-06-01
    Then the decision trace records leave_approval@1
    And the entitlement is 28 calendar days

  Scenario: A future 2028 fixture changes the entitlement to 22 working days without code changes
    Given leave_approval@2 is a test fixture effective from 2028-01-01 with 22 working days
    When the entitlement is evaluated with the virtual clock on 2028-02-01
    Then the entitlement is 22 working days
    And the decision trace records leave_approval@2
    And no source code change is required
    And the fixture is marked as a draft reform, not current law in 2026

  Scenario: A future policy version is not used before its effective date
    Given leave_approval@2 is effective from 2028-01-01
    When the policy is evaluated on 2027-12-31
    Then the earlier version is selected
    And the 2028 entitlement is not applied

  Scenario: Effective dates are evaluated in Europe/Chisinau
    Given leave_approval@2 is effective at 2028-01-01T00:00 Europe/Chisinau
    When the policy is evaluated just before and at the effective instant
    Then the earlier version is selected before the instant
    And the new version is selected at the instant

  Scenario: Recorded decisions keep their policy version
    Given a decision recorded under leave_approval@1
    And leave_approval@2 is effective at replay time
    When the recorded decision is replayed
    Then the replay uses leave_approval@1
    And the newer version does not change the recorded outcome

  Scenario: A policy version applies before its exclusive effective_to date
    Given a test policy version effective from 2028-01-01 and effective_to 2029-01-01
    When the policy is evaluated on 2028-12-31
    Then the test policy version is selected

  Scenario: A policy version does not apply at its exclusive effective_to date
    Given a test policy version effective from 2028-01-01 and effective_to 2029-01-01
    When the policy is evaluated on 2029-01-01
    Then the test policy version is not selected
    And no policy version is selected for that date
    And the request is rejected with the policy-version error
