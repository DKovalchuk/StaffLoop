"""schema v2: auth, RBAC, reference labels, query indexes

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

NEW_TABLES = r"""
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

CREATE TABLE auth_providers (
    code text PRIMARY KEY,
    kind text NOT NULL,
    sort_order integer NOT NULL DEFAULT 0,
    is_active boolean NOT NULL DEFAULT true,
    CONSTRAINT ck_auth_providers_code CHECK (code ~ '^[a-z][a-z0-9_]*$')
);

CREATE TABLE reference_namespaces (
    code text PRIMARY KEY,
    is_extensible boolean NOT NULL DEFAULT false,
    description text,
    CONSTRAINT ck_reference_namespaces_code CHECK (code ~ '^[a-z][a-z0-9_]*$')
);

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

CREATE TABLE permissions (
    code text PRIMARY KEY,
    resource text NOT NULL,
    action text NOT NULL,
    is_system boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_permissions_code CHECK (code ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    CONSTRAINT ck_permissions_resource CHECK (resource <> '')
);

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

CREATE TABLE role_permissions (
    role_id uuid NOT NULL REFERENCES roles (id) ON DELETE CASCADE,
    permission_code text NOT NULL REFERENCES permissions (code) ON DELETE RESTRICT,
    PRIMARY KEY (role_id, permission_code)
);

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

CREATE TABLE agent_token_scopes (
    agent_token_id uuid NOT NULL REFERENCES agent_tokens (id) ON DELETE CASCADE,
    scope_code text NOT NULL,
    PRIMARY KEY (agent_token_id, scope_code),
    CONSTRAINT ck_agent_token_scopes_code CHECK (scope_code <> '')
);
"""

SYSTEM_DATA = """

INSERT INTO locales (code, bcp47, is_default, fallback_code, sort_order) VALUES
    ('ru', 'ru', true, 'en', 10),
    ('ro', 'ro', false, 'en', 20),
    ('en', 'en', false, NULL, 30);

INSERT INTO auth_providers (code, kind, sort_order) VALUES
    ('local', 'local', 10),
    ('oidc', 'external', 20),
    ('saml', 'external', 30),
    ('ldap', 'external', 40);

INSERT INTO reference_namespaces (code, is_extensible, description) VALUES
    ('user_status', false, 'Account status'),
    ('auth_provider', false, 'Authentication provider'),
    ('role', true, 'Role label'),
    ('permission', false, 'Permission label'),
    ('agent_scope', false, 'Agent token scope'),
    ('absence_type', false, 'Statutory or policy absence type'),
    ('absence_unit', false, 'Day/hour unit'),
    ('contract_type', false, 'Employment contract type'),
    ('contract_term_type', false, 'Contract term'),
    ('schedule_kind', false, 'Work schedule pattern'),
    ('org_unit_type', false, 'Organisation unit type'),
    ('position_role_family', true, 'Position role family'),
    ('delegation_scope', false, 'Delegation scope'),
    ('delegation_reason', false, 'Delegation reason'),
    ('document_family', false, 'Document family'),
    ('document_order_type', false, 'Order type'),
    ('export_kind', false, 'Payroll export kind'),
    ('pay_code', true, 'Payroll pay code'),
    ('request_status', false, 'Request status'),
    ('employee_status', false, 'Employee status'),
    ('approval_status', false, 'Approval status'),
    ('absence_status', false, 'Absence status'),
    ('candidate_status', false, 'Candidate status'),
    ('offer_status', false, 'Offer status'),
    ('offboarding_status', false, 'Offboarding status'),
    ('lifecycle_task_status', false, 'Lifecycle task status'),
    ('document_status', false, 'Document status'),
    ('agent_token_status', false, 'Agent token status'),
    ('coverage_scope', false, 'Coverage scope'),
    ('coverage_severity', false, 'Coverage severity'),
    ('policy_domain', false, 'Policy domain'),
    ('policy_outcome', false, 'Policy outcome'),
    ('compensation_method', false, 'Compensation method'),
    ('rate_basis', false, 'Compensation rate basis'),
    ('termination_reason', false, 'Termination reason'),
    ('notice_effect', false, 'Notice effect'),
    ('notice_unit', false, 'Notice unit'),
    ('interview_mode', false, 'Interview mode'),
    ('scorecard_recommendation', false, 'Scorecard recommendation'),
    ('notification_channel', false, 'Notification channel');

INSERT INTO delegation_scopes (code, sort_order) VALUES
    ('all', 10), ('leave', 20), ('sick', 30), ('hiring', 40),
    ('offboarding', 50), ('documents', 60), ('policies', 70);

INSERT INTO delegation_reasons (code, sort_order) VALUES
    ('maternity_leave', 10), ('parental_leave', 20), ('vacation', 30),
    ('sick_leave', 40), ('business_trip', 50), ('other', 90);

INSERT INTO document_families (code, sort_order) VALUES
    ('offer', 10), ('cim', 20), ('ordin', 30), ('adeverinta', 40);

INSERT INTO document_order_types (code, sort_order) VALUES
    ('leave', 10), ('termination', 20), ('maternity', 30), ('other', 90);

INSERT INTO export_kinds (code, sort_order) VALUES ('pontaj', 10), ('borderou', 20);

INSERT INTO pay_codes (code, description) VALUES
    ('ANN', 'Annual leave'),
    ('SICK_ER', 'Sick leave, employer paid'),
    ('SICK_CNAS', 'Sick leave, CNAS paid'),
    ('UNPAID', 'Unpaid leave'),
    ('MAT', 'Maternity leave'),
    ('PAR_PAID', 'Paid parental leave'),
    ('PAR_UNPAID', 'Unpaid parental leave'),
    ('TIMEOFF', 'Policy time off'),
    ('ABS', 'Unexcused absence');

"""

ALTERS = """

ALTER TABLE organizations
    ADD CONSTRAINT fk_organizations_default_locale
    FOREIGN KEY (default_locale) REFERENCES locales (code) ON DELETE RESTRICT;

ALTER TABLE people ALTER COLUMN email DROP NOT NULL;
DROP INDEX IF EXISTS uq_people_org_email_lower;
CREATE UNIQUE INDEX uq_people_org_email_lower ON people (organization_id, lower(email))
    WHERE email IS NOT NULL;
ALTER TABLE people
    ADD CONSTRAINT fk_people_locale
    FOREIGN KEY (locale) REFERENCES locales (code) ON DELETE RESTRICT;

ALTER TABLE absence_types DROP COLUMN IF EXISTS name_key;
ALTER TABLE users ADD COLUMN status text NOT NULL DEFAULT 'active';
ALTER TABLE users ADD COLUMN preferred_locale text;
ALTER TABLE users ADD COLUMN is_demo boolean NOT NULL DEFAULT false;
UPDATE users SET status = CASE WHEN is_active THEN 'active' ELSE 'disabled' END;
ALTER TABLE users DROP COLUMN is_active;
ALTER TABLE users ADD COLUMN is_active boolean GENERATED ALWAYS AS (status = 'active') STORED;
ALTER TABLE users
    ADD CONSTRAINT fk_users_preferred_locale
    FOREIGN KEY (preferred_locale) REFERENCES locales (code) ON DELETE RESTRICT;

-- Backfill identities and roles before dropping the old columns.
INSERT INTO auth_identities
    (organization_id, user_id, provider, issuer, subject, email_at_provider, email_verified)
SELECT organization_id, id, 'local', 'staffloop', id::text, email, true
FROM users
WHERE email IS NOT NULL;

INSERT INTO local_credentials (user_id, password_hash, password_updated_at)
SELECT id, password_hash, now()
FROM users
WHERE password_hash IS NOT NULL;

INSERT INTO roles (organization_id, code, scope_kind, is_system)
SELECT DISTINCT organization_id, role, 'self', true FROM users;

INSERT INTO user_role_assignments (user_id, role_id, scope_type, reason)
SELECT u.id, r.id, 'self', 'migration from users.role'
FROM users u
JOIN roles r ON r.organization_id = u.organization_id AND r.code = u.role;

DROP INDEX IF EXISTS uq_users_org_email_lower;
DROP INDEX IF EXISTS ix_users_role;
ALTER TABLE users DROP COLUMN email;
ALTER TABLE users DROP COLUMN password_hash;
ALTER TABLE users DROP COLUMN role;
CREATE INDEX ix_users_org_status ON users (organization_id, status);

INSERT INTO agent_token_scopes (agent_token_id, scope_code)
SELECT id, unnest(scopes) FROM agent_tokens;
ALTER TABLE agent_tokens DROP COLUMN scopes;

ALTER TABLE delegation_rules
    ADD CONSTRAINT fk_delegation_rules_scope
    FOREIGN KEY (scope) REFERENCES delegation_scopes (code) ON DELETE RESTRICT;
ALTER TABLE delegation_rules
    ADD CONSTRAINT fk_delegation_rules_reason
    FOREIGN KEY (reason_code) REFERENCES delegation_reasons (code) ON DELETE RESTRICT;

ALTER TABLE document_templates
    ADD CONSTRAINT fk_document_templates_family
    FOREIGN KEY (family) REFERENCES document_families (code) ON DELETE RESTRICT;
ALTER TABLE document_templates
    ADD CONSTRAINT fk_document_templates_locale
    FOREIGN KEY (locale) REFERENCES locales (code) ON DELETE RESTRICT;
ALTER TABLE documents
    ADD CONSTRAINT fk_documents_family
    FOREIGN KEY (family) REFERENCES document_families (code) ON DELETE RESTRICT;
ALTER TABLE documents
    ADD CONSTRAINT fk_documents_locale
    FOREIGN KEY (locale) REFERENCES locales (code) ON DELETE RESTRICT;
ALTER TABLE documents
    ADD CONSTRAINT fk_documents_order_type
    FOREIGN KEY (order_type) REFERENCES document_order_types (code) ON DELETE RESTRICT;
ALTER TABLE notifications
    ADD CONSTRAINT fk_notifications_locale
    FOREIGN KEY (locale) REFERENCES locales (code) ON DELETE RESTRICT;

ALTER TABLE payroll_export_rows
    ADD CONSTRAINT fk_payroll_export_rows_kind
    FOREIGN KEY (export_kind) REFERENCES export_kinds (code) ON DELETE RESTRICT;
ALTER TABLE payroll_export_rows
    ADD CONSTRAINT fk_payroll_export_rows_pay_code
    FOREIGN KEY (pay_code) REFERENCES pay_codes (code) ON DELETE RESTRICT;

"""

DROP_CHECKS = """
ALTER TABLE organizations DROP CONSTRAINT IF EXISTS ck_organizations_locale;
ALTER TABLE org_units DROP CONSTRAINT IF EXISTS ck_org_units_unit_type;
ALTER TABLE work_schedules DROP CONSTRAINT IF EXISTS ck_work_schedules_kind;
ALTER TABLE work_schedules DROP CONSTRAINT IF EXISTS ck_work_schedules_fte;
ALTER TABLE work_schedules DROP CONSTRAINT IF EXISTS ck_work_schedules_rotation_required;
ALTER TABLE work_schedules DROP CONSTRAINT IF EXISTS ck_work_schedules_rotation_shape;
ALTER TABLE positions DROP CONSTRAINT IF EXISTS ck_positions_role_family;
ALTER TABLE positions DROP CONSTRAINT IF EXISTS ck_positions_fte;
ALTER TABLE people DROP CONSTRAINT IF EXISTS ck_people_locale;
ALTER TABLE employees DROP CONSTRAINT IF EXISTS ck_employees_status;
ALTER TABLE employees DROP CONSTRAINT IF EXISTS ck_employees_termination_reason;
ALTER TABLE employees DROP CONSTRAINT IF EXISTS ck_employees_fte;
ALTER TABLE employees DROP CONSTRAINT IF EXISTS ck_employees_terminated_dates;
ALTER TABLE employment_contracts DROP CONSTRAINT IF EXISTS ck_employment_contracts_type;
ALTER TABLE employment_contracts DROP CONSTRAINT IF EXISTS ck_employment_contracts_term;
ALTER TABLE employment_contracts DROP CONSTRAINT IF EXISTS ck_employment_contracts_fixed_term;
ALTER TABLE employment_contracts DROP CONSTRAINT IF EXISTS ck_employment_contracts_indefinite;
ALTER TABLE employment_contracts DROP CONSTRAINT IF EXISTS ck_employment_contracts_probation;
ALTER TABLE employment_contracts DROP CONSTRAINT IF EXISTS ck_employment_contracts_fte;
ALTER TABLE delegation_rules DROP CONSTRAINT IF EXISTS ck_delegation_rules_scope;
ALTER TABLE delegation_rules DROP CONSTRAINT IF EXISTS ck_delegation_rules_reason;
ALTER TABLE delegation_rules DROP CONSTRAINT IF EXISTS ck_delegation_rules_revoked;
ALTER TABLE absence_types DROP CONSTRAINT IF EXISTS ck_absence_types_code;
ALTER TABLE absence_types DROP CONSTRAINT IF EXISTS ck_absence_types_unit;
ALTER TABLE absence_types DROP CONSTRAINT IF EXISTS ck_absence_types_policy_only;
ALTER TABLE absence_types DROP CONSTRAINT IF EXISTS ck_absence_types_policy_not_statutory;
ALTER TABLE absence_types DROP CONSTRAINT IF EXISTS ck_absence_types_sick_no_approval;
ALTER TABLE accrual_rules DROP CONSTRAINT IF EXISTS ck_accrual_rules_method;
ALTER TABLE leave_balances DROP CONSTRAINT IF EXISTS ck_leave_balances_unit;
ALTER TABLE leave_balances DROP CONSTRAINT IF EXISTS ck_leave_balances_pool;
ALTER TABLE leave_balances DROP CONSTRAINT IF EXISTS ck_leave_balances_no_overdraw;
ALTER TABLE coverage_requirements DROP CONSTRAINT IF EXISTS ck_coverage_requirements_scope;
ALTER TABLE coverage_requirements DROP CONSTRAINT IF EXISTS ck_coverage_requirements_role;
ALTER TABLE coverage_requirements DROP CONSTRAINT IF EXISTS ck_coverage_requirements_severity;
ALTER TABLE approval_policies DROP CONSTRAINT IF EXISTS ck_approval_policies_domain;
ALTER TABLE policy_rules DROP CONSTRAINT IF EXISTS ck_policy_rules_outcome;
ALTER TABLE notice_rules DROP CONSTRAINT IF EXISTS ck_notice_rules_effect;
ALTER TABLE notice_rules DROP CONSTRAINT IF EXISTS ck_notice_rules_position;
ALTER TABLE notice_rules DROP CONSTRAINT IF EXISTS ck_notice_rules_unit;
ALTER TABLE compensation_rules DROP CONSTRAINT IF EXISTS ck_compensation_rules_method;
ALTER TABLE compensation_rules DROP CONSTRAINT IF EXISTS ck_compensation_rules_basis;
ALTER TABLE compensation_rules DROP CONSTRAINT IF EXISTS ck_compensation_rules_unused;
ALTER TABLE compensation_rules DROP CONSTRAINT IF EXISTS ck_compensation_rules_none;
ALTER TABLE requests DROP CONSTRAINT IF EXISTS ck_requests_type;
ALTER TABLE requests DROP CONSTRAINT IF EXISTS ck_requests_status;
ALTER TABLE requests DROP CONSTRAINT IF EXISTS ck_requests_unit;
ALTER TABLE requests DROP CONSTRAINT IF EXISTS ck_requests_absence_shape;
ALTER TABLE approvals DROP CONSTRAINT IF EXISTS ck_approvals_status;
ALTER TABLE absences DROP CONSTRAINT IF EXISTS ck_absences_status;
ALTER TABLE absences DROP CONSTRAINT IF EXISTS ck_absences_unit;
ALTER TABLE decision_traces DROP CONSTRAINT IF EXISTS ck_decision_traces_outcome;
ALTER TABLE decision_traces DROP CONSTRAINT IF EXISTS ck_decision_traces_status;
ALTER TABLE requisitions DROP CONSTRAINT IF EXISTS ck_requisitions_term;
ALTER TABLE requisitions DROP CONSTRAINT IF EXISTS ck_requisitions_reason;
ALTER TABLE candidates DROP CONSTRAINT IF EXISTS ck_candidates_status;
ALTER TABLE interviews DROP CONSTRAINT IF EXISTS ck_interviews_mode;
ALTER TABLE scorecards DROP CONSTRAINT IF EXISTS ck_scorecards_recommendation;
ALTER TABLE offers DROP CONSTRAINT IF EXISTS ck_offers_status;
ALTER TABLE offers DROP CONSTRAINT IF EXISTS ck_offers_term;
ALTER TABLE offboarding_cases DROP CONSTRAINT IF EXISTS ck_offboarding_cases_status;
ALTER TABLE offboarding_cases DROP CONSTRAINT IF EXISTS ck_offboarding_cases_reason;
ALTER TABLE offboarding_cases DROP CONSTRAINT IF EXISTS ck_offboarding_cases_notice;
ALTER TABLE offboarding_cases DROP CONSTRAINT IF EXISTS ck_offboarding_cases_termination;
ALTER TABLE offboarding_cases DROP CONSTRAINT IF EXISTS ck_offboarding_cases_resignation;
ALTER TABLE offboarding_cases DROP CONSTRAINT IF EXISTS ck_offboarding_cases_archived;
ALTER TABLE lifecycle_tasks DROP CONSTRAINT IF EXISTS ck_lifecycle_tasks_type;
ALTER TABLE lifecycle_tasks DROP CONSTRAINT IF EXISTS ck_lifecycle_tasks_status;
ALTER TABLE lifecycle_tasks DROP CONSTRAINT IF EXISTS ck_lifecycle_tasks_done;
ALTER TABLE lifecycle_tasks DROP CONSTRAINT IF EXISTS ck_lifecycle_tasks_blocked;
ALTER TABLE document_templates DROP CONSTRAINT IF EXISTS ck_document_templates_family;
ALTER TABLE document_templates DROP CONSTRAINT IF EXISTS ck_document_templates_locale;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_family;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_order_type;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_locale;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_status;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_ordin;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_generated;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS ck_documents_voided;
ALTER TABLE notifications DROP CONSTRAINT IF EXISTS ck_notifications_channel;
ALTER TABLE notifications DROP CONSTRAINT IF EXISTS ck_notifications_locale;
ALTER TABLE payroll_export_rows DROP CONSTRAINT IF EXISTS ck_payroll_export_rows_kind;
ALTER TABLE agent_tokens DROP CONSTRAINT IF EXISTS ck_agent_tokens_status;
ALTER TABLE agent_tokens DROP CONSTRAINT IF EXISTS ck_agent_tokens_scopes;
ALTER TABLE agent_tokens DROP CONSTRAINT IF EXISTS ck_agent_tokens_revoked;
ALTER TABLE idempotency_keys DROP CONSTRAINT IF EXISTS ck_idempotency_keys_principal;
ALTER TABLE idempotency_keys DROP CONSTRAINT IF EXISTS ck_idempotency_keys_method;
ALTER TABLE idempotency_keys DROP CONSTRAINT IF EXISTS ck_idempotency_keys_state;
"""

NEW_INDEXES = """

CREATE INDEX ix_reference_labels_locale ON reference_labels (locale_code, namespace_code);
CREATE UNIQUE INDEX uq_auth_identities_local_email
    ON auth_identities (organization_id, lower(email_at_provider))
    WHERE provider = 'local' AND email_at_provider IS NOT NULL;
CREATE INDEX ix_auth_identities_user ON auth_identities (user_id);
CREATE INDEX ix_user_sessions_active ON user_sessions (user_id) WHERE revoked_at IS NULL;
CREATE INDEX ix_permissions_resource_action ON permissions (resource, action);
CREATE INDEX ix_roles_system ON roles (organization_id, is_system);
CREATE INDEX ix_role_permissions_permission ON role_permissions (permission_code);
CREATE INDEX ix_user_role_assignments_active ON user_role_assignments (user_id) WHERE valid_to IS NULL;
CREATE INDEX ix_user_role_assignments_role ON user_role_assignments (role_id);
CREATE INDEX ix_agent_token_scopes_code ON agent_token_scopes (scope_code);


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
CREATE UNIQUE INDEX uq_offers_active ON offers (candidate_id) WHERE status IN ('draft', 'sent');
DROP INDEX IF EXISTS ix_offers_expiry;
CREATE INDEX ix_offers_expiry ON offers (status, expires_at) WHERE status = 'sent';
CREATE UNIQUE INDEX uq_offboarding_cases_open
    ON offboarding_cases (employee_id) WHERE status NOT IN ('terminated', 'archived');
CREATE INDEX ix_lifecycle_tasks_assignee_due ON lifecycle_tasks (assigned_user_id, status, due_at);
CREATE INDEX ix_documents_employee_created ON documents (employee_id, created_at DESC);
CREATE INDEX ix_events_correlation ON events (correlation_id) WHERE correlation_id IS NOT NULL;
CREATE INDEX ix_audit_logs_trace ON audit_logs (trace_id) WHERE trace_id IS NOT NULL;
DROP INDEX IF EXISTS ix_outbox_events_due;
CREATE INDEX ix_outbox_events_due
    ON outbox_events (available_at) WHERE status IN ('pending', 'failed');
CREATE INDEX ix_outbox_events_processing
    ON outbox_events (locked_at) WHERE status = 'processing';
CREATE INDEX ix_payroll_export_rows_employee
    ON payroll_export_rows (employee_id, period_month);
CREATE INDEX ix_candidates_email ON candidates (organization_id, lower(email));
CREATE INDEX ix_interviews_org_scheduled ON interviews (organization_id, scheduled_at);
CREATE INDEX ix_positions_org_active ON positions (organization_id, is_active);
CREATE INDEX ix_work_schedules_org_kind ON work_schedules (organization_id, kind, is_active);
DROP INDEX IF EXISTS ix_audit_logs_entity;
CREATE INDEX ix_audit_logs_entity
    ON audit_logs (entity_type, entity_id, chain_seq DESC);
DROP INDEX IF EXISTS ix_notifications_recipient;
CREATE INDEX ix_notifications_recipient
    ON notifications (recipient_user_id, read_at);
CREATE INDEX ix_notifications_unread
    ON notifications (recipient_user_id, created_at DESC)
    INCLUDE (related_entity_type, related_entity_id) WHERE read_at IS NULL;

"""

DOWNGRADE = """

DROP INDEX IF EXISTS ix_work_schedules_org_kind;
DROP INDEX IF EXISTS ix_positions_org_active;
DROP INDEX IF EXISTS ix_interviews_org_scheduled;
DROP INDEX IF EXISTS ix_candidates_email;
DROP INDEX IF EXISTS ix_payroll_export_rows_employee;
DROP INDEX IF EXISTS ix_outbox_events_processing;
DROP INDEX IF EXISTS ix_outbox_events_due;
DROP INDEX IF EXISTS ix_audit_logs_trace;
DROP INDEX IF EXISTS ix_events_correlation;
DROP INDEX IF EXISTS ix_documents_employee_created;
DROP INDEX IF EXISTS ix_lifecycle_tasks_assignee_due;
DROP INDEX IF EXISTS uq_offboarding_cases_open;
DROP INDEX IF EXISTS ix_offers_expiry;
DROP INDEX IF EXISTS uq_offers_active;
DROP INDEX IF EXISTS ix_approvals_request_timeline;
DROP INDEX IF EXISTS ix_absences_calendar;
DROP INDEX IF EXISTS ix_requests_inbox;
DROP INDEX IF EXISTS ix_requests_calendar;
DROP INDEX IF EXISTS ix_requests_requester;
DROP INDEX IF EXISTS ix_delegation_rules_active;
DROP INDEX IF EXISTS ix_employment_contracts_expiring;
DROP INDEX IF EXISTS ix_employees_current_contract;
DROP INDEX IF EXISTS ix_employees_schedule;
DROP INDEX IF EXISTS ix_employees_position;
DROP INDEX IF EXISTS ix_employees_org_unit_active;
DROP INDEX IF EXISTS uq_holiday_calendars_year;
DROP INDEX IF EXISTS ix_notifications_unread;
DROP INDEX IF EXISTS ix_notifications_recipient;
DROP INDEX IF EXISTS ix_audit_logs_entity;
DROP INDEX IF EXISTS ix_users_org_status;

ALTER TABLE payroll_export_rows DROP CONSTRAINT IF EXISTS fk_payroll_export_rows_pay_code;
ALTER TABLE payroll_export_rows DROP CONSTRAINT IF EXISTS fk_payroll_export_rows_kind;
ALTER TABLE notifications DROP CONSTRAINT IF EXISTS fk_notifications_locale;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS fk_documents_order_type;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS fk_documents_locale;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS fk_documents_family;
ALTER TABLE document_templates DROP CONSTRAINT IF EXISTS fk_document_templates_locale;
ALTER TABLE document_templates DROP CONSTRAINT IF EXISTS fk_document_templates_family;
ALTER TABLE delegation_rules DROP CONSTRAINT IF EXISTS fk_delegation_rules_reason;
ALTER TABLE delegation_rules DROP CONSTRAINT IF EXISTS fk_delegation_rules_scope;
ALTER TABLE users DROP CONSTRAINT IF EXISTS fk_users_preferred_locale;
ALTER TABLE people DROP CONSTRAINT IF EXISTS fk_people_locale;
ALTER TABLE organizations DROP CONSTRAINT IF EXISTS fk_organizations_default_locale;

ALTER TABLE absence_types ADD COLUMN IF NOT EXISTS name_key text;
ALTER TABLE users ADD COLUMN email text;
ALTER TABLE users ADD COLUMN password_hash text;
ALTER TABLE users ADD COLUMN role text;
ALTER TABLE users ADD COLUMN _previous_status text;
UPDATE users u
SET email = ai.email_at_provider,
    _previous_status = u.status
FROM auth_identities ai
WHERE ai.user_id = u.id AND ai.provider = 'local';
UPDATE users SET _previous_status = status WHERE _previous_status IS NULL;
ALTER TABLE users DROP COLUMN IF EXISTS is_active;
ALTER TABLE users DROP COLUMN IF EXISTS status;
ALTER TABLE users DROP COLUMN IF EXISTS preferred_locale;
ALTER TABLE users DROP COLUMN IF EXISTS is_demo;
ALTER TABLE users ADD COLUMN is_active boolean NOT NULL DEFAULT true;
UPDATE users SET is_active = (_previous_status = 'active');
ALTER TABLE users DROP COLUMN _previous_status;

ALTER TABLE agent_tokens ADD COLUMN scopes text[] NOT NULL DEFAULT '{}'::text[];
UPDATE agent_tokens t
SET scopes = COALESCE((SELECT array_agg(s.scope_code) FROM agent_token_scopes s WHERE s.agent_token_id = t.id), '{}');

DROP TABLE IF EXISTS agent_token_scopes;
DROP TABLE IF EXISTS user_role_assignments;
DROP TABLE IF EXISTS role_permissions;
DROP TABLE IF EXISTS roles;
DROP TABLE IF EXISTS permissions;
DROP TABLE IF EXISTS user_sessions;
DROP TABLE IF EXISTS local_credentials;
DROP TABLE IF EXISTS auth_identities;
DROP TABLE IF EXISTS reference_labels;
DROP TABLE IF EXISTS reference_namespaces;
DROP TABLE IF EXISTS auth_providers;
DROP TABLE IF EXISTS locales;
DROP TABLE IF EXISTS pay_codes;
DROP TABLE IF EXISTS export_kinds;
DROP TABLE IF EXISTS document_order_types;
DROP TABLE IF EXISTS document_families;
DROP TABLE IF EXISTS delegation_reasons;
DROP TABLE IF EXISTS delegation_scopes;

"""


def upgrade() -> None:
    """Create identity/RBAC/reference tables, drop business CHECKs, add indexes."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(NEW_TABLES)
    op.execute(SYSTEM_DATA)
    op.execute(ALTERS)
    op.execute(DROP_CHECKS)
    op.execute(NEW_INDEXES)


def downgrade() -> None:
    """Reverse the v2 shape. Lossy for credential/role data; empty/demo DBs only."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(DOWNGRADE)
