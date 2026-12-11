Feature: AC-01 Hire end-to-end

  Scenario: A candidate is hired after accepting an offer
    Given an approved requisition for a Backend Developer position in the Technology org unit
    And a candidate in the interview stage with a CV profile where every claim cites a source document
    And three interview slots proposed by the availability engine
    And two blind scorecards submitted for the candidate
    And an offer with start date 2026-02-02 and a probation period of 3 months
    When the candidate accepts the offer through the one-time acceptance token
    Then one employee record is created with status active
    And an employment contract exists with the accepted start date and a probation clause
    And a work schedule is assigned and annual leave accrual starts on the first working day
    And onboarding lifecycle tasks are created with status pending
    And the employee appears in the company calendar on the start date
    And a decision trace and an audit entry record the hire
    And a replayed acceptance with the same idempotency key creates no second employee

  Scenario: Interview summaries expose dissent after both blind scorecards
    Given a candidate in the interview stage
    And the first interviewer has submitted a scorecard recommending hire
    And the second interviewer has not submitted a scorecard
    When the second interviewer submits a scorecard recommending reject
    Then the interview summary shows both recommendations and the dissent
    And neither interviewer could see the other scorecard before both were submitted
    And the hiring decision remains with a human
    And no candidate is rejected automatically by the pipeline
