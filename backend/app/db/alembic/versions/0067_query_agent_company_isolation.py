"""Enforce company_id isolation for estateos_readonly across curated views and base tables

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-03 19:30:00

Closes cross-tenant SQL read leaks in the Custom Query Agent:
1. Updates the original five 0023 views with `WHERE company_id = NULLIF(current_setting('app.company_id', true), '')::uuid`.
2. Grants SELECT on all 16 allowlisted views (including `v_commitments_radar` missed in 0063), all 24 allowlisted base tables,
   and `(id, timezone)` on `companies` (for `v_waiting_radar`/`v_commitments_radar` with `security_invoker = true`).
3. Enables Postgres Row-Level Security with a RESTRICTIVE `FOR SELECT TO estateos_readonly` policy on every allowlisted base table
   (preserving `0052` policies on `messages`) plus `companies`, `approvals`, and `sends`.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COMPANY_CTX = "NULLIF(current_setting('app.company_id', true), '')::uuid"

_ALL_VIEWS = (
    "v_active_leases",
    "v_case_overview",
    "v_task_overview",
    "v_scheduled_visits",
    "v_message_stats",
    "v_rent_ledger",
    "v_monthly_rent_summary",
    "v_unit_profitability",
    "v_waiting_radar",
    "v_commitments_radar",
    "v_vendor_rates",
    "v_documents_overview",
    "v_approval_audit",
    "v_send_stats",
    "v_maintenance_tickets",
    "v_lease_facts",
)

# All 24 ALLOWED_BASE_TABLES (excl. `messages` which already has RLS from 0052) + view-joined tables
_NEW_RLS_COMPANY_TABLES = (
    "actions",
    "approvals",
    "calendar_events",
    "case_links",
    "cases",
    "dd_reviews",
    "document_links",
    "documents",
    "lease_parties",
    "leases",
    "memory_items",
    "monthly_rent_summaries",
    "people",
    "person_profiles",
    "price_snapshots",
    "quote_lines",
    "quote_reviews",
    "quotes",
    "sends",
    "tasks",
    "tenant_rent_payments",
    "understandings",
    "units",
    "vendor_rates",
    "waits",
)


def _create_0023_views(*, company_filtered: bool) -> None:
    op.execute(f"""
    CREATE OR REPLACE VIEW v_active_leases WITH (security_invoker = true) AS
    SELECT
        l.company_id,
        l.id AS lease_id,
        u.address AS unit_address,
        u.label AS unit_label,
        p.display_name AS tenant_name,
        l.valid_from,
        l.valid_to,
        CASE
            WHEN CURRENT_DATE >= l.valid_from AND (l.valid_to IS NULL OR CURRENT_DATE <= l.valid_to)
            THEN true ELSE false
        END AS is_active
    FROM leases l
    JOIN units u ON l.unit_id = u.id
    LEFT JOIN lease_parties lp ON l.id = lp.lease_id
    LEFT JOIN people p ON lp.person_id = p.id
    {"WHERE l.company_id = " + _COMPANY_CTX if company_filtered else ""};
    """)

    op.execute(f"""
    CREATE OR REPLACE VIEW v_case_overview WITH (security_invoker = true) AS
    SELECT
        c.company_id,
        c.id AS case_id,
        u.address AS unit_address,
        p.display_name AS tenant_name,
        c.category,
        c.urgency,
        c.state,
        c.opened_at,
        c.summary
    FROM cases c
    LEFT JOIN units u ON c.unit_id = u.id
    LEFT JOIN people p ON c.primary_person_id = p.id
    {"WHERE c.company_id = " + _COMPANY_CTX if company_filtered else ""};
    """)

    op.execute(f"""
    CREATE OR REPLACE VIEW v_task_overview WITH (security_invoker = true) AS
    SELECT
        t.company_id,
        t.id AS task_id,
        t.case_id,
        t.title,
        t.priority,
        t.status,
        t.due_at,
        t.snoozed_until,
        t.done_at
    FROM tasks t
    {"WHERE t.company_id = " + _COMPANY_CTX if company_filtered else ""};
    """)

    op.execute(f"""
    CREATE OR REPLACE VIEW v_scheduled_visits WITH (security_invoker = true) AS
    SELECT
        ce.company_id,
        ce.id AS event_id,
        ce.case_id,
        ce.title,
        ce.location AS unit_address,
        ce.start_time,
        ce.end_time,
        ce.status,
        ce.event_type,
        CASE WHEN ce.lockbox_code IS NOT NULL AND ce.lockbox_code != '' THEN true ELSE false END AS has_lockbox
    FROM calendar_events ce
    {"WHERE ce.company_id = " + _COMPANY_CTX if company_filtered else ""};
    """)

    op.execute(f"""
    CREATE OR REPLACE VIEW v_message_stats WITH (security_invoker = true) AS
    SELECT
        m.company_id,
        m.channel,
        m.direction,
        m.pipeline_status,
        m.sent_at,
        m.created_at,
        m.person_id
    FROM messages m
    {"WHERE m.company_id = " + _COMPANY_CTX if company_filtered else ""};
    """)


def upgrade() -> None:
    op.execute("""
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'estateos_readonly') THEN
            CREATE ROLE estateos_readonly WITH LOGIN PASSWORD 'estateos_readonly_safe';
        END IF;
    END
    $$;
    """)
    op.execute("ALTER ROLE estateos_readonly SET default_transaction_read_only = on;")
    op.execute("ALTER ROLE estateos_readonly SET statement_timeout = '4000';")
    op.execute("ALTER ROLE estateos_readonly SET lock_timeout = '1000';")
    op.execute("GRANT USAGE ON SCHEMA public TO estateos_readonly;")
    op.execute("""
    DO $$
    BEGIN
        EXECUTE format('GRANT estateos_readonly TO %I', CURRENT_USER);
    EXCEPTION
        WHEN insufficient_privilege OR duplicate_object THEN NULL;
    END
    $$;
    """)

    _create_0023_views(company_filtered=True)

    views_list = ", ".join(_ALL_VIEWS)
    op.execute(f"GRANT SELECT ON {views_list} TO estateos_readonly;")

    all_company_tables = (*_NEW_RLS_COMPANY_TABLES, "messages")
    tables_list = ", ".join(all_company_tables)
    op.execute(f"GRANT SELECT ON {tables_list} TO estateos_readonly;")
    op.execute("GRANT SELECT (id, timezone) ON companies TO estateos_readonly;")

    for tbl in _NEW_RLS_COMPANY_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"DROP POLICY IF EXISTS {tbl}_all_roles ON {tbl};")
        op.execute(f"CREATE POLICY {tbl}_all_roles ON {tbl} FOR ALL USING (true) WITH CHECK (true);")
        op.execute(f"DROP POLICY IF EXISTS {tbl}_readonly_company_isolation ON {tbl};")
        op.execute(
            f"CREATE POLICY {tbl}_readonly_company_isolation ON {tbl} "
            f"AS RESTRICTIVE FOR SELECT TO estateos_readonly "
            f"USING (company_id = {_COMPANY_CTX});"
        )

    op.execute("DROP POLICY IF EXISTS messages_readonly_company_isolation ON messages;")
    op.execute(
        f"CREATE POLICY messages_readonly_company_isolation ON messages "
        f"AS RESTRICTIVE FOR SELECT TO estateos_readonly "
        f"USING (company_id = {_COMPANY_CTX});"
    )

    op.execute("ALTER TABLE companies ENABLE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS companies_all_roles ON companies;")
    op.execute("CREATE POLICY companies_all_roles ON companies FOR ALL USING (true) WITH CHECK (true);")
    op.execute("DROP POLICY IF EXISTS companies_readonly_company_isolation ON companies;")
    op.execute(
        f"CREATE POLICY companies_readonly_company_isolation ON companies "
        f"AS RESTRICTIVE FOR SELECT TO estateos_readonly "
        f"USING (id = {_COMPANY_CTX});"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS companies_readonly_company_isolation ON companies;")
    op.execute("DROP POLICY IF EXISTS companies_all_roles ON companies;")
    op.execute("ALTER TABLE companies DISABLE ROW LEVEL SECURITY;")
    op.execute("REVOKE SELECT ON companies FROM estateos_readonly;")

    op.execute("DROP POLICY IF EXISTS messages_readonly_company_isolation ON messages;")

    for tbl in reversed(_NEW_RLS_COMPANY_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {tbl}_readonly_company_isolation ON {tbl};")
        op.execute(f"DROP POLICY IF EXISTS {tbl}_all_roles ON {tbl};")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY;")

    op.execute("REVOKE SELECT ON v_commitments_radar FROM estateos_readonly;")
    _create_0023_views(company_filtered=False)
