"""rules, decisions, audit log and human reviews"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE rules (
            id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name       TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # Editing a rule adds a new version. The last CHECK means nothing can be
    # active without an approval and a dry run.
    op.execute("""
        CREATE TABLE rule_versions (
            id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            rule_id         BIGINT NOT NULL REFERENCES rules,
            version         INTEGER NOT NULL CHECK (version > 0),
            source_text     TEXT NOT NULL,
            definition      JSONB NOT NULL,
            status          TEXT NOT NULL DEFAULT 'draft' CHECK (status IN
                            ('draft', 'approved', 'active', 'retired', 'rejected')),
            llm_provider    TEXT,
            llm_model       TEXT,
            approved_by     TEXT,
            approved_at     TIMESTAMPTZ,
            dry_run_summary JSONB,
            dry_run_at      TIMESTAMPTZ,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (rule_id, version),
            CONSTRAINT active_needs_approval_and_dry_run CHECK (
                status <> 'active' OR (
                    approved_by IS NOT NULL
                    AND approved_at IS NOT NULL
                    AND dry_run_at IS NOT NULL
                )
            )
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX one_active_version_per_rule ON rule_versions (rule_id)
        WHERE status = 'active'
    """)
    # UNIQUE (reply_id) makes a double decision impossible.
    op.execute("""
        CREATE TABLE decisions (
            id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            reply_id   BIGINT NOT NULL UNIQUE REFERENCES replies,
            outcome    TEXT NOT NULL CHECK (outcome IN
                       ('auto_accept', 'reject', 'human_approval')),
            reason     TEXT NOT NULL,
            decided_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # rule_id and rule_version are both NULL when no rule decided.
    # MATCH FULL forbids setting only one of the two.
    op.execute("""
        CREATE TABLE audit_log (
            id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            decision_id   BIGINT NOT NULL UNIQUE REFERENCES decisions,
            rule_id       BIGINT,
            rule_version  INTEGER,
            matched_rules JSONB NOT NULL,
            differences   JSONB NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT audit_rule_version_exists
                FOREIGN KEY (rule_id, rule_version)
                REFERENCES rule_versions (rule_id, version) MATCH FULL
        )
    """)
    # A human's answer lives here; the original decision is never changed.
    op.execute("""
        CREATE TABLE human_reviews (
            id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            decision_id BIGINT NOT NULL UNIQUE REFERENCES decisions,
            action      TEXT NOT NULL CHECK (action IN ('approve', 'reject')),
            reviewer    TEXT NOT NULL CHECK (reviewer <> ''),
            note        TEXT,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    for table in (
        "human_reviews", "audit_log", "decisions", "rule_versions", "rules",
    ):
        op.execute(f"DROP TABLE {table}")
