from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import UniqueConstraint, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class ExternalTargetRecord(Base):
    __tablename__ = "external_targets"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    origin: Mapped[str] = mapped_column(String, unique=True)
    config_json: Mapped[str] = mapped_column(String)
    enabled: Mapped[bool] = mapped_column(default=True)
    revision: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TestPlanRecord(Base):
    __tablename__ = "test_plans"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    objective_type: Mapped[str] = mapped_column(String, nullable=False)
    test_type: Mapped[str] = mapped_column(String, nullable=False)
    # Full validated TestPlan, serialized. Source of truth for what was run.
    plan_json: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TestRunRecord(Base):
    __tablename__ = "test_runs"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("test_plans.id"), nullable=False)
    target_base_url: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    artifact_dir: Mapped[str] = mapped_column(String, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class TestResultRecord(Base):
    __tablename__ = "test_results"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("test_runs.id"), nullable=False, unique=True)
    p50_ms: Mapped[float] = mapped_column(Float, nullable=False)
    # Additive (Session 5): nullable so a row written before this column
    # existed reads back fine (None) -- same pattern as per_endpoint_json
    # below. Absent means "not collected for this run", never backfilled.
    p75_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p90_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p95_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p99_ms: Mapped[float] = mapped_column(Float, nullable=False)
    average_ms: Mapped[float] = mapped_column(Float, nullable=False)
    max_ms: Mapped[float] = mapped_column(Float, nullable=False)
    rps: Mapped[float] = mapped_column(Float, nullable=False)
    total_requests: Mapped[int] = mapped_column(Integer, nullable=False)
    failed_requests: Mapped[int] = mapped_column(Integer, nullable=False)
    error_rate: Mapped[float] = mapped_column(Float, nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    threshold_status: Mapped[str] = mapped_column(String, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    # Additive (endpoint mix + per-endpoint evidence amendment): JSON-serialized
    # list of EndpointMetrics dicts, same pattern as TestPlanRecord.plan_json.
    # Nullable so it never breaks reading a row written before this column
    # existed on a persisted (non-fresh) database.
    per_endpoint_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Additive, same pattern/rationale as per_endpoint_json above.
    threshold_violations_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Additive (Session 5), same pattern/rationale: JSON-serialized
    # {"200": 950, ...} -- only statuses actually observed. Nullable/empty
    # for a row written before this column existed.
    status_codes_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class ComparisonRecord(Base):
    __tablename__ = "performance_comparisons"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    baseline_run_id: Mapped[str] = mapped_column(ForeignKey("test_runs.id"), nullable=False)
    candidate_run_id: Mapped[str] = mapped_column(ForeignKey("test_runs.id"), nullable=False)
    snapshot_json: Mapped[str] = mapped_column(String, nullable=False)


class AnalysisRecord(Base):
    __tablename__ = "performance_analyses"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    subject_id: Mapped[str] = mapped_column(String, nullable=False)
    context: Mapped[str] = mapped_column(String, nullable=False)
    snapshot_json: Mapped[str] = mapped_column(String, nullable=False)


class CampaignRecord(Base):
    __tablename__ = "performance_campaigns"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    config_json: Mapped[str] = mapped_column(String)
    digest: Mapped[str] = mapped_column(String)
    approved_digest: Mapped[Optional[str]] = mapped_column(String)
    state: Mapped[str] = mapped_column(String)
    reason: Mapped[Optional[str]] = mapped_column(String)
    owner: Mapped[Optional[str]] = mapped_column(String)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[float] = mapped_column(Float)
    approved_at: Mapped[Optional[float]] = mapped_column(Float)
    started_at: Mapped[Optional[float]] = mapped_column(Float)
    finished_at: Mapped[Optional[float]] = mapped_column(Float)
    deadline_at: Mapped[Optional[float]] = mapped_column(Float)


class CandidateRecord(Base):
    __tablename__ = "campaign_candidates"
    __table_args__ = (UniqueConstraint("campaign_id", "vus"), UniqueConstraint("campaign_id", "sequence"))

    run_id: Mapped[str] = mapped_column(ForeignKey("test_runs.id"), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("performance_campaigns.id"), index=True)
    vus: Mapped[int] = mapped_column(Integer)
    sequence: Mapped[int] = mapped_column(Integer)
    verdict: Mapped[Optional[str]] = mapped_column(String)
    evidence_error: Mapped[Optional[str]] = mapped_column(String)


class RunApprovalRecord(Base):
    __tablename__ = "run_approvals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    binding: Mapped[str] = mapped_column(String(64), nullable=False)
    approved_by: Mapped[str] = mapped_column(String, nullable=False)
    expires_at: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    run_id: Mapped[Optional[str]] = mapped_column(ForeignKey("test_runs.id"), unique=True)
