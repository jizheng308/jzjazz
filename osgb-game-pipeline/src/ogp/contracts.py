from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


class Stage(str, Enum):
    INTAKE = "intake"
    CONVERT = "convert"
    OPTIMIZE = "optimize"
    PARTITION = "partition"
    COLLIDE = "collide"
    PACK = "pack"
    QA = "qa"


class JobStatus(str, Enum):
    PENDING = "pending"
    PLANNED = "planned"
    RUNNING = "running"
    AWAITING_HUMAN = "awaiting_human"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


STAGE_ORDER = [
    Stage.INTAKE,
    Stage.CONVERT,
    Stage.OPTIMIZE,
    Stage.PARTITION,
    Stage.COLLIDE,
    Stage.PACK,
    Stage.QA,
]


@dataclass
class Budget:
    max_triangles_per_block: int = 500_000
    max_texture_mb_per_block: float = 128.0
    max_drawcalls_per_block: int = 80
    lod_levels: list[float] = field(default_factory=lambda: [1.0, 0.35, 0.12])
    streaming_radius_m: float = 120.0
    min_simplify_ratio: float = 0.05


@dataclass
class PipelineConfig:
    project_name: str
    workspace: str
    osgb_root: str | None
    sample_mode: bool = True
    sample_tile_limit: int = 8
    sample_tiles: list[str] = field(default_factory=list)
    engine: str = "unity"
    platform: str = "pc"
    intermediate_format: str = "gltf"
    budget: Budget = field(default_factory=Budget)
    max_parallel_tiles: int = 4
    max_retries: int = 3
    fail_tile_ratio_abort: float = 0.05
    auto_approve_gates: bool = False


@dataclass
class Artifact:
    artifact_id: str
    kind: str
    path: str
    stage: str
    checksum: str
    parent_ids: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass
class TileJob:
    job_id: str
    run_id: str
    tile_id: str
    stage: Stage
    status: JobStatus = JobStatus.PENDING
    source_path: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)
    retries: int = 0
    error: str | None = None


@dataclass
class Event:
    name: str
    run_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    ts: str = field(default_factory=utc_now)
    job_id: str | None = None
