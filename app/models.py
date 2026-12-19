from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="auditor")  # 'admin' | 'auditor'
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    sources = relationship("Source", back_populates="owner")
    benchmark_runs = relationship("BenchmarkRun", back_populates="user")
    audit_logs = relationship("AuditLog", back_populates="user")


class Source(Base):
    __tablename__ = "sources"

    id = Column(Integer, primary_key=True, index=True)
    path = Column(String(1024), nullable=False)
    label = Column(String(128), nullable=False)
    device_type = Column(String(64), nullable=False, default="SSD")  # SSD / USB-Flash / HDD
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scanned_at = Column(DateTime, nullable=True)

    owner = relationship("User", back_populates="sources")
    fs_objects = relationship("FSObject", back_populates="source", cascade="all, delete-orphan")
    metrics = relationship("Metric", back_populates="source", cascade="all, delete-orphan")
    backups = relationship("Backup", back_populates="source", cascade="all, delete-orphan")
    datasets = relationship("Dataset", back_populates="source")


class FSObject(Base):
    __tablename__ = "fs_objects"

    id = Column(Integer, primary_key=True, index=True)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=False, index=True)
    path = Column(String(1024), nullable=False)
    name = Column(String(255), nullable=False, index=True)
    type = Column(String(16), nullable=False, default="file")  # 'file' | 'dir'
    size = Column(BigInteger, nullable=False, default=0)
    owner = Column(String(128), nullable=True, default="unknown")
    created_at = Column(DateTime, nullable=True)
    modified_at = Column(DateTime, nullable=True)
    accessed_at = Column(DateTime, nullable=True)
    sha256 = Column(String(64), nullable=True, index=True)
    archived = Column(Boolean, default=False, nullable=False)

    source = relationship("Source", back_populates="fs_objects")


class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    path = Column(String(1024), nullable=False)
    total_size = Column(BigInteger, nullable=False, default=0)
    object_count = Column(Integer, nullable=False, default=0)
    depth = Column(Integer, nullable=False, default=2)
    generated = Column(Boolean, nullable=False, default=True)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    source = relationship("Source", back_populates="datasets")
    benchmark_runs = relationship("BenchmarkRun", back_populates="dataset", cascade="all, delete-orphan")


class BenchmarkRun(Base):
    __tablename__ = "benchmark_runs"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("datasets.id"), nullable=False, index=True)
    device = Column(String(64), nullable=False, default="SSD")
    operation = Column(String(16), nullable=False)  # 'scan' | 'copy' | 'hash'
    repeats = Column(Integer, nullable=False, default=3)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    status = Column(String(20), nullable=False, default="queued")  # queued | running | completed | failed
    median_duration_s = Column(Float, nullable=True)
    median_throughput_mb_s = Column(Float, nullable=True)
    median_objects_per_s = Column(Float, nullable=True)
    error_message = Column(Text, nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    dataset = relationship("Dataset", back_populates="benchmark_runs")
    user = relationship("User", back_populates="benchmark_runs")
    measurements = relationship("Measurement", back_populates="run", cascade="all, delete-orphan")


class Measurement(Base):
    __tablename__ = "measurements"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("benchmark_runs.id"), nullable=False, index=True)
    repeat_no = Column(Integer, nullable=False)
    duration_s = Column(Float, nullable=False)
    throughput_mb_s = Column(Float, nullable=False)
    objects_per_s = Column(Float, nullable=False)

    run = relationship("BenchmarkRun", back_populates="measurements")


class Metric(Base):
    __tablename__ = "metrics"

    id = Column(Integer, primary_key=True, index=True)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=False, index=True)
    calculated_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    total_objects = Column(Integer, nullable=False, default=0)
    total_size_bytes = Column(BigInteger, nullable=False, default=0)
    objects_per_gb = Column(Float, nullable=False, default=0.0)
    slowdown_k = Column(Float, nullable=False, default=1.0)
    dup_share = Column(Float, nullable=False, default=0.0)
    dark_share = Column(Float, nullable=False, default=0.0)
    quality_issues_share = Column(Float, nullable=False, default=0.0)
    index_value = Column(Float, nullable=False, default=100.0)  # 0..100 (выше = экологичнее)
    toxicity_value = Column(Float, nullable=False, default=0.0)  # 0..1 по Абашину
    weights_json = Column(Text, nullable=False, default="{}")
    cost_rub_year = Column(Float, nullable=False, default=0.0)
    energy_kwh_year = Column(Float, nullable=False, default=0.0)
    excess_cost_rub_year = Column(Float, nullable=False, default=0.0)
    excess_energy_kwh_year = Column(Float, nullable=False, default=0.0)

    source = relationship("Source", back_populates="metrics")
    recommendations = relationship("Recommendation", back_populates="metric", cascade="all, delete-orphan")


class Recommendation(Base):
    __tablename__ = "recommendations"

    id = Column(Integer, primary_key=True, index=True)
    metrics_id = Column(Integer, ForeignKey("metrics.id"), nullable=False, index=True)
    category = Column(String(32), nullable=False, default="general")
    text = Column(Text, nullable=False)
    expected_gain_mb = Column(BigInteger, nullable=False, default=0)
    expected_speedup = Column(Float, nullable=False, default=1.0)

    metric = relationship("Metric", back_populates="recommendations")


class Backup(Base):
    __tablename__ = "backups"

    id = Column(Integer, primary_key=True, index=True)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="full")  # 'full' | 'incremental'
    path = Column(String(1024), nullable=False)
    checksum = Column(String(64), nullable=False)
    size_bytes = Column(BigInteger, nullable=False, default=0)
    files_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    verified = Column(Boolean, nullable=False, default=True)
    parent_backup_id = Column(Integer, ForeignKey("backups.id"), nullable=True)

    source = relationship("Source", back_populates="backups")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String(64), nullable=False)
    object_type = Column(String(64), nullable=False)
    object_id = Column(Integer, nullable=True)
    details = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="audit_logs")


class RetentionRule(Base):
    __tablename__ = "retention_rules"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    extension_pattern = Column(String(64), nullable=False, default="*")  # e.g. ".log,.tmp" or "*"
    max_inactive_days = Column(Integer, nullable=False, default=180)
    action = Column(String(16), nullable=False, default="archive")  # 'archive' | 'delete'
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
