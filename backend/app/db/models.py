from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Shipment(Base):
    __tablename__ = "shipments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    awb: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    ndr_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    brand: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    courier_remark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attempt_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    payment_mode: Mapped[str] = mapped_column(String(32), default="COD", nullable=False)
    cod_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    items_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)

    customer_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    customer_phone_masked: Mapped[str | None] = mapped_column(String(32), nullable=True)
    customer_phone_hash: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    preferred_language: Mapped[str | None] = mapped_column(String(16), nullable=True)

    address_line1: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_landmark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_city: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    address_pincode: Mapped[str | None] = mapped_column(String(16), nullable=True)

    tms_status: Mapped[str] = mapped_column(String(48), default="NDR", index=True, nullable=False)
    next_attempt_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    next_attempt_slot: Mapped[str | None] = mapped_column(String(16), nullable=True)
    payment_link: Mapped[str | None] = mapped_column(String(512), nullable=True)

    opted_out: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    human_takeover: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)

    tms_key_hash: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    tms_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    conversations: Mapped[list[Conversation]] = relationship(
        back_populates="shipment", cascade="all, delete-orphan"
    )
    timeline_events: Mapped[list[TimelineEvent]] = relationship(
        back_populates="shipment", cascade="all, delete-orphan"
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    awb: Mapped[str] = mapped_column(
        String(64), ForeignKey("shipments.awb", ondelete="CASCADE"), index=True, nullable=False
    )
    channel: Mapped[str] = mapped_column(String(32), default="whatsapp_web", nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    state: Mapped[str] = mapped_column(String(48), default="GREETING", index=True, nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)

    pending_action_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    collected_data_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    reminder_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    human_takeover: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    takeover_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    is_eval: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)

    tms_key_hash: Mapped[str | None] = mapped_column(String(32), nullable=True)
    tms_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    shipment: Mapped[Shipment] = relationship(back_populates="conversations")
    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.id"
    )
    tms_operations: Mapped[list[TmsOperation]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="TmsOperation.id"
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(24), nullable=False)  # agent | customer | human_ops | system
    text: Mapped[str] = mapped_column(Text, nullable=False)
    redacted_text: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class TmsOperation(Base):
    __tablename__ = "tms_operations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idempotency_key: Mapped[str] = mapped_column(String(96), unique=True, index=True, nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="SET NULL"), index=True, nullable=True
    )
    awb: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    action_type: Mapped[str] = mapped_column(String(48), nullable=False)
    endpoint_path: Mapped[str] = mapped_column(String(160), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    status: Mapped[str] = mapped_column(
        String(32), default="pending", index=True, nullable=False
    )  # pending | in_flight | succeeded | ambiguous | reconciled_succeeded | reconciled_not_applied | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    conversation: Mapped[Conversation | None] = relationship(back_populates="tms_operations")


class TimelineEvent(Base):
    __tablename__ = "timeline_events"
    __table_args__ = (
        Index("ix_timeline_awb_occurred", "awb", "occurred_at"),
        UniqueConstraint("awb", "source", "event_type", "detail", "occurred_at", name="uq_timeline_dedupe"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    awb: Mapped[str] = mapped_column(
        String(64), ForeignKey("shipments.awb", ondelete="CASCADE"), index=True, nullable=False
    )
    conversation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(24), nullable=False)  # tms | agent | ops | system
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    shipment: Mapped[Shipment] = relationship(back_populates="timeline_events")


class OptOut(Base):
    __tablename__ = "opt_outs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    phone_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    awb: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    reason: Mapped[str] = mapped_column(String(128), default="customer_stop", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    event: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(48), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SyncCursor(Base):
    __tablename__ = "sync_cursors"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class OutboxJob(Base):
    __tablename__ = "outbox_jobs"
    __table_args__ = (Index("ix_outbox_status_available", "status", "available_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_type: Mapped[str] = mapped_column(String(48), default="tms_write", nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    awb: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="SET NULL"), index=True, nullable=True
    )
    tms_operation_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("tms_operations.id", ondelete="SET NULL"), index=True, nullable=True
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"

    key_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class RateLimitEntry(Base):
    __tablename__ = "rate_limit_entries"
    __table_args__ = (Index("ix_rate_limit_key_acquired", "key_id", "acquired_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("rate_limit_buckets.key_id", ondelete="CASCADE"), index=True, nullable=False
    )
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)


class BrandPolicy(Base):
    __tablename__ = "brand_policies"

    brand: Mapped[str] = mapped_column(String(128), primary_key=True)
    default_language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    allowed_slots_json: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: ["morning", "afternoon", "evening"], nullable=False
    )
    reminder_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
