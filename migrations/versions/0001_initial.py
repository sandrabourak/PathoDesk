"""Freeze the approved PostgreSQL schema and integrity protections.

Revision ID: 0001_initial
"""

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

# These definitions are snapshots. Future model changes belong in another revision.
_SCHEMA = (
    """CREATE TABLE accession_counters (
	registration_year INTEGER NOT NULL,
	last_sequence INTEGER NOT NULL,
	CONSTRAINT pk_accession_counters PRIMARY KEY (registration_year),
	CONSTRAINT ck_accession_counters_registration_year_range CHECK (registration_year BETWEEN 1 AND 9999),
	CONSTRAINT ck_accession_counters_sequence_range CHECK (last_sequence BETWEEN 0 AND 999999)
)""",
    """CREATE TABLE organizations (
	id UUID NOT NULL,
	name VARCHAR NOT NULL,
	street_address VARCHAR,
	address_line_2 VARCHAR,
	postal_code VARCHAR,
	city VARCHAR,
	region VARCHAR,
	country VARCHAR,
	telephone VARCHAR,
	email VARCHAR,
	is_active BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	modified_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_organizations PRIMARY KEY (id)
)""",
    """CREATE TABLE permissions (
	id UUID NOT NULL,
	code VARCHAR NOT NULL,
	description TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_permissions PRIMARY KEY (id),
	CONSTRAINT uq_permissions_code UNIQUE (code)
)""",
    """CREATE TABLE roles (
	id UUID NOT NULL,
	name VARCHAR NOT NULL,
	description TEXT,
	is_active BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	modified_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_roles PRIMARY KEY (id),
	CONSTRAINT uq_roles_name UNIQUE (name)
)""",
    """CREATE TABLE users (
	id UUID NOT NULL,
	username VARCHAR NOT NULL,
	email VARCHAR,
	first_name VARCHAR NOT NULL,
	last_name VARCHAR NOT NULL,
	professional_title VARCHAR,
	organization_id UUID,
	is_active BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	modified_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	deactivated_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_users PRIMARY KEY (id),
	CONSTRAINT uq_users_username UNIQUE (username),
	CONSTRAINT fk_users_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE deletion_requests (
	id UUID NOT NULL,
	resource_type VARCHAR NOT NULL,
	resource_id UUID NOT NULL,
	requested_by UUID NOT NULL,
	reason TEXT NOT NULL,
	status VARCHAR NOT NULL,
	requested_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	processed_by UUID,
	processed_at TIMESTAMP WITH TIME ZONE,
	decision_reason TEXT,
	CONSTRAINT pk_deletion_requests PRIMARY KEY (id),
	CONSTRAINT fk_deletion_requests_requested_by_users FOREIGN KEY(requested_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_deletion_requests_processed_by_users FOREIGN KEY(processed_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE patients (
	id UUID NOT NULL,
	first_name VARCHAR,
	middle_names VARCHAR,
	last_name VARCHAR,
	birth_date DATE,
	demographic_exceptions JSONB DEFAULT '{}'::jsonb NOT NULL,
	administrative_gender VARCHAR,
	street_address VARCHAR,
	address_line_2 VARCHAR,
	postal_code VARCHAR,
	city VARCHAR,
	region VARCHAR,
	country VARCHAR,
	telephone VARCHAR,
	email VARCHAR,
	comments TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	modified_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	modified_by UUID,
	revision INTEGER NOT NULL,
	CONSTRAINT pk_patients PRIMARY KEY (id),
	CONSTRAINT ck_patients_administrative_gender CHECK (administrative_gender IN ('female', 'male', 'other', 'unknown')),
	CONSTRAINT ck_patients_patient_name CHECK ((first_name IS NULL OR first_name ~ '[^[:space:]]') AND (last_name IS NULL OR last_name ~ '[^[:space:]]')),
	CONSTRAINT ck_patients_demographic_exceptions CHECK (jsonb_typeof(demographic_exceptions) = 'object' AND (demographic_exceptions - ARRAY['first_name', 'last_name', 'birth_date']) = '{}'::jsonb AND ((first_name IS NOT NULL AND NOT (demographic_exceptions ? 'first_name'))
    OR (first_name IS NULL AND COALESCE(jsonb_typeof(demographic_exceptions->'first_name') = 'string'
        AND demographic_exceptions->>'first_name' ~ '[^[:space:]]', false))) AND ((last_name IS NOT NULL AND NOT (demographic_exceptions ? 'last_name'))
    OR (last_name IS NULL AND COALESCE(jsonb_typeof(demographic_exceptions->'last_name') = 'string'
        AND demographic_exceptions->>'last_name' ~ '[^[:space:]]', false))) AND ((birth_date IS NOT NULL AND NOT (demographic_exceptions ? 'birth_date'))
    OR (birth_date IS NULL AND COALESCE(jsonb_typeof(demographic_exceptions->'birth_date') = 'string'
        AND demographic_exceptions->>'birth_date' ~ '[^[:space:]]', false)))),
	CONSTRAINT ck_patients_revision_positive CHECK (revision >= 1),
	CONSTRAINT fk_patients_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_patients_modified_by_users FOREIGN KEY(modified_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE role_permissions (
	role_id UUID NOT NULL,
	permission_id UUID NOT NULL,
	granted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	granted_by UUID,
	CONSTRAINT pk_role_permissions PRIMARY KEY (role_id, permission_id),
	CONSTRAINT fk_role_permissions_role_id_roles FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_role_permissions_permission_id_permissions FOREIGN KEY(permission_id) REFERENCES permissions (id) ON DELETE RESTRICT,
	CONSTRAINT fk_role_permissions_granted_by_users FOREIGN KEY(granted_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE templates (
	id UUID NOT NULL,
	template_key VARCHAR NOT NULL,
	is_active BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	retired_at TIMESTAMP WITH TIME ZONE,
	retired_by UUID,
	CONSTRAINT pk_templates PRIMARY KEY (id),
	CONSTRAINT uq_templates_template_key UNIQUE (template_key),
	CONSTRAINT fk_templates_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_templates_retired_by_users FOREIGN KEY(retired_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE user_roles (
	user_id UUID NOT NULL,
	role_id UUID NOT NULL,
	assigned_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	assigned_by UUID,
	CONSTRAINT pk_user_roles PRIMARY KEY (user_id, role_id),
	CONSTRAINT fk_user_roles_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_user_roles_role_id_roles FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE RESTRICT,
	CONSTRAINT fk_user_roles_assigned_by_users FOREIGN KEY(assigned_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE cases (
	id UUID NOT NULL,
	patient_id UUID NOT NULL,
	organization_id UUID,
	accession_number VARCHAR NOT NULL,
	last_specimen_sequence INTEGER DEFAULT '0' NOT NULL,
	requesting_physician VARCHAR,
	requesting_service VARCHAR,
	date_received DATE,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	modified_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	modified_by UUID,
	CONSTRAINT pk_cases PRIMARY KEY (id),
	CONSTRAINT ck_cases_accession_present CHECK (btrim(accession_number) <> ''),
	CONSTRAINT ck_cases_specimen_sequence_nonnegative CHECK (last_specimen_sequence >= 0),
	CONSTRAINT fk_cases_patient_id_patients FOREIGN KEY(patient_id) REFERENCES patients (id) ON DELETE RESTRICT,
	CONSTRAINT fk_cases_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
	CONSTRAINT uq_cases_accession_number UNIQUE (accession_number),
	CONSTRAINT fk_cases_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_cases_modified_by_users FOREIGN KEY(modified_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE patient_identifiers (
	id UUID NOT NULL,
	patient_id UUID NOT NULL,
	system VARCHAR NOT NULL,
	value VARCHAR NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	CONSTRAINT pk_patient_identifiers PRIMARY KEY (id),
	CONSTRAINT uq_patient_identifiers_system_value UNIQUE (system, value),
	CONSTRAINT ck_patient_identifiers_identifier_valid CHECK (system ~ '^[A-Za-z][A-Za-z0-9+.-]*:[^[:space:]]+$' AND btrim(value) <> ''),
	CONSTRAINT fk_patient_identifiers_patient_id_patients FOREIGN KEY(patient_id) REFERENCES patients (id) ON DELETE RESTRICT,
	CONSTRAINT fk_patient_identifiers_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE template_versions (
	id UUID NOT NULL,
	template_id UUID NOT NULL,
	version VARCHAR NOT NULL,
	label VARCHAR NOT NULL,
	section VARCHAR NOT NULL,
	definition JSONB NOT NULL,
	content_hash VARCHAR NOT NULL,
	source TEXT NOT NULL,
	clinical_review_status VARCHAR NOT NULL,
	licensing TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	CONSTRAINT pk_template_versions PRIMARY KEY (id),
	CONSTRAINT uq_template_versions_template_id_version UNIQUE (template_id, version),
	CONSTRAINT ck_template_versions_template_section CHECK (section IN ('clinical_information', 'gross_description', 'microscopic_description', 'diagnosis', 'comments', 'immunohistochemistry')),
	CONSTRAINT ck_template_versions_template_definition_object CHECK (jsonb_typeof(definition) = 'object'),
	CONSTRAINT fk_template_versions_template_id_templates FOREIGN KEY(template_id) REFERENCES templates (id) ON DELETE RESTRICT,
	CONSTRAINT fk_template_versions_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE reports (
	id UUID NOT NULL,
	case_id UUID NOT NULL,
	assigned_pathologist_id UUID,
	status VARCHAR NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	modified_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	modified_by UUID,
	CONSTRAINT pk_reports PRIMARY KEY (id),
	CONSTRAINT uq_reports_case_id_id UNIQUE (case_id, id),
	CONSTRAINT ck_reports_status_vocabulary CHECK (status IN ('draft', 'in_progress', 'completed', 'finalized', 'amendment_in_progress', 'amended', 'cancelled')),
	CONSTRAINT uq_reports_case_id UNIQUE (case_id),
	CONSTRAINT fk_reports_case_id_cases FOREIGN KEY(case_id) REFERENCES cases (id) ON DELETE RESTRICT,
	CONSTRAINT fk_reports_assigned_pathologist_id_users FOREIGN KEY(assigned_pathologist_id) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_reports_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_reports_modified_by_users FOREIGN KEY(modified_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE specimens (
	id UUID NOT NULL,
	case_id UUID NOT NULL,
	identifier VARCHAR NOT NULL,
	position INTEGER NOT NULL,
	specimen_name VARCHAR,
	template_specimen_name VARCHAR,
	specimen_type VARCHAR,
	anatomical_source VARCHAR,
	collection_date DATE,
	fixative_preservation VARCHAR,
	removed_at TIMESTAMP WITH TIME ZONE,
	removed_by UUID,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	modified_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	modified_by UUID,
	CONSTRAINT pk_specimens PRIMARY KEY (id),
	CONSTRAINT uq_specimens_case_id_identifier UNIQUE (case_id, identifier),
	CONSTRAINT uq_specimens_case_id_id UNIQUE (case_id, id),
	CONSTRAINT ck_specimens_specimen_position_identifier CHECK (position >= 0 AND btrim(identifier) <> ''),
	CONSTRAINT fk_specimens_case_id_cases FOREIGN KEY(case_id) REFERENCES cases (id) ON DELETE RESTRICT,
	CONSTRAINT fk_specimens_removed_by_users FOREIGN KEY(removed_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_specimens_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_specimens_modified_by_users FOREIGN KEY(modified_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE audit_events (
	id UUID NOT NULL,
	actor_type VARCHAR NOT NULL,
	actor_id UUID,
	action VARCHAR NOT NULL,
	resource_type VARCHAR NOT NULL,
	resource_id UUID,
	patient_id UUID,
	report_id UUID,
	outcome VARCHAR NOT NULL,
	details JSONB,
	correlation_id UUID,
	occurred_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_audit_events PRIMARY KEY (id),
	CONSTRAINT ck_audit_events_audit_actor CHECK ((actor_type = 'user' AND actor_id IS NOT NULL) OR (actor_type = 'system' AND actor_id IS NULL)),
	CONSTRAINT fk_audit_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_audit_events_patient_id_patients FOREIGN KEY(patient_id) REFERENCES patients (id) ON DELETE RESTRICT,
	CONSTRAINT fk_audit_events_report_id_reports FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE draft_changes (
	id UUID NOT NULL,
	report_id UUID NOT NULL,
	actor_id UUID,
	revision_before INTEGER,
	revision_after INTEGER NOT NULL,
	format_version INTEGER NOT NULL,
	resource_type VARCHAR NOT NULL,
	resource_id UUID NOT NULL,
	field_path VARCHAR,
	operation VARCHAR NOT NULL,
	previous_value JSONB,
	new_value JSONB,
	change_group_id UUID NOT NULL,
	occurred_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_draft_changes PRIMARY KEY (id),
	CONSTRAINT ck_draft_changes_change_revisions CHECK (revision_after >= 1 AND format_version >= 1 AND (revision_before IS NULL OR (revision_before >= 1 AND revision_after > revision_before))),
	CONSTRAINT fk_draft_changes_report_id_reports FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE RESTRICT,
	CONSTRAINT fk_draft_changes_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE editing_locks (
	report_id UUID NOT NULL,
	user_id UUID NOT NULL,
	lease_id UUID NOT NULL,
	acquired_at TIMESTAMP WITH TIME ZONE NOT NULL,
	renewed_at TIMESTAMP WITH TIME ZONE NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_editing_locks PRIMARY KEY (report_id),
	CONSTRAINT ck_editing_locks_lease_times CHECK (acquired_at <= renewed_at AND renewed_at < expires_at),
	CONSTRAINT fk_editing_locks_report_id_reports FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE RESTRICT,
	CONSTRAINT fk_editing_locks_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT uq_editing_locks_lease_id UNIQUE (lease_id)
)""",
    """CREATE TABLE report_versions (
	id UUID NOT NULL,
	report_id UUID NOT NULL,
	version_number INTEGER NOT NULL,
	previous_version_id UUID,
	restored_from_version_id UUID,
	diagnosis TEXT,
	clinical_information TEXT,
	comments TEXT,
	report_date DATE,
	reporting_pathologist_id UUID,
	reporting_pathologist_name VARCHAR NOT NULL,
	pathologist_title VARCHAR,
	patient_snapshot JSONB NOT NULL,
	case_snapshot JSONB NOT NULL,
	letterhead_snapshot JSONB NOT NULL,
	template_contributions_snapshot JSONB NOT NULL,
	review_state_snapshot JSONB NOT NULL,
	amendment_reason TEXT,
	completed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	completed_by UUID NOT NULL,
	sealed_at TIMESTAMP WITH TIME ZONE,
	case_id UUID NOT NULL,
	CONSTRAINT pk_report_versions PRIMARY KEY (id),
	CONSTRAINT uq_report_versions_report_id_version_number UNIQUE (report_id, version_number),
	CONSTRAINT uq_report_versions_report_id_id UNIQUE (report_id, id),
	CONSTRAINT uq_report_versions_case_id_id UNIQUE (case_id, id),
	CONSTRAINT fk_report_versions_case_id_report_id_reports FOREIGN KEY(case_id, report_id) REFERENCES reports (case_id, id) ON DELETE RESTRICT,
	CONSTRAINT fk_report_versions_report_id_previous_version_id_report_14e6 FOREIGN KEY(report_id, previous_version_id) REFERENCES report_versions (report_id, id) ON DELETE RESTRICT,
	CONSTRAINT fk_report_versions_report_id_restored_from_version_id_r_1752 FOREIGN KEY(report_id, restored_from_version_id) REFERENCES report_versions (report_id, id) ON DELETE RESTRICT,
	CONSTRAINT ck_report_versions_version_positive CHECK (version_number >= 1),
	CONSTRAINT ck_report_versions_version_reference_not_self CHECK (previous_version_id <> id AND restored_from_version_id <> id),
	CONSTRAINT fk_report_versions_reporting_pathologist_id_users FOREIGN KEY(reporting_pathologist_id) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_report_versions_completed_by_users FOREIGN KEY(completed_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE report_drafts (
	report_id UUID NOT NULL,
	base_version_id UUID,
	payload JSONB NOT NULL,
	format_version INTEGER NOT NULL,
	revision INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_by UUID,
	modified_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	modified_by UUID,
	CONSTRAINT pk_report_drafts PRIMARY KEY (report_id),
	CONSTRAINT fk_report_drafts_report_id_base_version_id_report_versions FOREIGN KEY(report_id, base_version_id) REFERENCES report_versions (report_id, id) ON DELETE RESTRICT,
	CONSTRAINT ck_report_drafts_draft_counters_positive CHECK (revision >= 1 AND format_version >= 1),
	CONSTRAINT ck_report_drafts_draft_payload_object CHECK (jsonb_typeof(payload) = 'object'),
	CONSTRAINT fk_report_drafts_report_id_reports FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE RESTRICT,
	CONSTRAINT fk_report_drafts_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_report_drafts_modified_by_users FOREIGN KEY(modified_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE report_version_authorizations (
	report_version_id UUID NOT NULL,
	authorized_at TIMESTAMP WITH TIME ZONE NOT NULL,
	authorized_by UUID NOT NULL,
	issued_at TIMESTAMP WITH TIME ZONE,
	issued_by UUID,
	CONSTRAINT pk_report_version_authorizations PRIMARY KEY (report_version_id),
	CONSTRAINT ck_report_version_authorizations_issuance_pair CHECK ((issued_at IS NULL) = (issued_by IS NULL)),
	CONSTRAINT ck_report_version_authorizations_issuance_after_authorization CHECK (issued_at >= authorized_at),
	CONSTRAINT fk_report_version_authorizations_report_version_id_repo_ee6c FOREIGN KEY(report_version_id) REFERENCES report_versions (id) ON DELETE RESTRICT,
	CONSTRAINT fk_report_version_authorizations_authorized_by_users FOREIGN KEY(authorized_by) REFERENCES users (id) ON DELETE RESTRICT,
	CONSTRAINT fk_report_version_authorizations_issued_by_users FOREIGN KEY(issued_by) REFERENCES users (id) ON DELETE RESTRICT
)""",
    """CREATE TABLE specimen_findings (
	id UUID NOT NULL,
	report_version_id UUID NOT NULL,
	specimen_id UUID NOT NULL,
	specimen_identifier VARCHAR NOT NULL,
	specimen_name VARCHAR NOT NULL,
	position INTEGER NOT NULL,
	collection_date DATE,
	fixative_preservation VARCHAR,
	specimen_type VARCHAR,
	anatomical_source VARCHAR,
	template_specimen_name VARCHAR,
	gross_description TEXT,
	microscopic_description TEXT,
	immunohistochemistry TEXT,
	special_stains TEXT,
	molecular_studies TEXT,
	case_id UUID NOT NULL,
	CONSTRAINT pk_specimen_findings PRIMARY KEY (id),
	CONSTRAINT uq_specimen_findings_report_version_id_specimen_id UNIQUE (report_version_id, specimen_id),
	CONSTRAINT fk_specimen_findings_case_id_report_version_id_report_versions FOREIGN KEY(case_id, report_version_id) REFERENCES report_versions (case_id, id) ON DELETE RESTRICT,
	CONSTRAINT fk_specimen_findings_case_id_specimen_id_specimens FOREIGN KEY(case_id, specimen_id) REFERENCES specimens (case_id, id) ON DELETE RESTRICT,
	CONSTRAINT ck_specimen_findings_findings_position_name CHECK (position >= 0 AND btrim(specimen_name) <> '')
)""",
    """CREATE INDEX ix_cases_patient_id ON cases (patient_id)""",
    """CREATE INDEX ix_patient_identifiers_patient_id ON patient_identifiers (patient_id)""",
    """CREATE INDEX ix_draft_changes_report_id ON draft_changes (report_id)""",
    """CREATE INDEX ix_specimen_findings_specimen_id ON specimen_findings (specimen_id)""",
)

_PROTECTIONS = (
    """CREATE FUNCTION pathodesk_protect_fields() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
DECLARE field_name text;
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION '% records are retained', TG_TABLE_NAME USING ERRCODE = '23514';
    END IF;
    FOREACH field_name IN ARRAY TG_ARGV LOOP
        IF (to_jsonb(OLD)->field_name) IS DISTINCT FROM (to_jsonb(NEW)->field_name) THEN
            RAISE EXCEPTION 'Cannot change %.%', TG_TABLE_NAME, field_name USING ERRCODE = '23514';
        END IF;
    END LOOP;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pathodesk_protect_counter() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
BEGIN
    IF (to_jsonb(NEW)->>TG_ARGV[0])::integer < (to_jsonb(OLD)->>TG_ARGV[0])::integer THEN
        RAISE EXCEPTION 'Issued identifier counter cannot decrease' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pathodesk_guard_version() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.sealed_at IS NOT NULL THEN
            RAISE EXCEPTION 'Insert findings before sealing a version' USING ERRCODE = '23514';
        END IF;
    ELSIF OLD.sealed_at IS NOT NULL OR NEW.sealed_at IS NULL
        OR NEW.sealed_at < NEW.completed_at
        OR (to_jsonb(OLD) - 'sealed_at') IS DISTINCT FROM (to_jsonb(NEW) - 'sealed_at')
        OR NOT EXISTS (SELECT 1 FROM specimen_findings WHERE report_version_id = OLD.id) THEN
        RAISE EXCEPTION 'Only the initial seal of a complete version is allowed' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pathodesk_require_seal() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM report_versions WHERE id = NEW.id AND sealed_at IS NOT NULL) THEN
        RAISE EXCEPTION 'Clinical version must be sealed before commit' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION pathodesk_guard_findings() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
DECLARE sealed timestamptz;
BEGIN
    SELECT sealed_at INTO sealed FROM report_versions WHERE id = NEW.report_version_id FOR UPDATE;
    IF NOT FOUND OR sealed IS NOT NULL THEN
        RAISE EXCEPTION 'Findings require an unsealed version' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pathodesk_guard_authorization() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
DECLARE sealed timestamptz;
BEGIN
    IF TG_OP = 'UPDATE' AND (
        OLD.issued_at IS NOT NULL OR NEW.issued_at IS NULL
        OR (to_jsonb(OLD) - ARRAY['issued_at','issued_by'])
           IS DISTINCT FROM (to_jsonb(NEW) - ARRAY['issued_at','issued_by'])
    ) THEN
        RAISE EXCEPTION 'Only the first issuance may update an authorization' USING ERRCODE = '23514';
    END IF;
    SELECT sealed_at INTO sealed FROM report_versions WHERE id = NEW.report_version_id FOR UPDATE;
    IF sealed IS NULL OR NEW.authorized_at < sealed THEN
        RAISE EXCEPTION 'Authorization requires a sealed clinical version' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON accession_counters FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('registration_year')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON accession_counters FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON accession_counters FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON organizations FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON permissions FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON roles FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON deletion_requests FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON patients FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON patients FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON patients FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON role_permissions FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('role_id', 'permission_id', 'granted_at')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON templates FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at', 'template_key')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON templates FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON templates FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON user_roles FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('user_id', 'role_id', 'assigned_at')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON cases FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at', 'patient_id', 'accession_number')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON cases FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON cases FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON patient_identifiers FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at', 'patient_id', 'system', 'value')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON patient_identifiers FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON patient_identifiers FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON template_versions FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'template_id', 'version', 'label', 'section', 'definition', 'content_hash', 'source', 'clinical_review_status', 'licensing', 'created_at', 'created_by')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON template_versions FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON template_versions FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON reports FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at', 'case_id')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON reports FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON reports FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON specimens FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'created_at', 'case_id', 'identifier')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON specimens FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON specimens FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON audit_events FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'actor_type', 'actor_id', 'action', 'resource_type', 'resource_id', 'patient_id', 'report_id', 'outcome', 'details', 'correlation_id', 'occurred_at')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON audit_events FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON audit_events FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON draft_changes FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON editing_locks FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('report_id')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON report_versions FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON report_versions FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON report_versions FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON report_drafts FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('report_id', 'created_at')""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON report_version_authorizations FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('report_version_id')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON report_version_authorizations FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON report_version_authorizations FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON specimen_findings FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('id', 'report_version_id', 'specimen_id', 'specimen_identifier', 'specimen_name', 'position', 'collection_date', 'fixative_preservation', 'specimen_type', 'anatomical_source', 'template_specimen_name', 'gross_description', 'microscopic_description', 'immunohistochemistry', 'special_stains', 'molecular_studies', 'case_id')""",
    """CREATE TRIGGER pathodesk_retain_rows BEFORE DELETE ON specimen_findings FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_retain_table BEFORE TRUNCATE ON specimen_findings FOR EACH STATEMENT EXECUTE FUNCTION pathodesk_protect_fields()""",
    """CREATE TRIGGER pathodesk_monotonic_counter BEFORE UPDATE ON accession_counters FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_counter('last_sequence')""",
    """CREATE TRIGGER pathodesk_monotonic_counter BEFORE UPDATE ON cases FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_counter('last_specimen_sequence')""",
    """CREATE TRIGGER pathodesk_seal_version BEFORE INSERT OR UPDATE ON report_versions FOR EACH ROW EXECUTE FUNCTION pathodesk_guard_version()""",
    """CREATE TRIGGER pathodesk_add_findings BEFORE INSERT ON specimen_findings FOR EACH ROW EXECUTE FUNCTION pathodesk_guard_findings()""",
    """CREATE TRIGGER pathodesk_authorize_version BEFORE INSERT OR UPDATE ON report_version_authorizations FOR EACH ROW EXECUTE FUNCTION pathodesk_guard_authorization()""",
    """CREATE CONSTRAINT TRIGGER pathodesk_version_requires_seal AFTER INSERT ON report_versions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pathodesk_require_seal()""",
)

_TABLES = ('accession_counters', 'organizations', 'permissions', 'roles', 'users', 'deletion_requests', 'patients', 'role_permissions', 'templates', 'user_roles', 'cases', 'patient_identifiers', 'template_versions', 'reports', 'specimens', 'audit_events', 'draft_changes', 'editing_locks', 'report_versions', 'report_drafts', 'report_version_authorizations', 'specimen_findings')
_FUNCTIONS = (
    "pathodesk_protect_fields",
    "pathodesk_protect_counter",
    "pathodesk_guard_version",
    "pathodesk_require_seal",
    "pathodesk_guard_findings",
    "pathodesk_guard_authorization",
)


def upgrade():
    connection = op.get_bind()
    for statement in (*_SCHEMA, *_PROTECTIONS):
        connection.exec_driver_sql(statement, execution_options={"no_parameters": True})


def downgrade():
    # Dropping the tables removes their triggers before the functions are dropped.
    for table in reversed(_TABLES):
        op.drop_table(table)
    for function in reversed(_FUNCTIONS):
        op.execute(f'DROP FUNCTION "{function}"()')
