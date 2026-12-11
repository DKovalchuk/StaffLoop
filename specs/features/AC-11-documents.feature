Feature: AC-11 Documents

  Scenario: Documents are generated for all template families with a version and hash
    Given an accepted offer and an active employee
    When offer, employment contract, order, and employment certificate documents are generated
    Then each document stores its template family, locale, and template version
    And each document stores the SHA-256 of its bytes
    And the generated files are immutable
    And no PDF is produced in Tier 0

  Scenario: Documents are generated in the requested locale
    Given a Romanian locale request
    When the offer letter and employment contract are generated
    Then the Romanian template version is used
    And the legal terms match the Romanian glossary
    And no English or Russian fallback text appears

  Scenario: The employee dossier ZIP contains a verifiable manifest
    Given an employee with generated documents and audit entries
    When the dossier ZIP is exported
    Then the archive contains metadata.json, documents/*.docx, and audit.csv
    And metadata.json lists every document with its template version and SHA-256
    And the archive checksum is recorded

  Scenario: Pontaj and borderou exports use stable columns and pay codes
    Given an employee with absences in 2026-03
    When the pontaj and borderou exports are generated
    Then the pontaj grid uses the stable monthly columns
    And the borderou lists leave days by type with pay codes
    And the column order is stable across exports

  Scenario: A new template version does not mutate old documents
    Given a document generated with template version 1
    When template version 2 is published and a new document is generated
    Then the old document keeps version 1 and its original hash
    And the new document uses version 2
