Feature: AC-13 Holidays and calendar

  Scenario: Annual leave is charged in calendar days including weekends
    Given the 2026 holiday calendar
    And an employee with 28 calendar days of annual leave entitlement
    When annual leave is requested for 2026-03-13 through 2026-03-16
    Then the request consumes four calendar days
    And no holiday is deducted because none falls in the range

  Scenario: Non-working holidays are excluded from the charge
    Given the 2026 holiday calendar
    When annual leave is requested for 2026-04-10 through 2026-04-14
    Then the request consumes three calendar days
    And 2026-04-12 and 2026-04-13 are not charged
    And no holiday is deducted twice

  Scenario: Orthodox Easter dates are computed for 2026
    Given the 2026 holiday calendar
    When the calendar is generated for 2026
    Then Orthodox Easter Sunday is 2026-04-12
    And Easter Monday is 2026-04-13
    And the Monday one week after Easter is 2026-04-20 and is non-working

  Scenario: A range that starts on a holiday does not charge the holiday
    Given the 2026 holiday calendar
    When annual leave is requested for 2026-01-07 through 2026-01-09
    Then the request consumes one calendar day
    And 2026-01-07 and 2026-01-08 are not charged

  Scenario: A configured local hram is not charged as annual leave
    Given a test calendar fixture configures a local hram on a weekday
    When annual leave is requested across that date
    Then the hram date is not charged as annual leave
    And the hram date is treated as a non-working day

  Scenario: A rest-day transfer changes working-day capacity
    Given a test calendar override marks a Saturday as a working day through a rest-day transfer
    When working-day capacity is computed for that week
    Then the transferred Saturday counts as a working day for coverage and payroll
