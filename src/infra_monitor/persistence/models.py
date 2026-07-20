"""Relational SQLAlchemy models for metrics, checks, and alert history."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class HostRecord(Base):
    __tablename__ = "hosts"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    hostname: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    os_name: Mapped[str] = mapped_column(String(128), nullable=False)
    os_version: Mapped[str] = mapped_column(String(128), nullable=False)
    kernel_release: Mapped[str] = mapped_column(String(255), nullable=False)
    architecture: Mapped[str] = mapped_column(String(64), nullable=False)
    boot_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    runs: Mapped[list[CollectionRunRecord]] = relationship(back_populates="host")


class CollectionRunRecord(Base):
    __tablename__ = "collection_runs"
    __table_args__ = (
        CheckConstraint("status IN ('success', 'partial', 'failed')", name="ck_run_status"),
        CheckConstraint("duration_ms >= 0", name="ck_run_duration"),
        Index("ix_collection_runs_host_sampled", "host_id", text("sampled_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    host_id: Mapped[UUID] = mapped_column(ForeignKey("hosts.id"), nullable=False)
    sampled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    collector_version: Mapped[str] = mapped_column(String(32), nullable=False)
    error_summary: Mapped[str | None] = mapped_column(Text)

    host: Mapped[HostRecord] = relationship(back_populates="runs")
    system_metric: Mapped[SystemMetricRecord | None] = relationship(
        back_populates="run", cascade="all, delete-orphan", uselist=False
    )
    disks: Mapped[list[DiskMetricRecord]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    services: Mapped[list[ServiceCheckRecord]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    networks: Mapped[list[NetworkCheckRecord]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class SystemMetricRecord(Base):
    __tablename__ = "system_metrics"
    __table_args__ = (
        CheckConstraint("cpu_usage_percent BETWEEN 0 AND 100", name="ck_cpu_percent"),
        CheckConstraint("memory_usage_percent BETWEEN 0 AND 100", name="ck_memory_percent"),
        CheckConstraint("swap_usage_percent BETWEEN 0 AND 100", name="ck_swap_percent"),
    )

    run_id: Mapped[int] = mapped_column(
        ForeignKey("collection_runs.id", ondelete="CASCADE"), primary_key=True
    )
    cpu_usage_percent: Mapped[float | None] = mapped_column(Float)
    load_1: Mapped[float | None] = mapped_column(Float)
    load_5: Mapped[float | None] = mapped_column(Float)
    load_15: Mapped[float | None] = mapped_column(Float)
    logical_cpu_count: Mapped[int | None] = mapped_column(Integer)
    cpu_state: Mapped[str | None] = mapped_column(String(16))
    load_state: Mapped[str | None] = mapped_column(String(16))
    memory_total_bytes: Mapped[int | None] = mapped_column(BigInteger)
    memory_available_bytes: Mapped[int | None] = mapped_column(BigInteger)
    memory_used_bytes: Mapped[int | None] = mapped_column(BigInteger)
    memory_usage_percent: Mapped[float | None] = mapped_column(Float)
    memory_state: Mapped[str | None] = mapped_column(String(16))
    swap_total_bytes: Mapped[int | None] = mapped_column(BigInteger)
    swap_used_bytes: Mapped[int | None] = mapped_column(BigInteger)
    swap_usage_percent: Mapped[float | None] = mapped_column(Float)
    swap_state: Mapped[str | None] = mapped_column(String(16))
    uptime_seconds: Mapped[int | None] = mapped_column(BigInteger)
    network_bytes_sent: Mapped[int | None] = mapped_column(BigInteger)
    network_bytes_received: Mapped[int | None] = mapped_column(BigInteger)

    run: Mapped[CollectionRunRecord] = relationship(back_populates="system_metric")


class DiskMetricRecord(Base):
    __tablename__ = "disk_metrics"
    __table_args__ = (
        UniqueConstraint("run_id", "mount_point", name="uq_disk_run_mount"),
        CheckConstraint("usage_percent BETWEEN 0 AND 100", name="ck_disk_percent"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id", ondelete="CASCADE"))
    mount_point: Mapped[str] = mapped_column(String(1024), nullable=False)
    device: Mapped[str | None] = mapped_column(String(1024))
    total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    free_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    usage_percent: Mapped[float] = mapped_column(Float, nullable=False)
    usage_state: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    free_state: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")

    run: Mapped[CollectionRunRecord] = relationship(back_populates="disks")


class ServiceCheckRecord(Base):
    __tablename__ = "service_checks"
    __table_args__ = (UniqueConstraint("run_id", "service_name", name="uq_service_run_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id", ondelete="CASCADE"))
    service_name: Mapped[str] = mapped_column(String(255), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)

    run: Mapped[CollectionRunRecord] = relationship(back_populates="services")


class NetworkCheckRecord(Base):
    __tablename__ = "network_checks"
    __table_args__ = (
        UniqueConstraint("run_id", "target_name", name="uq_network_run_target"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id", ondelete="CASCADE"))
    target_name: Mapped[str] = mapped_column(String(64), nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    check_type: Mapped[str] = mapped_column(String(16), nullable=False)
    port: Mapped[int | None] = mapped_column(Integer)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)

    run: Mapped[CollectionRunRecord] = relationship(back_populates="networks")


class AlertRecord(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint("severity IN ('warning', 'critical')", name="ck_alert_severity"),
        CheckConstraint(
            "status IN ('pending', 'open', 'recovering', 'resolved')", name="ck_alert_status"
        ),
        Index("ix_alert_host_status_seen", "host_id", "status", text("last_seen_at DESC")),
        Index(
            "uq_alert_active_fingerprint",
            "fingerprint",
            unique=True,
            postgresql_where=text("status <> 'resolved'"),
            sqlite_where=text("status <> 'resolved'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    host_id: Mapped[UUID] = mapped_column(ForeignKey("hosts.id"), nullable=False)
    last_run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id"), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(512), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(128), nullable=False)
    current_value: Mapped[float | None] = mapped_column(Float)
    threshold_value: Mapped[float | None] = mapped_column(Float)
    breach_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    recovery_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message: Mapped[str] = mapped_column(Text, nullable=False)

    events: Mapped[list[AlertEventRecord]] = relationship(
        back_populates="alert", cascade="all, delete-orphan"
    )


class AlertEventRecord(Base):
    __tablename__ = "alert_events"
    __table_args__ = (Index("ix_alert_events_alert_time", "alert_id", text("occurred_at DESC")),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_severity: Mapped[str | None] = mapped_column(String(16))
    to_severity: Mapped[str | None] = mapped_column(String(16))
    observed_value: Mapped[float | None] = mapped_column(Float)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    alert: Mapped[AlertRecord] = relationship(back_populates="events")
