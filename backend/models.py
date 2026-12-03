"""ORM models - mirror database/schema.sql exactly."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (Boolean, DateTime, Float, ForeignKey, Integer, SmallInteger, String, Text, func)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    full_name: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="operator")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    short_name: Mapped[str] = mapped_column(String(60))
    area: Mapped[str | None] = mapped_column(String(120))
    category: Mapped[str | None] = mapped_column(String(30))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    centres: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    departments: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    general_er: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ambulances: Mapped[list["Ambulance"]] = relationship(back_populates="hospital", order_by="Ambulance.id")


class Ambulance(Base):
    __tablename__ = "ambulances"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id", ondelete="CASCADE"))
    unit_type: Mapped[str] = mapped_column(String(5), default="BLS")
    status: Mapped[str] = mapped_column(String(20), default="available")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    hospital: Mapped[Hospital] = relationship(back_populates="ambulances")


class Emergency(Base):
    __tablename__ = "emergencies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    area_name: Mapped[str | None] = mapped_column(String(200))
    road_name: Mapped[str | None] = mapped_column(String(160))
    emergency_type: Mapped[str] = mapped_column(String(30))
    priority: Mapped[str] = mapped_column(String(3))
    description: Mapped[str | None] = mapped_column(Text)
    flags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    ai_type: Mapped[str | None] = mapped_column(String(30))
    ai_confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="dispatched")
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatches: Mapped[list["Dispatch"]] = relationship(back_populates="emergency", order_by="Dispatch.id")


class Dispatch(Base):
    __tablename__ = "dispatches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    emergency_id: Mapped[int] = mapped_column(ForeignKey("emergencies.id", ondelete="CASCADE"))
    ambulance_id: Mapped[int | None] = mapped_column(ForeignKey("ambulances.id", ondelete="SET NULL"))
    base_hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id", ondelete="SET NULL"))
    destination_hospital_id: Mapped[int | None] = mapped_column(ForeignKey("hospitals.id", ondelete="SET NULL"))
    algorithm: Mapped[str] = mapped_column(String(20))
    optimize: Mapped[str] = mapped_column(String(10), default="time")
    traffic_level: Mapped[str | None] = mapped_column(String(10))
    distance_to_scene_m: Mapped[float | None] = mapped_column(Float)
    eta_to_scene_s: Mapped[float | None] = mapped_column(Float)
    distance_to_hospital_m: Mapped[float | None] = mapped_column(Float)
    eta_to_hospital_s: Mapped[float | None] = mapped_column(Float)
    nodes_explored: Mapped[int | None] = mapped_column(Integer)
    route_to_scene: Mapped[dict | None] = mapped_column(JSONB)
    route_to_hospital: Mapped[dict | None] = mapped_column(JSONB)
    hospital_ranking: Mapped[list | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="dispatched")
    sim_phase: Mapped[int] = mapped_column(SmallInteger, default=0)
    sim_progress_s: Mapped[float] = mapped_column(Float, default=0)
    actual_to_scene_s: Mapped[float | None] = mapped_column(Float)
    actual_to_hospital_s: Mapped[float | None] = mapped_column(Float)
    reroute_count: Mapped[int] = mapped_column(Integer, default=0)
    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    arrived_scene_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_hospital_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emergency: Mapped[Emergency] = relationship(back_populates="dispatches")
    ambulance: Mapped[Ambulance | None] = relationship()
    base_hospital: Mapped[Hospital | None] = relationship(foreign_keys=[base_hospital_id])
    destination_hospital: Mapped[Hospital | None] = relationship(foreign_keys=[destination_hospital_id])


class AgentLog(Base):
    __tablename__ = "agent_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    emergency_id: Mapped[int] = mapped_column(ForeignKey("emergencies.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    agent: Mapped[str] = mapped_column(String(40))
    agent_type: Mapped[str | None] = mapped_column(String(60))
    step: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AlgorithmRun(Base):
    __tablename__ = "algorithm_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dispatch_id: Mapped[int | None] = mapped_column(ForeignKey("dispatches.id", ondelete="CASCADE"))
    leg: Mapped[str] = mapped_column(String(20))
    algorithm: Mapped[str] = mapped_column(String(20))
    cost: Mapped[float | None] = mapped_column(Float)
    distance_m: Mapped[float | None] = mapped_column(Float)
    duration_s: Mapped[float | None] = mapped_column(Float)
    nodes_expanded: Mapped[int] = mapped_column(Integer)
    nodes_generated: Mapped[int] = mapped_column(Integer)
    max_frontier: Mapped[int] = mapped_column(Integer)
    runtime_ms: Mapped[float] = mapped_column(Float)
    path_edges: Mapped[int] = mapped_column(Integer)
    is_optimal: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RoadBlock(Base):
    __tablename__ = "road_blocks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    segment_id: Mapped[int] = mapped_column(Integer)
    edge_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    road_name: Mapped[str | None] = mapped_column(String(160))
    reason: Mapped[str | None] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
