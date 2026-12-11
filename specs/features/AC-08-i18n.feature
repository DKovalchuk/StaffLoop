Feature: AC-08 Internationalization

  Scenario: Plurals render correctly in ru, ro, and en
    Given the catalogs contain plural forms for employee and leave day
    When the UI renders counts 1, 2, 5, 19, 20, and 101 in each locale
    Then each count uses the Babel plural category for its locale
    And the rendered forms match the approved plural fixtures
    And no ru or ro key falls back to English

  Scenario: Dates and numbers follow the locale without changing the API contract
    Given the locale is ro
    When a leave date and a day count are formatted for the UI
    Then the date uses the Romanian locale format
    And the day count uses the Romanian number format
    And the API response for the same date remains ISO 8601
    And the calendar week starts on Monday

  Scenario: A missing translation falls back to English and fails the lint
    Given a ru catalog that is missing a user-facing key
    When the page is rendered
    Then the English value is used
    And the i18n lint reports the missing key and exits non-zero

  Scenario: Legal glossary terms are exact
    Given the glossary contains the Romanian term for employment contract
    When a Romanian page or document renders that concept
    Then the exact glossary term is used
    And no synonym or mixed-language variant is emitted
