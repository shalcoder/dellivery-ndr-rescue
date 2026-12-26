"""Initial schema with 11 application tables.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26 00:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "shipments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("ndr_id", sa.String(length=64), nullable=True),
        sa.Column("brand", sa.String(length=128), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("courier_remark", sa.String(length=255), nullable=True),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payment_mode", sa.String(length=32), nullable=False),
        sa.Column("cod_amount", sa.Float(), nullable=False),
        sa.Column("items_json", sa.JSON(), nullable=False),
        sa.Column("customer_name", sa.String(length=128), nullable=True),
        sa.Column("customer_phone_masked", sa.String(length=32), nullable=True),
        sa.Column("customer_phone_hash", sa.String(length=64), nullable=True),
        sa.Column("preferred_language", sa.String(length=16), nullable=True),
        sa.Column("address_line1", sa.String(length=255), nullable=True),
        sa.Column("address_landmark", sa.String(length=255), nullable=True),
        sa.Column("address_city", sa.String(length=128), nullable=True),
        sa.Column("address_pincode", sa.String(length=16), nullable=True),
        sa.Column("tms_status", sa.String(length=48), nullable=False),
        sa.Column("next_attempt_date", sa.String(length=16), nullable=True),
        sa.Column("next_attempt_slot", sa.String(length=16), nullable=True),
        sa.Column("payment_link", sa.String(length=512), nullable=True),
        sa.Column("opted_out", sa.Boolean(), nullable=False),
        sa.Column("human_takeover", sa.Boolean(), nullable=False),
        sa.Column("outcome", sa.String(length=64), nullable=True),
        sa.Column("tms_key_hash", sa.String(length=32), nullable=True),
        sa.Column("tms_key_enc", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shipments_address_city", "shipments", ["address_city"], unique=False)
    op.create_index("ix_shipments_awb", "shipments", ["awb"], unique=True)
    op.create_index("ix_shipments_brand", "shipments", ["brand"], unique=False)
    op.create_index("ix_shipments_customer_phone_hash", "shipments", ["customer_phone_hash"], unique=False)
    op.create_index("ix_shipments_human_takeover", "shipments", ["human_takeover"], unique=False)
    op.create_index("ix_shipments_ndr_id", "shipments", ["ndr_id"], unique=False)
    op.create_index("ix_shipments_opted_out", "shipments", ["opted_out"], unique=False)
    op.create_index("ix_shipments_outcome", "shipments", ["outcome"], unique=False)
    op.create_index("ix_shipments_reason_code", "shipments", ["reason_code"], unique=False)
    op.create_index("ix_shipments_tms_key_hash", "shipments", ["tms_key_hash"], unique=False)
    op.create_index("ix_shipments_tms_status", "shipments", ["tms_status"], unique=False)

    op.create_table(
        "opt_outs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("phone_hash", sa.String(length=64), nullable=True),
        sa.Column("awb", sa.String(length=64), nullable=True),
        sa.Column("reason", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_opt_outs_awb", "opt_outs", ["awb"], unique=False)
    op.create_index("ix_opt_outs_phone_hash", "opt_outs", ["phone_hash"], unique=True)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("event", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=48), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_correlation_id", "audit_logs", ["correlation_id"], unique=False)
    op.create_index("ix_audit_logs_event", "audit_logs", ["event"], unique=False)

    op.create_table(
        "sync_cursors",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.String(length=255), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )

    op.create_table(
        "rate_limit_buckets",
        sa.Column("key_id", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key_id"),
    )

    op.create_table(
        "conversations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("state", sa.String(length=48), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("pending_action_json", sa.JSON(), nullable=True),
        sa.Column("collected_data_json", sa.JSON(), nullable=False),
        sa.Column("reminder_count", sa.Integer(), nullable=False),
        sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("human_takeover", sa.Boolean(), nullable=False),
        sa.Column("takeover_by", sa.String(length=128), nullable=True),
        sa.Column("opted_out", sa.Boolean(), nullable=False),
        sa.Column("outcome", sa.String(length=64), nullable=True),
        sa.Column("is_eval", sa.Boolean(), nullable=False),
        sa.Column("tms_key_hash", sa.String(length=32), nullable=True),
        sa.Column("tms_key_enc", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["awb"], ["shipments.awb"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_conversations_awb", "conversations", ["awb"], unique=False)
    op.create_index("ix_conversations_is_eval", "conversations", ["is_eval"], unique=False)
    op.create_index("ix_conversations_outcome", "conversations", ["outcome"], unique=False)
    op.create_index("ix_conversations_state", "conversations", ["state"], unique=False)

    op.create_table(
        "timeline_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("conversation_id", sa.String(length=64), nullable=True),
        sa.Column("source", sa.String(length=24), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["awb"], ["shipments.awb"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("awb", "source", "event_type", "detail", "occurred_at", name="uq_timeline_dedupe"),
    )
    op.create_index("ix_timeline_awb_occurred", "timeline_events", ["awb", "occurred_at"], unique=False)
    op.create_index("ix_timeline_events_awb", "timeline_events", ["awb"], unique=False)

    op.create_table(
        "rate_limit_entries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("key_id", sa.String(length=32), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["key_id"], ["rate_limit_buckets.key_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rate_limit_entries_acquired_at", "rate_limit_entries", ["acquired_at"], unique=False)
    op.create_index("ix_rate_limit_entries_key_id", "rate_limit_entries", ["key_id"], unique=False)
    op.create_index("ix_rate_limit_key_acquired", "rate_limit_entries", ["key_id", "acquired_at"], unique=False)

    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("conversation_id", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("redacted_text", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"], unique=False)

    op.create_table(
        "tms_operations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("idempotency_key", sa.String(length=96), nullable=False),
        sa.Column("conversation_id", sa.String(length=64), nullable=True),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("action_type", sa.String(length=48), nullable=False),
        sa.Column("endpoint_path", sa.String(length=160), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_http_status", sa.Integer(), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column("response_json", sa.JSON(), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tms_operations_awb", "tms_operations", ["awb"], unique=False)
    op.create_index("ix_tms_operations_conversation_id", "tms_operations", ["conversation_id"], unique=False)
    op.create_index("ix_tms_operations_idempotency_key", "tms_operations", ["idempotency_key"], unique=True)
    op.create_index("ix_tms_operations_status", "tms_operations", ["status"], unique=False)

    op.create_table(
        "outbox_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_type", sa.String(length=48), nullable=False),
        sa.Column("dedupe_key", sa.String(length=128), nullable=False),
        sa.Column("awb", sa.String(length=64), nullable=True),
        sa.Column("conversation_id", sa.String(length=64), nullable=True),
        sa.Column("tms_operation_id", sa.Integer(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=64), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tms_operation_id"], ["tms_operations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_outbox_jobs_available_at", "outbox_jobs", ["available_at"], unique=False)
    op.create_index("ix_outbox_jobs_awb", "outbox_jobs", ["awb"], unique=False)
    op.create_index("ix_outbox_jobs_conversation_id", "outbox_jobs", ["conversation_id"], unique=False)
    op.create_index("ix_outbox_jobs_dedupe_key", "outbox_jobs", ["dedupe_key"], unique=True)
    op.create_index("ix_outbox_jobs_status", "outbox_jobs", ["status"], unique=False)
    op.create_index("ix_outbox_jobs_tms_operation_id", "outbox_jobs", ["tms_operation_id"], unique=False)
    op.create_index("ix_outbox_status_available", "outbox_jobs", ["status", "available_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_outbox_status_available", table_name="outbox_jobs")
    op.drop_index("ix_outbox_jobs_tms_operation_id", table_name="outbox_jobs")
    op.drop_index("ix_outbox_jobs_status", table_name="outbox_jobs")
    op.drop_index("ix_outbox_jobs_dedupe_key", table_name="outbox_jobs")
    op.drop_index("ix_outbox_jobs_conversation_id", table_name="outbox_jobs")
    op.drop_index("ix_outbox_jobs_awb", table_name="outbox_jobs")
    op.drop_index("ix_outbox_jobs_available_at", table_name="outbox_jobs")
    op.drop_table("outbox_jobs")

    op.drop_index("ix_tms_operations_status", table_name="tms_operations")
    op.drop_index("ix_tms_operations_idempotency_key", table_name="tms_operations")
    op.drop_index("ix_tms_operations_conversation_id", table_name="tms_operations")
    op.drop_index("ix_tms_operations_awb", table_name="tms_operations")
    op.drop_table("tms_operations")

    op.drop_index("ix_messages_conversation_id", table_name="messages")
    op.drop_table("messages")

    op.drop_index("ix_rate_limit_key_acquired", table_name="rate_limit_entries")
    op.drop_index("ix_rate_limit_entries_key_id", table_name="rate_limit_entries")
    op.drop_index("ix_rate_limit_entries_acquired_at", table_name="rate_limit_entries")
    op.drop_table("rate_limit_entries")

    op.drop_index("ix_timeline_events_awb", table_name="timeline_events")
    op.drop_index("ix_timeline_awb_occurred", table_name="timeline_events")
    op.drop_table("timeline_events")

    op.drop_index("ix_conversations_state", table_name="conversations")
    op.drop_index("ix_conversations_outcome", table_name="conversations")
    op.drop_index("ix_conversations_is_eval", table_name="conversations")
    op.drop_index("ix_conversations_awb", table_name="conversations")
    op.drop_table("conversations")

    op.drop_table("rate_limit_buckets")
    op.drop_table("sync_cursors")

    op.drop_index("ix_audit_logs_event", table_name="audit_logs")
    op.drop_index("ix_audit_logs_correlation_id", table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index("ix_opt_outs_phone_hash", table_name="opt_outs")
    op.drop_index("ix_opt_outs_awb", table_name="opt_outs")
    op.drop_table("opt_outs")

    op.drop_index("ix_shipments_tms_status", table_name="shipments")
    op.drop_index("ix_shipments_tms_key_hash", table_name="shipments")
    op.drop_index("ix_shipments_reason_code", table_name="shipments")
    op.drop_index("ix_shipments_outcome", table_name="shipments")
    op.drop_index("ix_shipments_opted_out", table_name="shipments")
    op.drop_index("ix_shipments_ndr_id", table_name="shipments")
    op.drop_index("ix_shipments_human_takeover", table_name="shipments")
    op.drop_index("ix_shipments_customer_phone_hash", table_name="shipments")
    op.drop_index("ix_shipments_brand", table_name="shipments")
    op.drop_index("ix_shipments_awb", table_name="shipments")
    op.drop_index("ix_shipments_address_city", table_name="shipments")
    op.drop_table("shipments")
