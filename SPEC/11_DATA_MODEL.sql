-- StaffLoop canonical data model
-- Revision: 2.2 (2026-12-13) — one-time payroll export download tokens (T21a).
-- Target: PostgreSQL 16
-- Owner: W2 (Phase 0), W3 (Phase 1). This file is normative: SPEC/02_DOMAIN.yaml maps every entity to a table here.
-- Conventions: UUID primary keys, timestamptz instants, date for date-only values, numeric for
-- money and days, version integer for optimistic locking, created_at/updated_at on mutable tables.
-- Business policy lives in the domain; the database enforces structure, FK integrity and
-- append-only guarantees. Configurable vocabularies use lookup tables + reference_labels.
-- Apply with a role that can create tables, indexes, functions and triggers.

-- ---------------------------------------------------------------------------
-- Identity & Access
-- ---------------------------------------------------------------------------


CREATE TABLE locales (
    code text PRIMARY KEY,
    bcp47 text NOT NULL,
    is_default boolean NOT NULL DEFAULT false,
    fallback_code text REFERENCES locales (code) ON DELETE RESTRICT,
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true,
    CONSTRAINT ck_locales_code CHECK (code ~ '^[a-z]{2}(-[A-Z]{2})?$'),
    CONSTRAINT ck_locales_bcp47 CHECK (bcp47 <> '')
);
COMMENT ON TABLE locales IS 'UI and reference-data locales; formatting tags stay in the application.';

CREATE TABLE auth_providers (
    code text PRIMARY KEY,
    kind text NOT NULL,
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true,
    CONSTRAINT ck_auth_providers_code CHECK (code ~ '^[a-z][a-z0-9_]*$')
);
COMMENT ON TABLE auth_providers IS 'local | oidc | saml | ldap; corporate passwords are never stored.';

CREATE TABLE reference_namespaces (
    code text PRIMARY KEY,
    is_extensible boolean NOT NULL DEFAULT false,
    description text,
    CONSTRAINT ck_reference_namespaces_code CHECK (code ~ '^[a-z][a-z0-9_]*$')
);
COMMENT ON TABLE reference_namespaces IS 'Label namespaces; extensible=false means code owns the item list.';

CREATE TABLE reference_labels (
    namespace_code text NOT NULL REFERENCES reference_namespaces (code) ON DELETE RESTRICT,
    item_code text NOT NULL,
    locale_code text NOT NULL REFERENCES locales (code) ON DELETE RESTRICT,
    label text NOT NULL,
    description text,
    PRIMARY KEY (namespace_code, item_code, locale_code),
    CONSTRAINT ck_reference_labels_item CHECK (item_code <> ''),
    CONSTRAINT ck_reference_labels_label CHECK (label <> '')
);
CREATE INDEX ix_reference_labels_locale ON reference_labels (locale_code, namespace_code);
COMMENT ON TABLE reference_labels IS 'Translated labels for dictionary items and code-defined vocabularies.';

CREATE TABLE organizations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code text NOT NULL,
    name text NOT NULL,
    legal_name text NOT NULL,
    country_code text NOT NULL,
    timezone text NOT NULL DEFAULT 'Europe/Chisinau',
    default_locale text NOT NULL DEFAULT 'ru' REFERENCES locales (code) ON DELETE RESTRICT,
    idno text,
    fiscal_code text GENERATED ALWAYS AS (idno) STORED,
    address text,
    bank_name text,
    bank_iban text,
    base_currency text NOT NULL DEFAULT 'MDL',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_organizations_code UNIQUE (code),
    CONSTRAINT ck_organizations_idno CHECK (idno IS NULL OR idno ~ '^[0-9]{13}$'),
    CONSTRAINT ck_organizations_bank_iban CHECK (bank_iban IS NULL OR bank_iban ~ '^[A-Z]{2}[0-9]{2}[A-Z0-9]{10,30}$'),
    CONSTRAINT ck_organizations_country_code CHECK (country_code ~ '^[A-Z]{2}$'),
    
    CONSTRAINT ck_organizations_currency CHECK (base_currency ~ '^[A-Z]{3}$')
);
COMMENT ON TABLE organizations IS 'Tenant root. Tier-0 is single tenant but every business row stays tenant scoped.';
COMMENT ON COLUMN organizations.idno IS 'Moldovan organization identifier (IDNO), 13 digits in the demo seed. IDNP is the personal identifier and stays on people.national_id.';
COMMENT ON COLUMN organizations.fiscal_code IS 'Generated alias of idno so the DOCX field map org.fiscal_code and dossier manifests read one value.';
COMMENT ON COLUMN organizations.bank_iban IS 'Bank account for the CIM; synthetic and format-valid in the demo seed.';

CREATE TABLE org_units (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    parent_id uuid REFERENCES org_units (id) ON DELETE RESTRICT,
    code text NOT NULL,
    name text NOT NULL,
    unit_type text NOT NULL,
    path text NOT NULL,
    manager_employee_id uuid,
    cost_center text,
    headcount_target integer,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_org_units_code UNIQUE (organization_id, code),
    CONSTRAINT uq_org_units_path UNIQUE (organization_id, path),
    
    CONSTRAINT ck_org_units_path CHECK (path ~ '^/[-0-9a-f]+(/[-0-9a-f]+)*/$'),
    CONSTRAINT ck_org_units_not_own_parent CHECK (parent_id IS NULL OR parent_id <> id),
    CONSTRAINT ck_org_units_headcount CHECK (headcount_target IS NULL OR headcount_target >= 0)
);
CREATE INDEX ix_org_units_organization ON org_units (organization_id);
CREATE INDEX ix_org_units_parent ON org_units (parent_id);
CREATE INDEX ix_org_units_path_prefix ON org_units (path text_pattern_ops);
COMMENT ON TABLE org_units IS 'Organization tree. path is a slash delimited UUID chain used for subtree ABAC.';
COMMENT ON COLUMN org_units.manager_employee_id IS 'Optional denormalized pointer; resolved after employees are loaded.';

CREATE TABLE work_schedules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    code text NOT NULL,
    name text NOT NULL,
    kind text NOT NULL,
    timezone text NOT NULL DEFAULT 'Europe/Chisinau',
    weekly_hours numeric(5, 2) NOT NULL,
    workdays jsonb,
    daily_hours numeric(4, 2),
    break_minutes integer NOT NULL DEFAULT 0,
    fte numeric(5, 2) NOT NULL DEFAULT 1.00,
    rotation_cycle_days integer,
    rotation_on_days integer,
    rotation_anchor_date date,
    is_active boolean NOT NULL DEFAULT true,
    effective_from date NOT NULL,
    effective_to date,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_work_schedules_code UNIQUE (organization_id, code),
    
    CONSTRAINT ck_work_schedules_weekly_hours CHECK (weekly_hours >= 0),
    
    CONSTRAINT ck_work_schedules_break CHECK (break_minutes >= 0),
    
    
    CONSTRAINT ck_work_schedules_dates CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE INDEX ix_work_schedules_org ON work_schedules (organization_id, is_active);
COMMENT ON TABLE work_schedules IS 'Weekly, rotation 2/2 and hourly patterns; SPEC/14_AVAILABILITY.md owns the algorithms.';

CREATE TABLE positions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    org_unit_id uuid NOT NULL REFERENCES org_units (id) ON DELETE RESTRICT,
    code text NOT NULL,
    title text NOT NULL,
    role_family text NOT NULL,
    fte numeric(5, 2) NOT NULL DEFAULT 1.00,
    is_manager boolean NOT NULL DEFAULT false,
    default_schedule_id uuid REFERENCES work_schedules (id) ON DELETE SET NULL,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_positions_code UNIQUE (organization_id, code)
);
CREATE INDEX ix_positions_org_unit ON positions (org_unit_id);
CREATE INDEX ix_positions_schedule ON positions (default_schedule_id);
COMMENT ON TABLE positions IS 'Budgeted position; employees fill positions and carry the schedule.';

CREATE TABLE people (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    first_name text NOT NULL,
    last_name text NOT NULL,
    middle_name text,
    birth_date date,
    email text,
    phone text,
    national_id text,
    address text,
    locale text NOT NULL DEFAULT 'ru' REFERENCES locales (code) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT ck_people_email CHECK (email ~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$')
);
CREATE UNIQUE INDEX uq_people_org_email_lower ON people (organization_id, lower(email))
    WHERE email IS NOT NULL;
CREATE INDEX ix_people_org ON people (organization_id);
COMMENT ON TABLE people IS 'Natural person. Seed rows are synthetic; never insert real personal data.';
COMMENT ON COLUMN people.national_id IS 'Synthetic identifier in demo data; excluded from logs and exports.';

CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    person_id uuid NOT NULL REFERENCES people (id) ON DELETE RESTRICT,
    status text NOT NULL DEFAULT 'active',
    preferred_locale text REFERENCES locales (code) ON DELETE RESTRICT,
    is_demo boolean NOT NULL DEFAULT false,
    is_active boolean GENERATED ALWAYS AS (status = 'active') STORED,
    last_login_at timestamptz,
    deactivated_at timestamptz,
    deactivation_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_users_person UNIQUE (person_id)
);
CREATE INDEX ix_users_org_status ON users (organization_id, status);
COMMENT ON TABLE users IS 'Login account. Contact data lives on people; roles live in user_role_assignments.';
COMMENT ON COLUMN users.status IS 'invited | active | suspended | disabled; validated by the domain, not by a CHECK.';

CREATE TABLE auth_identities (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    provider text NOT NULL REFERENCES auth_providers (code) ON DELETE RESTRICT,
    issuer text NOT NULL,
    subject text NOT NULL,
    email_at_provider text,
    email_verified boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz,
    CONSTRAINT uq_auth_identities_subject UNIQUE (provider, issuer, subject),
    CONSTRAINT uq_auth_identities_user_provider UNIQUE (user_id, provider, issuer),
    CONSTRAINT ck_auth_identities_subject CHECK (subject <> '')
);
CREATE UNIQUE INDEX uq_auth_identities_local_email
    ON auth_identities (organization_id, lower(email_at_provider))
    WHERE provider = 'local' AND email_at_provider IS NOT NULL;
CREATE INDEX ix_auth_identities_user ON auth_identities (user_id);
COMMENT ON TABLE auth_identities IS 'One row per external or local identity; subject is the stable provider key.';

CREATE TABLE local_credentials (
    user_id uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    password_hash text NOT NULL,
    password_algo text NOT NULL DEFAULT 'argon2id',
    password_updated_at timestamptz NOT NULL DEFAULT now(),
    must_change boolean NOT NULL DEFAULT false,
    failed_attempts integer NOT NULL DEFAULT 0,
    locked_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_local_credentials_hash CHECK (password_hash <> ''),
    CONSTRAINT ck_local_credentials_failures CHECK (failed_attempts >= 0)
);
COMMENT ON TABLE local_credentials IS 'Argon2id PHC string (salt and parameters embedded); no separate salt column.';

CREATE TABLE user_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash text NOT NULL,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    csrf_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    idle_expires_at timestamptz NOT NULL,
    absolute_expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    ip_address inet,
    user_agent text,
    CONSTRAINT uq_user_sessions_token UNIQUE (token_hash),
    CONSTRAINT ck_user_sessions_token CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_user_sessions_csrf CHECK (csrf_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_user_sessions_expiry CHECK (
        idle_expires_at > created_at AND absolute_expires_at > created_at
    )
);
CREATE INDEX ix_user_sessions_active ON user_sessions (user_id) WHERE revoked_at IS NULL;
COMMENT ON TABLE user_sessions IS 'Server-side sessions; only the SHA-256 of the cookie token is stored.';

CREATE TABLE permissions (
    code text PRIMARY KEY,
    resource text NOT NULL,
    action text NOT NULL,
    is_system boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_permissions_code CHECK (code ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    CONSTRAINT ck_permissions_resource CHECK (resource <> '')
);
CREATE INDEX ix_permissions_resource_action ON permissions (resource, action);
COMMENT ON TABLE permissions IS 'Code-seeded capability catalogue; roles map to it, code enforces it.';

CREATE TABLE roles (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    code text NOT NULL,
    scope_kind text NOT NULL DEFAULT 'self',
    rank integer NOT NULL DEFAULT 0,
    is_system boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_roles_code UNIQUE (organization_id, code),
    CONSTRAINT ck_roles_code CHECK (code ~ '^[a-z][a-z0-9_]*$')
);
CREATE INDEX ix_roles_system ON roles (organization_id, is_system);
COMMENT ON TABLE roles IS 'Configurable role; system roles are protected from deletion.';

CREATE TABLE role_permissions (
    role_id uuid NOT NULL REFERENCES roles (id) ON DELETE CASCADE,
    permission_code text NOT NULL REFERENCES permissions (code) ON DELETE RESTRICT,
    PRIMARY KEY (role_id, permission_code)
);
CREATE INDEX ix_role_permissions_permission ON role_permissions (permission_code);

CREATE TABLE user_role_assignments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    role_id uuid NOT NULL REFERENCES roles (id) ON DELETE CASCADE,
    scope_type text NOT NULL DEFAULT 'self',
    scope_id uuid,
    valid_from timestamptz NOT NULL DEFAULT now(),
    valid_to timestamptz,
    granted_by_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT ck_user_role_assignments_window CHECK (valid_to IS NULL OR valid_to > valid_from),
    CONSTRAINT ck_user_role_assignments_scope CHECK (scope_type <> 'org_unit' OR scope_id IS NOT NULL)
);
CREATE INDEX ix_user_role_assignments_active ON user_role_assignments (user_id)
    WHERE valid_to IS NULL;
CREATE INDEX ix_user_role_assignments_role ON user_role_assignments (role_id);
COMMENT ON TABLE user_role_assignments IS 'Scoped, time-bounded role assignment; scope belongs to the assignment.';

CREATE TABLE employees (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    person_id uuid NOT NULL REFERENCES people (id) ON DELETE RESTRICT,
    employee_no text NOT NULL,
    org_unit_id uuid NOT NULL REFERENCES org_units (id) ON DELETE RESTRICT,
    position_id uuid REFERENCES positions (id) ON DELETE SET NULL,
    manager_employee_id uuid REFERENCES employees (id) ON DELETE SET NULL,
    status text NOT NULL,
    hire_date date NOT NULL,
    probation_start_date date,
    probation_end_date date,
    termination_date date,
    termination_reason text,
    fte numeric(5, 2) NOT NULL DEFAULT 1.00,
    schedule_id uuid NOT NULL REFERENCES work_schedules (id) ON DELETE RESTRICT,
    current_contract_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_employees_no UNIQUE (organization_id, employee_no),
    
    
    
    CONSTRAINT ck_employees_not_own_manager CHECK (manager_employee_id IS NULL OR manager_employee_id <> id),
    
    CONSTRAINT ck_employees_hire_termination CHECK (termination_date IS NULL OR termination_date >= hire_date),
    CONSTRAINT ck_employees_probation_order CHECK (
        probation_end_date IS NULL OR probation_start_date IS NULL OR probation_end_date >= probation_start_date
    )
);
CREATE INDEX ix_employees_org_unit ON employees (org_unit_id, status);
CREATE INDEX ix_employees_manager ON employees (manager_employee_id);
CREATE INDEX ix_employees_status ON employees (organization_id, status);
CREATE INDEX ix_employees_hire_date ON employees (hire_date);
CREATE INDEX ix_employees_termination_date ON employees (termination_date);
CREATE INDEX ix_employees_person ON employees (person_id);
COMMENT ON TABLE employees IS 'Employment lifecycle aggregate. Status follows the canonical employee state machine.';

CREATE TABLE employment_contracts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE RESTRICT,
    contract_no text NOT NULL,
    contract_type text NOT NULL DEFAULT 'cim',
    term_type text NOT NULL,
    start_date date NOT NULL,
    end_date date,
    probation_applies boolean NOT NULL DEFAULT false,
    probation_months numeric(3, 1),
    probation_end_date date,
    weekly_hours numeric(5, 2) NOT NULL,
    fte numeric(5, 2) NOT NULL DEFAULT 1.00,
    gross_salary numeric(12, 2) NOT NULL,
    currency text NOT NULL DEFAULT 'MDL',
    signed_at timestamptz,
    effective_from date NOT NULL,
    effective_to date,
    terminated_at date,
    termination_reason text,
    is_current boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_employment_contracts_no UNIQUE (organization_id, contract_no),
    
    
    
    
    CONSTRAINT ck_employment_contracts_dates CHECK (end_date IS NULL OR end_date > start_date),
    
    
    CONSTRAINT ck_employment_contracts_hours CHECK (weekly_hours >= 0),
    CONSTRAINT ck_employment_contracts_salary CHECK (gross_salary >= 0),
    CONSTRAINT ck_employment_contracts_currency CHECK (currency ~ '^[A-Z]{3}$'),
    CONSTRAINT ck_employment_contracts_effective CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE UNIQUE INDEX uq_employment_contracts_current ON employment_contracts (employee_id) WHERE is_current;
CREATE INDEX ix_employment_contracts_employee ON employment_contracts (employee_id, start_date DESC);
COMMENT ON TABLE employment_contracts IS 'CIM only. Service contracts are civil contracts and out of scope (brief section 2).';
COMMENT ON COLUMN employment_contracts.probation_end_date IS 'Art. 60: probation at most 6 months; validated by the domain and policy.';

CREATE TABLE delegation_scopes (
    code text PRIMARY KEY,
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE delegation_reasons (
    code text PRIMARY KEY,
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE delegation_rules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    delegator_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    delegate_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    scope text NOT NULL REFERENCES delegation_scopes (code) ON DELETE RESTRICT,
    reason_code text NOT NULL REFERENCES delegation_reasons (code) ON DELETE RESTRICT,
    reason text,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    revoked_at timestamptz,
    created_by_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    
    
    CONSTRAINT ck_delegation_rules_distinct CHECK (delegator_user_id <> delegate_user_id),
    CONSTRAINT ck_delegation_rules_window CHECK (ends_at > starts_at)
);
CREATE INDEX ix_delegation_rules_delegator ON delegation_rules (delegator_user_id, is_active);
CREATE INDEX ix_delegation_rules_delegate ON delegation_rules (delegate_user_id, is_active);
COMMENT ON TABLE delegation_rules IS 'Time bounded delegation of authority; the demo delegates HR rights to the director during maternity leave.';

-- ---------------------------------------------------------------------------
-- People & Contracts reference data
-- ---------------------------------------------------------------------------

CREATE TABLE holiday_calendars (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    country_code text NOT NULL,
    year integer NOT NULL,
    name text NOT NULL,
    timezone text NOT NULL DEFAULT 'Europe/Chisinau',
    days jsonb NOT NULL DEFAULT '[]'::jsonb,
    computed_easter_date date,
    transfers jsonb NOT NULL DEFAULT '[]'::jsonb,
    calendar_version text NOT NULL,
    source_config text NOT NULL,
    is_partial boolean NOT NULL DEFAULT false,
    verified_on date,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_holiday_calendars_scope UNIQUE (organization_id, country_code, year),
    CONSTRAINT ck_holiday_calendars_country CHECK (country_code ~ '^[A-Z]{2}$'),
    CONSTRAINT ck_holiday_calendars_year CHECK (year BETWEEN 2000 AND 2100)
);
COMMENT ON TABLE holiday_calendars IS 'Non working days per country and year. Authoritative content comes from config/calendars/*.yaml (W1).';

CREATE TABLE absence_types (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    code text NOT NULL,
    unit text NOT NULL,
    requires_approval boolean NOT NULL DEFAULT true,
    requires_documents boolean NOT NULL DEFAULT false,
    document_kind text,
    document_gate boolean NOT NULL DEFAULT false,
    coverage_alert boolean NOT NULL DEFAULT false,
    paid boolean NOT NULL DEFAULT true,
    statutory boolean NOT NULL DEFAULT true,
    policy_only boolean NOT NULL DEFAULT false,
    max_days_per_year numeric(8, 2),
    max_days_per_request numeric(8, 2),
    min_split_part_days numeric(8, 2),
    payment_config jsonb,
    variants jsonb,
    legal_basis text,
    source_ref text,
    verify boolean NOT NULL DEFAULT false,
    pending_reform boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_absence_types_code UNIQUE (organization_id, code),
    
    
    
    
    
    CONSTRAINT ck_absence_types_non_negative CHECK (
        (max_days_per_year IS NULL OR max_days_per_year >= 0)
        AND (max_days_per_request IS NULL OR max_days_per_request >= 0)
        AND (min_split_part_days IS NULL OR min_split_part_days >= 0)
    )
);
CREATE INDEX ix_absence_types_org ON absence_types (organization_id, is_active);
COMMENT ON TABLE absence_types IS 'Seven canonical types. time_off is policy only and is never presented as statutory (brief section 2).';
COMMENT ON COLUMN absence_types.verify IS 'True when the legal value is not locked by the brief and must be confirmed by W1.';

CREATE TABLE accrual_rules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    absence_type_id uuid NOT NULL REFERENCES absence_types (id) ON DELETE RESTRICT,
    code text NOT NULL,
    method text NOT NULL,
    days_per_year numeric(8, 2) NOT NULL,
    waiting_period_months integer NOT NULL DEFAULT 0,
    prorate_by_fte boolean NOT NULL DEFAULT false,
    effective_from date NOT NULL,
    effective_to date,
    legal_basis text,
    source_ref text,
    verify boolean NOT NULL DEFAULT false,
    pending_reform boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_accrual_rules_code UNIQUE (organization_id, code),
    
    CONSTRAINT ck_accrual_rules_days CHECK (days_per_year > 0),
    CONSTRAINT ck_accrual_rules_waiting CHECK (waiting_period_months >= 0),
    CONSTRAINT ck_accrual_rules_dates CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE INDEX ix_accrual_rules_type ON accrual_rules (absence_type_id, effective_from DESC);
COMMENT ON TABLE accrual_rules IS 'Effective dated accrual configuration. The 2028 reform is a data row, not a code path.';

CREATE TABLE leave_balances (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE CASCADE,
    absence_type_id uuid NOT NULL REFERENCES absence_types (id) ON DELETE RESTRICT,
    period_year integer NOT NULL,
    unit text NOT NULL,
    entitlement_days numeric(8, 2) NOT NULL DEFAULT 0,
    carried_over_days numeric(8, 2) NOT NULL DEFAULT 0,
    used_days numeric(8, 2) NOT NULL DEFAULT 0,
    pending_days numeric(8, 2) NOT NULL DEFAULT 0,
    adjustment_days numeric(12, 2) NOT NULL DEFAULT 0,
    expires_at date,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_leave_balances_scope UNIQUE (employee_id, absence_type_id, period_year),
    
    CONSTRAINT ck_leave_balances_year CHECK (period_year BETWEEN 2000 AND 2100),
    CONSTRAINT ck_leave_balances_non_negative CHECK (
        entitlement_days >= 0 AND carried_over_days >= 0 AND used_days >= 0 AND pending_days >= 0
    )
);
CREATE INDEX ix_leave_balances_employee ON leave_balances (employee_id, period_year);
COMMENT ON TABLE leave_balances IS 'Annual calendar-day balances. used_days = materialized or completed; pending_days = submitted, pending or approved not started.';

CREATE TABLE coverage_requirements (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    org_unit_id uuid NOT NULL REFERENCES org_units (id) ON DELETE CASCADE,
    code text NOT NULL,
    name text NOT NULL,
    scope text NOT NULL,
    applies_to_role text,
    minimum_staff integer NOT NULL DEFAULT 0,
    minimum_fte numeric(5, 2) NOT NULL DEFAULT 0,
    max_concurrent_absence integer,
    applies_on text NOT NULL DEFAULT 'working_days',
    days_of_week jsonb,
    includes_holidays boolean NOT NULL DEFAULT false,
    severity text NOT NULL,
    is_active boolean NOT NULL DEFAULT true,
    effective_from date NOT NULL,
    effective_to date,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_coverage_requirements_code UNIQUE (organization_id, code),
    
    
    CONSTRAINT ck_coverage_requirements_staff CHECK (minimum_staff >= 0 AND minimum_fte >= 0),
    CONSTRAINT ck_coverage_requirements_concurrent CHECK (
        max_concurrent_absence IS NULL OR max_concurrent_absence >= 0
    ),
    
    CONSTRAINT ck_coverage_requirements_dates CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE INDEX ix_coverage_requirements_unit ON coverage_requirements (org_unit_id, is_active);
COMMENT ON TABLE coverage_requirements IS 'Minimum staffing per unit and role. hard blocks approval; soft raises an alert.';

COMMENT ON COLUMN coverage_requirements.applies_on IS
    'working_days (Mon-Fri by default) or all_days; SPEC/14_AVAILABILITY.md section 7.';
COMMENT ON COLUMN coverage_requirements.days_of_week IS
    'Optional ISO weekday override (1=Mon .. 7=Sun); empty derives from applies_on.';
COMMENT ON COLUMN coverage_requirements.includes_holidays IS
    'True when the requirement also covers public holidays; default false.';

CREATE TABLE blackout_periods (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    org_unit_id uuid REFERENCES org_units (id) ON DELETE CASCADE,
    code text NOT NULL,
    name text NOT NULL,
    starts_on date NOT NULL,
    ends_on date NOT NULL,
    reason text NOT NULL,
    affects_absence_types jsonb NOT NULL DEFAULT '[]'::jsonb,
    blocks_auto_approval boolean NOT NULL DEFAULT true,
    allows_exceptions boolean NOT NULL DEFAULT true,
    created_by_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_blackout_periods_code UNIQUE (organization_id, code),
    CONSTRAINT ck_blackout_periods_dates CHECK (ends_on >= starts_on)
);
CREATE INDEX ix_blackout_periods_window ON blackout_periods (starts_on, ends_on);
COMMENT ON TABLE blackout_periods IS 'Operational freeze windows. org_unit_id NULL means organization wide.';

-- ---------------------------------------------------------------------------
-- Approval policy
-- ---------------------------------------------------------------------------

CREATE TABLE approval_policies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    code text NOT NULL,
    name text NOT NULL,
    domain text NOT NULL,
    version_no integer NOT NULL,
    effective_from date NOT NULL,
    effective_to date,
    published_at timestamptz,
    superseded_at timestamptz,
    legal_basis text,
    source_ref text,
    verify boolean NOT NULL DEFAULT false,
    pending_reform boolean NOT NULL DEFAULT false,
    description text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_approval_policies_version UNIQUE (organization_id, code, version_no),
    
    CONSTRAINT ck_approval_policies_version_no CHECK (version_no > 0),
    CONSTRAINT ck_approval_policies_dates CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE INDEX ix_approval_policies_lookup ON approval_policies (organization_id, domain, effective_from DESC);
COMMENT ON TABLE approval_policies IS 'Effective dated, versioned policy headers. Published versions are immutable; changes create a new version.';

CREATE TABLE policy_rules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    approval_policy_id uuid NOT NULL REFERENCES approval_policies (id) ON DELETE CASCADE,
    code text NOT NULL,
    priority integer NOT NULL,
    condition jsonb NOT NULL,
    outcome text NOT NULL,
    reason_code text NOT NULL,
    explanation_key text NOT NULL,
    stop_processing boolean NOT NULL DEFAULT true,
    is_fallback boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_policy_rules_code UNIQUE (approval_policy_id, code),
    CONSTRAINT uq_policy_rules_priority UNIQUE (approval_policy_id, priority),
    CONSTRAINT ck_policy_rules_priority CHECK (priority >= 0),
    CONSTRAINT ck_policy_rules_reason CHECK (reason_code <> '')
);
CREATE UNIQUE INDEX uq_policy_rules_one_fallback ON policy_rules (approval_policy_id) WHERE is_fallback;
CREATE INDEX ix_policy_rules_policy ON policy_rules (approval_policy_id, priority);
COMMENT ON TABLE policy_rules IS 'Rules in a typed condition AST (all/any/not plus comparisons). No eval is ever used (SPEC/15_POLICY_ENGINE.md).';

CREATE TABLE notice_rules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    code text NOT NULL,
    effect text NOT NULL,
    position_kind text,
    notice_days integer NOT NULL DEFAULT 0,
    notice_unit text NOT NULL DEFAULT 'calendar_days',
    withdrawal_days integer,
    legal_basis text,
    source_ref text,
    verify boolean NOT NULL DEFAULT false,
    effective_from date NOT NULL,
    effective_to date,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_notice_rules_code UNIQUE (organization_id, code),
    
    
    CONSTRAINT ck_notice_rules_days CHECK (notice_days >= 0 AND (withdrawal_days IS NULL OR withdrawal_days >= 0)),
    
    CONSTRAINT ck_notice_rules_dates CHECK (effective_to IS NULL OR effective_to > effective_from)
);
COMMENT ON TABLE notice_rules IS 'Art. 85 notice periods and the 7 calendar-day withdrawal window; art. 63(2) for probation failure.';

CREATE TABLE compensation_rules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    code text NOT NULL,
    method text NOT NULL,
    absence_type_id uuid REFERENCES absence_types (id) ON DELETE RESTRICT,
    rate_basis text NOT NULL,
    multiplier numeric(6, 3) NOT NULL DEFAULT 1.000,
    includes_allowances boolean NOT NULL DEFAULT false,
    legal_basis text,
    source_ref text,
    verify boolean NOT NULL DEFAULT false,
    effective_from date NOT NULL,
    effective_to date,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_compensation_rules_code UNIQUE (organization_id, code),
    
    
    CONSTRAINT ck_compensation_rules_multiplier CHECK (multiplier >= 0),
    
    
    CONSTRAINT ck_compensation_rules_dates CHECK (effective_to IS NULL OR effective_to > effective_from)
);
COMMENT ON TABLE compensation_rules IS 'Art. 119 unused leave compensation and art. 63(2) no severance on probation failure.';

-- ---------------------------------------------------------------------------
-- Absences: requests, approvals, absences, traces
-- ---------------------------------------------------------------------------

CREATE TABLE requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    request_no text NOT NULL,
    request_type text NOT NULL,
    absence_type_id uuid REFERENCES absence_types (id) ON DELETE RESTRICT,
    subject_employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE RESTRICT,
    requested_by_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    created_by_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    org_unit_id uuid NOT NULL REFERENCES org_units (id) ON DELETE RESTRICT,
    starts_on date,
    ends_on date,
    unit text,
    days_count numeric(8, 2),
    hours_count numeric(8, 2),
    status text NOT NULL,
    policy_id uuid REFERENCES approval_policies (id) ON DELETE RESTRICT,
    policy_version integer,
    current_approver_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    submitted_at timestamptz,
    decided_at timestamptz,
    materialized_at timestamptz,
    closed_at timestamptz,
    cancelled_at timestamptz,
    vetoed_at timestamptz,
    veto_until timestamptz,
    reason text,
    decision_note text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_requests_no UNIQUE (organization_id, request_no),
    
    
    
    CONSTRAINT ck_requests_dates CHECK (ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on),
    
    CONSTRAINT ck_requests_non_negative CHECK (
        (days_count IS NULL OR days_count >= 0) AND (hours_count IS NULL OR hours_count >= 0)
    ),
    CONSTRAINT ck_requests_policy_pair CHECK (policy_id IS NULL OR policy_version IS NOT NULL),
    CONSTRAINT ck_requests_policy_version CHECK (policy_version IS NULL OR policy_version > 0)
);
CREATE INDEX ix_requests_status ON requests (organization_id, status);
CREATE INDEX ix_requests_subject ON requests (subject_employee_id, status);
CREATE INDEX ix_requests_approver ON requests (current_approver_user_id, status);
CREATE INDEX ix_requests_window ON requests (organization_id, starts_on, ends_on);
CREATE INDEX ix_requests_created ON requests (organization_id, created_at DESC);
CREATE INDEX ix_requests_pending_approver ON requests (current_approver_user_id)
    WHERE status IN ('pending_manager', 'pending_director');
COMMENT ON TABLE requests IS 'Workflow aggregate for absences and resignations. Terminal statuses are immutable.';

CREATE TABLE approvals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id uuid NOT NULL REFERENCES requests (id) ON DELETE CASCADE,
    step_no integer NOT NULL,
    approver_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    delegated_from_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    is_fallback boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'pending',
    decided_at timestamptz,
    comment text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_approvals_step UNIQUE (request_id, step_no),
    
    CONSTRAINT ck_approvals_step CHECK (step_no > 0),
    CONSTRAINT ck_approvals_decided CHECK (status = 'pending' OR decided_at IS NOT NULL)
);
CREATE INDEX ix_approvals_approver ON approvals (approver_user_id, status);
CREATE INDEX ix_approvals_request ON approvals (request_id);
COMMENT ON TABLE approvals IS 'One row per approval step. acting under delegation or fallback records delegated_from_user_id.';

CREATE TABLE absences (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE RESTRICT,
    absence_type_id uuid NOT NULL REFERENCES absence_types (id) ON DELETE RESTRICT,
    request_id uuid REFERENCES requests (id) ON DELETE SET NULL,
    status text NOT NULL,
    starts_on date NOT NULL,
    ends_on date NOT NULL,
    unit text NOT NULL,
    days_count numeric(8, 2) NOT NULL DEFAULT 0,
    working_days_count numeric(8, 2) NOT NULL DEFAULT 0,
    hours_count numeric(8, 2) NOT NULL DEFAULT 0,
    document_id uuid,
    pay_split jsonb,
    coverage_snapshot jsonb,
    coverage_alert boolean NOT NULL DEFAULT false,
    recorded_by_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    recorded_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    
    
    CONSTRAINT ck_absences_dates CHECK (ends_on >= starts_on),
    CONSTRAINT ck_absences_non_negative CHECK (
        days_count >= 0 AND working_days_count >= 0 AND hours_count >= 0
    )
);
CREATE INDEX ix_absences_employee_dates ON absences (employee_id, starts_on, ends_on);
CREATE INDEX ix_absences_status_dates ON absences (status, starts_on, ends_on);
CREATE INDEX ix_absences_type ON absences (organization_id, absence_type_id, starts_on);
CREATE INDEX ix_absences_request ON absences (request_id);
COMMENT ON TABLE absences IS 'Materialized absence. Overlap prevention for planned and active rows is a domain invariant, not a DB exclusion constraint.';
COMMENT ON COLUMN absences.working_days_count IS 'Informational working-day count; annual leave is charged in calendar days.';

CREATE TABLE decision_traces (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    request_id uuid NOT NULL REFERENCES requests (id) ON DELETE CASCADE,
    policy_id uuid NOT NULL REFERENCES approval_policies (id) ON DELETE RESTRICT,
    policy_version integer NOT NULL,
    policy_effective_from date NOT NULL,
    evaluator_version text NOT NULL DEFAULT 'policy-engine/1.0.0',
    evaluated_at timestamptz NOT NULL DEFAULT now(),
    actor_user_id uuid REFERENCES users (id) ON DELETE RESTRICT,
    correlation_id uuid,
    facts_snapshot jsonb NOT NULL,
    facts_hash text NOT NULL,
    rules_evaluated jsonb NOT NULL DEFAULT '[]'::jsonb,
    matched_rule_id text NOT NULL,
    outcome text NOT NULL,
    request_status_after text NOT NULL,
    reason_code text NOT NULL,
    required_role text,
    approver_selector text,
    alternatives jsonb,
    error jsonb,
    veto jsonb,
    duration_ms integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_decision_traces_policy_version CHECK (policy_version > 0),
    
    
    CONSTRAINT ck_decision_traces_facts_hash CHECK (facts_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_decision_traces_rule CHECK (matched_rule_id <> ''),
    CONSTRAINT ck_decision_traces_reason CHECK (reason_code <> ''),
    CONSTRAINT ck_decision_traces_duration CHECK (duration_ms IS NULL OR duration_ms >= 0)
);
CREATE INDEX ix_decision_traces_request ON decision_traces (request_id, evaluated_at DESC);
CREATE INDEX ix_decision_traces_policy ON decision_traces (policy_id, policy_version);
CREATE INDEX ix_decision_traces_rule ON decision_traces (matched_rule_id);
COMMENT ON TABLE decision_traces IS 'Append only evaluation evidence: policy version plus facts snapshot reproduce the outcome (AC-10).';
COMMENT ON COLUMN decision_traces.facts_hash IS 'SHA-256 over the canonical JSON of facts_snapshot; stable across re-evaluation of the same snapshot.';
COMMENT ON COLUMN decision_traces.matched_rule_id IS 'Rule id from policy_rules.code, for example annual_auto or conflict_coverage.';

-- ---------------------------------------------------------------------------
-- Hiring
-- ---------------------------------------------------------------------------

CREATE TABLE requisitions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    org_unit_id uuid NOT NULL REFERENCES org_units (id) ON DELETE RESTRICT,
    position_id uuid REFERENCES positions (id) ON DELETE SET NULL,
    code text NOT NULL,
    title text NOT NULL,
    headcount integer NOT NULL DEFAULT 1,
    term_type text NOT NULL,
    fte numeric(5, 2) NOT NULL DEFAULT 1.00,
    salary_min numeric(12, 2) NOT NULL,
    salary_max numeric(12, 2) NOT NULL,
    currency text NOT NULL DEFAULT 'MDL',
    reason text NOT NULL,
    target_start_date date NOT NULL,
    hiring_manager_employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE RESTRICT,
    requested_by_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    approved_by_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    opened_at timestamptz,
    closed_at timestamptz,
    filled_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_requisitions_code UNIQUE (organization_id, code),
    CONSTRAINT ck_requisitions_headcount CHECK (headcount > 0),
    
    CONSTRAINT ck_requisitions_fte CHECK (fte > 0 AND fte <= 1.5),
    CONSTRAINT ck_requisitions_salary CHECK (salary_min >= 0 AND salary_max >= salary_min),
    CONSTRAINT ck_requisitions_currency CHECK (currency ~ '^[A-Z]{3}$'),
    
    CONSTRAINT ck_requisitions_window CHECK (closed_at IS NULL OR opened_at IS NULL OR closed_at >= opened_at),
    CONSTRAINT ck_requisitions_filled CHECK (filled_at IS NULL OR closed_at IS NOT NULL)
);
CREATE INDEX ix_requisitions_unit ON requisitions (org_unit_id, opened_at DESC);
CREATE INDEX ix_requisitions_open ON requisitions (organization_id) WHERE closed_at IS NULL;
COMMENT ON TABLE requisitions IS 'Approved hiring demand. A draft has no opened_at.';

CREATE TABLE candidates (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    requisition_id uuid NOT NULL REFERENCES requisitions (id) ON DELETE CASCADE,
    person_id uuid REFERENCES people (id) ON DELETE SET NULL,
    first_name text NOT NULL,
    last_name text NOT NULL,
    email text NOT NULL,
    phone text,
    source text,
    status text NOT NULL,
    cv_document_id uuid,
    cv_parsed jsonb,
    applied_at timestamptz NOT NULL,
    rejected_at timestamptz,
    rejection_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    
    CONSTRAINT ck_candidates_email CHECK (email ~* '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'),
    CONSTRAINT ck_candidates_rejected CHECK (status <> 'rejected' OR rejected_at IS NOT NULL)
);
CREATE INDEX ix_candidates_requisition ON candidates (requisition_id, status);
CREATE INDEX ix_candidates_status ON candidates (organization_id, status);
CREATE INDEX ix_candidates_applied ON candidates (applied_at DESC);
COMMENT ON TABLE candidates IS 'Candidate profile. cv_parsed stores field values with citations into the CV document.';

CREATE TABLE interviews (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    candidate_id uuid NOT NULL REFERENCES candidates (id) ON DELETE CASCADE,
    requisition_id uuid NOT NULL REFERENCES requisitions (id) ON DELETE RESTRICT,
    round integer NOT NULL DEFAULT 1,
    scheduled_at timestamptz,
    duration_minutes integer NOT NULL DEFAULT 60,
    mode text NOT NULL DEFAULT 'video',
    interviewer_employee_ids uuid[] NOT NULL,
    proposed_slots jsonb,
    completed_at timestamptz,
    cancelled_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT ck_interviews_round CHECK (round > 0),
    CONSTRAINT ck_interviews_duration CHECK (duration_minutes > 0),
    
    CONSTRAINT ck_interviews_interviewers CHECK (cardinality(interviewer_employee_ids) >= 1),
    CONSTRAINT ck_interviews_outcome CHECK (NOT (completed_at IS NOT NULL AND cancelled_at IS NOT NULL))
);
CREATE INDEX ix_interviews_candidate ON interviews (candidate_id, round);
CREATE INDEX ix_interviews_scheduled ON interviews (scheduled_at);
CREATE INDEX ix_interviews_interviewers ON interviews USING gin (interviewer_employee_ids);
COMMENT ON TABLE interviews IS 'Interview with three ranked proposed slots. proposed_slots is a JSON array of slot objects.';

CREATE TABLE scorecards (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    interview_id uuid NOT NULL REFERENCES interviews (id) ON DELETE CASCADE,
    interviewer_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    interviewer_employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE RESTRICT,
    is_blind boolean NOT NULL DEFAULT true,
    recommendation text,
    ratings jsonb,
    strengths text,
    concerns text,
    summary text,
    content_hash text,
    submitted_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_scorecards_interviewer UNIQUE (interview_id, interviewer_user_id),
    
    CONSTRAINT ck_scorecards_submitted CHECK (
        (submitted_at IS NULL AND recommendation IS NULL) OR (submitted_at IS NOT NULL AND recommendation IS NOT NULL)
    ),
    CONSTRAINT ck_scorecards_hash CHECK (content_hash IS NULL OR content_hash ~ '^[0-9a-f]{64}$')
);
COMMENT ON TABLE scorecards IS 'Blind scorecards. Blind rows are hidden from the other interviewer until both are submitted.';

CREATE TABLE offers (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    candidate_id uuid NOT NULL REFERENCES candidates (id) ON DELETE RESTRICT,
    requisition_id uuid NOT NULL REFERENCES requisitions (id) ON DELETE RESTRICT,
    offer_no text NOT NULL,
    status text NOT NULL DEFAULT 'draft',
    position_id uuid REFERENCES positions (id) ON DELETE SET NULL,
    org_unit_id uuid NOT NULL REFERENCES org_units (id) ON DELETE RESTRICT,
    work_schedule_id uuid NOT NULL REFERENCES work_schedules (id) ON DELETE RESTRICT,
    term_type text NOT NULL,
    fte numeric(5, 2) NOT NULL DEFAULT 1.00,
    salary_amount numeric(12, 2) NOT NULL,
    currency text NOT NULL DEFAULT 'MDL',
    start_date date NOT NULL,
    end_date date,
    probation_end_date date,
    expires_at timestamptz NOT NULL,
    sent_at timestamptz,
    responded_at timestamptz,
    acceptance_token_hash text,
    token_expires_at timestamptz,
    document_id uuid,
    created_by_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_offers_no UNIQUE (organization_id, offer_no),
    
    
    CONSTRAINT ck_offers_fte CHECK (fte > 0 AND fte <= 1.5),
    CONSTRAINT ck_offers_salary CHECK (salary_amount >= 0),
    CONSTRAINT ck_offers_currency CHECK (currency ~ '^[A-Z]{3}$'),
    CONSTRAINT ck_offers_expiry CHECK (expires_at > created_at),
    CONSTRAINT ck_offers_responded CHECK (status NOT IN ('accepted', 'declined') OR responded_at IS NOT NULL),
    CONSTRAINT ck_offers_token_hash CHECK (acceptance_token_hash IS NULL OR acceptance_token_hash ~ '^[0-9a-f]{64}$')
);
CREATE INDEX ix_offers_candidate ON offers (candidate_id, status);
CREATE INDEX ix_offers_status ON offers (organization_id, status);
COMMENT ON TABLE offers IS 'Offer with a hashed single use acceptance token. Plaintext token is never stored.';

-- ---------------------------------------------------------------------------
-- Offboarding and lifecycle
-- ---------------------------------------------------------------------------

CREATE TABLE offboarding_cases (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE RESTRICT,
    case_no text NOT NULL,
    status text NOT NULL DEFAULT 'initiated',
    reason text NOT NULL,
    initiated_at timestamptz NOT NULL,
    notice_start_date date,
    last_working_day date,
    termination_date date,
    notice_days integer,
    notice_basis text,
    resignation_received_on date,
    withdrawal_deadline date,
    withdrawal_received_on date,
    unused_leave_days numeric(8, 2),
    compensation_amount numeric(12, 2),
    currency text,
    settled_at timestamptz,
    terminated_at timestamptz,
    archived_at timestamptz,
    cancelled_at timestamptz,
    initiated_by_user_id uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    approved_by_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_offboarding_cases_no UNIQUE (organization_id, case_no),
    
    
    
    CONSTRAINT ck_offboarding_cases_window CHECK (
        last_working_day IS NULL OR notice_start_date IS NULL OR last_working_day >= notice_start_date
    )
);
CREATE INDEX ix_offboarding_cases_employee ON offboarding_cases (employee_id);
CREATE INDEX ix_offboarding_cases_status ON offboarding_cases (organization_id, status);
CREATE INDEX ix_offboarding_cases_last_day ON offboarding_cases (last_working_day);
COMMENT ON TABLE offboarding_cases IS 'Resignation, mutual, fixed term end, probation failure and dismissal cases; a resignation withdrawn inside art. 85''s seven-day window is cancelled.';

CREATE TABLE lifecycle_tasks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    employee_id uuid REFERENCES employees (id) ON DELETE SET NULL,
    offboarding_case_id uuid REFERENCES offboarding_cases (id) ON DELETE CASCADE,
    task_type text NOT NULL,
    title text NOT NULL,
    description text,
    assigned_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    status text NOT NULL DEFAULT 'pending',
    due_at timestamptz,
    completed_at timestamptz,
    completed_by_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    sequence integer NOT NULL DEFAULT 0,
    blocked_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    
    
    CONSTRAINT ck_lifecycle_tasks_parent CHECK (employee_id IS NOT NULL OR offboarding_case_id IS NOT NULL),
    CONSTRAINT ck_lifecycle_tasks_sequence CHECK (sequence >= 0)
);
CREATE INDEX ix_lifecycle_tasks_case ON lifecycle_tasks (offboarding_case_id, status);
CREATE INDEX ix_lifecycle_tasks_employee ON lifecycle_tasks (employee_id, status);
CREATE INDEX ix_lifecycle_tasks_assignee ON lifecycle_tasks (assigned_user_id, status);
CREATE INDEX ix_lifecycle_tasks_due ON lifecycle_tasks (due_at);
COMMENT ON TABLE lifecycle_tasks IS 'Onboarding and offboarding checklist items, including access revocation on the last working day.';

-- ---------------------------------------------------------------------------
-- Documents and notifications
-- ---------------------------------------------------------------------------

CREATE TABLE document_families (
    code text PRIMARY KEY,
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE document_order_types (
    code text PRIMARY KEY,
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE document_templates (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    family text NOT NULL REFERENCES document_families (code) ON DELETE RESTRICT,
    locale text NOT NULL REFERENCES locales (code) ON DELETE RESTRICT,
    template_version integer NOT NULL,
    storage_key text NOT NULL,
    file_name text NOT NULL,
    sha256 text NOT NULL,
    fields jsonb NOT NULL DEFAULT '{}'::jsonb,
    is_active boolean NOT NULL DEFAULT true,
    published_at timestamptz,
    retired_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_document_templates_version UNIQUE (organization_id, family, locale, template_version),
    
    
    CONSTRAINT ck_document_templates_version CHECK (template_version > 0),
    CONSTRAINT ck_document_templates_sha CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_document_templates_retired CHECK (retired_at IS NULL OR is_active = false)
);
CREATE UNIQUE INDEX uq_document_templates_active ON document_templates (organization_id, family, locale) WHERE is_active;
COMMENT ON TABLE document_templates IS 'Four families times three locales, versioned. Exactly one active version per family and locale.';

CREATE TABLE documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    family text NOT NULL,
    order_type text REFERENCES document_order_types (code) ON DELETE RESTRICT,
    locale text NOT NULL,
    template_id uuid NOT NULL REFERENCES document_templates (id) ON DELETE RESTRICT,
    template_version integer NOT NULL,
    template_sha256 text NOT NULL,
    status text NOT NULL DEFAULT 'draft',
    doc_number text,
    issued_on date,
    employee_id uuid REFERENCES employees (id) ON DELETE SET NULL,
    candidate_id uuid REFERENCES candidates (id) ON DELETE SET NULL,
    offer_id uuid REFERENCES offers (id) ON DELETE SET NULL,
    request_id uuid REFERENCES requests (id) ON DELETE SET NULL,
    offboarding_case_id uuid REFERENCES offboarding_cases (id) ON DELETE SET NULL,
    file_name text,
    storage_key text,
    mime_type text NOT NULL DEFAULT 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    size_bytes integer,
    sha256 text,
    generated_at timestamptz,
    voided_at timestamptz,
    voided_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    
    
    
    
    CONSTRAINT ck_documents_template_version CHECK (template_version > 0),
    CONSTRAINT ck_documents_template_sha CHECK (template_sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_documents_sha CHECK (sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_documents_size CHECK (size_bytes IS NULL OR size_bytes >= 0),
    CONSTRAINT ck_documents_subject CHECK (
        employee_id IS NOT NULL OR candidate_id IS NOT NULL OR offer_id IS NOT NULL
        OR request_id IS NOT NULL OR offboarding_case_id IS NOT NULL
    )
);
CREATE UNIQUE INDEX uq_documents_no ON documents (organization_id, doc_number) WHERE doc_number IS NOT NULL;
CREATE INDEX ix_documents_family ON documents (organization_id, family, locale);
CREATE INDEX ix_documents_employee ON documents (employee_id);
CREATE INDEX ix_documents_request ON documents (request_id);
CREATE INDEX ix_documents_sha ON documents (sha256);
COMMENT ON TABLE documents IS 'Generated DOCX artifacts. Immutable after generation; corrections create a new document and void the old one.';

CREATE TABLE notifications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    recipient_user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    channel text NOT NULL,
    template_key text NOT NULL,
    subject text,
    body text,
    locale text NOT NULL DEFAULT 'ru',
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    related_entity_type text,
    related_entity_id uuid,
    queued_at timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz,
    read_at timestamptz,
    failed_at timestamptz,
    failure_count integer NOT NULL DEFAULT 0,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    
    
    CONSTRAINT ck_notifications_failures CHECK (failure_count >= 0),
    CONSTRAINT ck_notifications_read CHECK (read_at IS NULL OR sent_at IS NOT NULL),
    CONSTRAINT ck_notifications_failed CHECK (failed_at IS NULL OR last_error IS NOT NULL)
);
CREATE INDEX ix_notifications_recipient ON notifications (recipient_user_id, read_at);
CREATE INDEX ix_notifications_unread ON notifications (recipient_user_id, created_at DESC)
    INCLUDE (related_entity_type, related_entity_id) WHERE read_at IS NULL;
CREATE INDEX ix_notifications_related ON notifications (related_entity_type, related_entity_id);
CREATE INDEX ix_notifications_queued ON notifications (queued_at) WHERE sent_at IS NULL AND failed_at IS NULL;
COMMENT ON TABLE notifications IS 'Notification record. Delivery state is expressed by timestamps; retries are driven by outbox_events.';

-- ---------------------------------------------------------------------------
-- Platform: events, audit, exports, agent access, demo control
-- ---------------------------------------------------------------------------

CREATE TABLE events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    event_type text NOT NULL,
    aggregate_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    actor_user_id uuid REFERENCES users (id) ON DELETE RESTRICT,
    actor_type text NOT NULL DEFAULT 'system',
    occurred_at timestamptz NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    correlation_id uuid,
    causation_id uuid,
    CONSTRAINT ck_events_actor_type CHECK (actor_type IN ('user', 'agent', 'system')),
    CONSTRAINT ck_events_type CHECK (event_type ~ '^[a-z_]+\.[a-z_]+$')
);
CREATE INDEX ix_events_aggregate ON events (aggregate_type, aggregate_id, occurred_at DESC);
CREATE INDEX ix_events_type ON events (event_type, occurred_at DESC);
CREATE INDEX ix_events_occurred ON events (occurred_at DESC);
COMMENT ON TABLE events IS 'Append only domain event log. The authoritative business write is the aggregate row, not the event.';

CREATE TABLE audit_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    chain_seq bigint NOT NULL GENERATED BY DEFAULT AS IDENTITY,
    actor_user_id uuid REFERENCES users (id) ON DELETE RESTRICT,
    actor_type text NOT NULL DEFAULT 'system',
    actor_role text,
    on_behalf_of_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    delegation_id uuid REFERENCES delegation_rules (id) ON DELETE SET NULL,
    agent_token_id uuid,
    action text NOT NULL,
    entity_type text NOT NULL,
    entity_id uuid,
    before_state jsonb,
    after_state jsonb,
    outcome text NOT NULL DEFAULT 'success',
    error_code text,
    hash_payload jsonb NOT NULL,
    prev_hash text NOT NULL,
    entry_hash text NOT NULL,
    hash_algo text NOT NULL DEFAULT 'sha256',
    request_id text,
    correlation_id uuid,
    trace_id text,
    ip_address inet,
    user_agent text,
    occurred_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_audit_logs_chain_seq UNIQUE (chain_seq),
    CONSTRAINT ck_audit_logs_actor_type CHECK (actor_type IN ('user', 'agent', 'system')),
    CONSTRAINT ck_audit_logs_prev_hash CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_audit_logs_entry_hash CHECK (entry_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_audit_logs_hash_algo CHECK (hash_algo = 'sha256'),
    CONSTRAINT ck_audit_logs_entity_type CHECK (entity_type <> ''),
    CONSTRAINT ck_audit_logs_outcome CHECK (outcome IN ('success', 'denied', 'error'))
);
CREATE INDEX ix_audit_logs_org_time ON audit_logs (organization_id, occurred_at DESC);
CREATE INDEX ix_audit_logs_entity ON audit_logs (entity_type, entity_id, chain_seq DESC);
CREATE INDEX ix_audit_logs_trace ON audit_logs (trace_id) WHERE trace_id IS NOT NULL;
CREATE INDEX ix_audit_logs_correlation ON audit_logs (correlation_id) WHERE correlation_id IS NOT NULL;
CREATE INDEX ix_audit_logs_actor ON audit_logs (actor_user_id, occurred_at DESC);
CREATE INDEX ix_audit_logs_delegation ON audit_logs (delegation_id) WHERE delegation_id IS NOT NULL;
CREATE INDEX ix_audit_logs_outcome ON audit_logs (outcome, occurred_at DESC);
COMMENT ON TABLE audit_logs IS 'Immutable hash chained audit trail. Updates and deletes are rejected by trigger.';
COMMENT ON COLUMN audit_logs.hash_payload IS 'Canonical JSON canonicalized with sorted keys and compact separators; entry_hash = sha256(prev_hash || canonical_json(hash_payload)).';

CREATE TABLE export_kinds (
    code text PRIMARY KEY,
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE pay_codes (
    code text PRIMARY KEY,
    description text,
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE payroll_export_rows (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    employee_id uuid NOT NULL REFERENCES employees (id) ON DELETE RESTRICT,
    absence_id uuid REFERENCES absences (id) ON DELETE SET NULL,
    export_kind text NOT NULL REFERENCES export_kinds (code) ON DELETE RESTRICT,
    period_month date NOT NULL,
    pay_code text NOT NULL REFERENCES pay_codes (code) ON DELETE RESTRICT,
    absence_type_code text,
    days numeric(8, 2) NOT NULL DEFAULT 0,
    hours numeric(8, 2) NOT NULL DEFAULT 0,
    amount numeric(12, 2),
    currency text,
    description text,
    export_batch_id uuid,
    generated_at timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_payroll_export_rows_scope UNIQUE NULLS NOT DISTINCT (
        employee_id, absence_id, export_kind, period_month, pay_code
    ),
    
    CONSTRAINT ck_payroll_export_rows_month CHECK (period_month = date_trunc('month', period_month::timestamp)::date),
    CONSTRAINT ck_payroll_export_rows_days CHECK (days >= 0 AND hours >= 0),
    CONSTRAINT ck_payroll_export_rows_amount CHECK (amount IS NULL OR amount >= 0),
    CONSTRAINT ck_payroll_export_rows_currency CHECK (currency IS NULL OR currency ~ '^[A-Z]{3}$')
);
CREATE INDEX ix_payroll_export_rows_period ON payroll_export_rows (organization_id, export_kind, period_month);
CREATE INDEX ix_payroll_export_rows_batch ON payroll_export_rows (export_batch_id);
COMMENT ON TABLE payroll_export_rows IS 'Pontaj and borderou rows. Pay code vocabulary is owned by SPEC/16_DOCUMENTS.md (W5).';

CREATE TABLE agent_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    name text NOT NULL,
    token_prefix text NOT NULL,
    token_hash text NOT NULL,
    scopes text[] NOT NULL,
    status text NOT NULL DEFAULT 'active',
    expires_at timestamptz NOT NULL,
    last_used_at timestamptz,
    revoked_at timestamptz,
    revoked_by_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_agent_tokens_hash UNIQUE (token_hash),
    
    CONSTRAINT ck_agent_tokens_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_tokens_scopes CHECK (
        cardinality(scopes) >= 1
        AND scopes <@ ARRAY['employee', 'manager', 'director', 'hr', 'interviewer',
                            'candidate_token', 'accountant', 'task_owner']::text[]
    ),
    CONSTRAINT ck_agent_tokens_expiry CHECK (expires_at > created_at)
);
CREATE INDEX ix_agent_tokens_user ON agent_tokens (user_id, status);
CREATE INDEX ix_agent_tokens_expiry ON agent_tokens (expires_at);
COMMENT ON TABLE agent_tokens IS 'Scoped agent credentials stored as sha256 hashes only. Offboarding revokes them on the last working day.';

CREATE TABLE agent_confirm_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    agent_token_id uuid REFERENCES agent_tokens (id) ON DELETE CASCADE,
    offer_token_hash text,
    tool text NOT NULL,
    subject_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    token_hash text NOT NULL,
    arguments_hash text NOT NULL,
    preview_hash text NOT NULL,
    facts_hash text,
    correlation_id uuid,
    consumed_at timestamptz,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_agent_confirm_tokens_hash UNIQUE (token_hash),
    CONSTRAINT ck_agent_confirm_tokens_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_args CHECK (arguments_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_preview CHECK (preview_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_facts CHECK (facts_hash IS NULL OR facts_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_offer CHECK (offer_token_hash IS NULL OR offer_token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_principal CHECK (
        agent_token_id IS NOT NULL OR offer_token_hash IS NOT NULL
    ),
    CONSTRAINT ck_agent_confirm_tokens_expiry CHECK (expires_at > created_at)
);
CREATE INDEX ix_agent_confirm_tokens_expiry ON agent_confirm_tokens (expires_at);
CREATE INDEX ix_agent_confirm_tokens_token ON agent_confirm_tokens (agent_token_id, consumed_at);
COMMENT ON TABLE agent_confirm_tokens IS 'Single-use two-phase confirmation tokens. Only sha256(token) is stored; TTL 600 seconds.';

CREATE TABLE export_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    agent_token_id uuid REFERENCES agent_tokens (id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    period_month date NOT NULL,
    export_kind text NOT NULL REFERENCES export_kinds (code),
    token_hash text NOT NULL,
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_export_tokens_hash UNIQUE (token_hash),
    CONSTRAINT ck_export_tokens_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_export_tokens_period CHECK (
        period_month = date_trunc('month', period_month::timestamp)::date
    ),
    CONSTRAINT ck_export_tokens_expiry CHECK (expires_at > created_at)
);
CREATE INDEX ix_export_tokens_expiry ON export_tokens (expires_at);
CREATE INDEX ix_export_tokens_token ON export_tokens (user_id, consumed_at);
COMMENT ON TABLE export_tokens IS 'One-time payroll download tokens. Only sha256(token) is stored; TTL 300 seconds.';

CREATE TABLE demo_state (
    id uuid PRIMARY KEY DEFAULT '26000000-0000-4000-8000-000000000001'::uuid,
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    timezone text NOT NULL DEFAULT 'Europe/Chisinau',
    clock_instant timestamptz NOT NULL,
    clock_frozen boolean NOT NULL DEFAULT true,
    seed_version text NOT NULL,
    anchor jsonb NOT NULL DEFAULT '{}'::jsonb,
    ledger_seq bigint NOT NULL DEFAULT 0,
    reset_count integer NOT NULL DEFAULT 0,
    last_reset_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT ck_demo_state_singleton CHECK (id = '26000000-0000-4000-8000-000000000001'::uuid),
    CONSTRAINT ck_demo_state_ledger CHECK (ledger_seq >= 0),
    CONSTRAINT ck_demo_state_resets CHECK (reset_count >= 0)
);
COMMENT ON TABLE demo_state IS 'Singleton demo control row: frozen clock, seed version and the AC-06 anchor facts.';

CREATE TABLE idempotency_keys (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    principal_type text NOT NULL,
    principal_id uuid,
    method text NOT NULL,
    path text NOT NULL,
    idempotency_key text NOT NULL,
    request_hash text NOT NULL,
    state text NOT NULL DEFAULT 'in_progress',
    response_status integer,
    response_body jsonb,
    resource_id uuid,
    locked_until timestamptz,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_idempotency_keys_scope UNIQUE NULLS NOT DISTINCT (
        principal_type, principal_id, idempotency_key
    ),
    
    
    
    CONSTRAINT ck_idempotency_keys_hash CHECK (request_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_idempotency_keys_completed CHECK (
        state <> 'completed' OR (response_status IS NOT NULL AND response_body IS NOT NULL)
    ),
    CONSTRAINT ck_idempotency_keys_expiry CHECK (expires_at > created_at)
);
CREATE INDEX ix_idempotency_keys_expiry ON idempotency_keys (expires_at);
CREATE INDEX ix_idempotency_keys_state ON idempotency_keys (state, locked_until);
COMMENT ON TABLE idempotency_keys IS 'Exactly-once mutation guard: replay on same hash, HTTP 409 on different payload. TTL 24 hours.';

CREATE TABLE outbox_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    event_id uuid UNIQUE REFERENCES events (id) ON DELETE RESTRICT,
    aggregate_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    event_type text NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    headers jsonb NOT NULL DEFAULT '{}'::jsonb,
    status text NOT NULL DEFAULT 'pending',
    available_at timestamptz NOT NULL DEFAULT now(),
    attempts integer NOT NULL DEFAULT 0,
    max_attempts integer NOT NULL DEFAULT 5,
    locked_by text,
    locked_at timestamptz,
    last_error text,
    published_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT ck_outbox_events_status CHECK (
        status IN ('pending', 'processing', 'published', 'failed', 'dead')
    ),
    CONSTRAINT ck_outbox_events_attempts CHECK (attempts >= 0 AND max_attempts > 0 AND attempts <= max_attempts),
    CONSTRAINT ck_outbox_events_dead CHECK (status <> 'dead' OR last_error IS NOT NULL),
    CONSTRAINT ck_outbox_events_published CHECK (status <> 'published' OR published_at IS NOT NULL)
);
CREATE INDEX ix_outbox_events_due ON outbox_events (status, available_at)
    WHERE status IN ('pending', 'failed', 'processing');
CREATE INDEX ix_outbox_events_aggregate ON outbox_events (aggregate_type, aggregate_id);
COMMENT ON TABLE outbox_events IS 'Transactional outbox. Claimed with FOR UPDATE SKIP LOCKED; dead letters after max_attempts.';

CREATE TABLE dead_letter_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    outbox_event_id uuid NOT NULL UNIQUE REFERENCES outbox_events (id) ON DELETE RESTRICT,
    event_type text NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_code text NOT NULL,
    error_message text NOT NULL,
    attempts integer NOT NULL,
    failed_at timestamptz NOT NULL DEFAULT now(),
    requeued_at timestamptz,
    requeued_by_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT ck_dead_letter_events_attempts CHECK (attempts >= 1),
    CONSTRAINT ck_dead_letter_events_error CHECK (error_message <> '')
);
CREATE INDEX ix_dead_letter_events_failed ON dead_letter_events (failed_at DESC);
CREATE INDEX ix_dead_letter_events_type ON dead_letter_events (event_type);
COMMENT ON TABLE dead_letter_events IS 'Terminal outbox failures kept with payload for inspection and replay.';


-- ---------------------------------------------------------------------------
-- Query-driven indexes (ADR-0014, T02 schema v2)
-- ---------------------------------------------------------------------------

CREATE UNIQUE INDEX uq_holiday_calendars_year
    ON holiday_calendars (organization_id, country_code, year);
CREATE INDEX ix_employees_org_unit_active
    ON employees (organization_id, org_unit_id) WHERE status IN ('active', 'on_leave');
CREATE INDEX ix_employees_position ON employees (position_id);
CREATE INDEX ix_employees_schedule ON employees (schedule_id);
CREATE INDEX ix_employees_current_contract ON employees (current_contract_id);
CREATE INDEX ix_employment_contracts_expiring
    ON employment_contracts (organization_id, end_date)
    WHERE term_type = 'fixed_term' AND end_date IS NOT NULL;
CREATE INDEX ix_delegation_rules_active
    ON delegation_rules (delegate_user_id, starts_at, ends_at)
    WHERE is_active AND revoked_at IS NULL;
CREATE INDEX ix_requests_requester ON requests (requested_by_user_id, created_at DESC);
CREATE INDEX ix_requests_calendar
    ON requests (organization_id, starts_on)
    WHERE status IN ('approved', 'auto_approved', 'materialized');
CREATE INDEX ix_requests_inbox
    ON requests (current_approver_user_id, status, created_at DESC)
    INCLUDE (subject_employee_id, absence_type_id, starts_on, ends_on)
    WHERE status IN ('pending_manager', 'pending_director');
CREATE INDEX ix_absences_calendar
    ON absences (organization_id, starts_on, ends_on)
    WHERE status IN ('planned', 'active');
CREATE INDEX ix_approvals_request_timeline ON approvals (request_id, created_at);
CREATE UNIQUE INDEX uq_offers_token_hash ON offers (acceptance_token_hash)
    WHERE acceptance_token_hash IS NOT NULL;  -- public acceptance lookup; tokens never collide
CREATE UNIQUE INDEX uq_offers_active ON offers (candidate_id) WHERE status IN ('draft', 'sent');
CREATE INDEX ix_offers_expiry ON offers (status, expires_at) WHERE status = 'sent';
CREATE UNIQUE INDEX uq_offboarding_cases_open
    ON offboarding_cases (employee_id) WHERE status NOT IN ('terminated', 'archived');
CREATE INDEX ix_lifecycle_tasks_assignee_due ON lifecycle_tasks (assigned_user_id, status, due_at);
CREATE INDEX ix_documents_employee_created ON documents (employee_id, created_at DESC);
CREATE INDEX ix_events_correlation ON events (correlation_id) WHERE correlation_id IS NOT NULL;
CREATE INDEX ix_outbox_events_due_at
    ON outbox_events (available_at) WHERE status IN ('pending', 'failed');
CREATE INDEX ix_outbox_events_processing
    ON outbox_events (locked_at) WHERE status = 'processing';
CREATE INDEX ix_payroll_export_rows_employee
    ON payroll_export_rows (employee_id, period_month);
CREATE INDEX ix_candidates_email ON candidates (organization_id, lower(email));
CREATE INDEX ix_interviews_org_scheduled ON interviews (organization_id, scheduled_at);
CREATE INDEX ix_positions_org_active ON positions (organization_id, is_active);
CREATE INDEX ix_work_schedules_org_kind ON work_schedules (organization_id, kind, is_active);

-- ---------------------------------------------------------------------------
-- Deferred foreign keys for circular references
-- ---------------------------------------------------------------------------

ALTER TABLE org_units
    ADD CONSTRAINT fk_org_units_manager_employee
    FOREIGN KEY (manager_employee_id) REFERENCES employees (id) ON DELETE SET NULL;

ALTER TABLE employees
    ADD CONSTRAINT fk_employees_current_contract
    FOREIGN KEY (current_contract_id) REFERENCES employment_contracts (id) ON DELETE SET NULL;

ALTER TABLE absences
    ADD CONSTRAINT fk_absences_document
    FOREIGN KEY (document_id) REFERENCES documents (id) ON DELETE SET NULL;

ALTER TABLE candidates
    ADD CONSTRAINT fk_candidates_cv_document
    FOREIGN KEY (cv_document_id) REFERENCES documents (id) ON DELETE SET NULL;

ALTER TABLE offers
    ADD CONSTRAINT fk_offers_document
    FOREIGN KEY (document_id) REFERENCES documents (id) ON DELETE SET NULL;

ALTER TABLE audit_logs
    ADD CONSTRAINT fk_audit_logs_agent_token
    FOREIGN KEY (agent_token_id) REFERENCES agent_tokens (id) ON DELETE RESTRICT;

-- ---------------------------------------------------------------------------
-- Append-only guards
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION staffloop_reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'table % is append-only; % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = '42501';
END;
$$;
COMMENT ON FUNCTION staffloop_reject_mutation() IS 'Rejects UPDATE and DELETE on append-only tables.';

CREATE TRIGGER trg_audit_logs_append_only
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION staffloop_reject_mutation();

CREATE TRIGGER trg_events_append_only
    BEFORE UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION staffloop_reject_mutation();

CREATE TRIGGER trg_decision_traces_append_only
    BEFORE UPDATE OR DELETE ON decision_traces
    FOR EACH ROW EXECUTE FUNCTION staffloop_reject_mutation();
