from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .contracts import Artifact, JobStatus, PipelineConfig, TileJob, utc_now


class RunState:
    """Filesystem-backed run state for resume and audit."""

    def __init__(self, workspace: Path, run_id: str) -> None:
        self.workspace = workspace
        self.run_id = run_id
        self.root = workspace / "work"
        self.logs = workspace / "logs" / run_id
        self.cache = workspace / "cache" / "tool_calls"
        for path in (
            self.root / "manifest",
            self.root / "converted",
            self.root / "optimized",
            self.root / "partitions",
            self.root / "colliders",
            self.root / "packs",
            self.root / "qa" / run_id,
            self.root / "reviews",
            self.logs,
            self.cache,
        ):
            path.mkdir(parents=True, exist_ok=True)

        self.jobs: dict[str, TileJob] = {}
        self.artifacts: dict[str, Artifact] = {}
        self.meta: dict[str, Any] = {
            "run_id": run_id,
            "created_at": utc_now(),
            "status": JobStatus.PENDING.value,
            "gates": {},
        }

    def set_status(self, status: JobStatus) -> None:
        self.meta["status"] = status.value
        self.flush()

    def upsert_job(self, job: TileJob) -> None:
        self.jobs[job.job_id] = job
        self.flush()

    def add_artifact(self, artifact: Artifact) -> None:
        self.artifacts[artifact.artifact_id] = artifact
        self.flush()

    def gate(self, gate_id: str, approved: bool, note: str = "") -> None:
        self.meta["gates"][gate_id] = {
            "approved": approved,
            "note": note,
            "ts": utc_now(),
        }
        self.flush()

    def flush(self) -> None:
        payload = {
            "meta": self.meta,
            "jobs": {k: _job_to_dict(v) for k, v in self.jobs.items()},
            "artifacts": {k: v.__dict__ for k, v in self.artifacts.items()},
        }
        path = self.logs / "state.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def write_json(self, rel: str, data: dict[str, Any]) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return path


def _job_to_dict(job: TileJob) -> dict[str, Any]:
    return {
        "job_id": job.job_id,
        "run_id": job.run_id,
        "tile_id": job.tile_id,
        "stage": job.stage.value,
        "status": job.status.value,
        "source_path": job.source_path,
        "params": job.params,
        "artifacts": job.artifacts,
        "retries": job.retries,
        "error": job.error,
    }


def ensure_workspace(cfg: PipelineConfig) -> Path:
    path = Path(cfg.workspace).resolve()
    (path / "input" / "osgb").mkdir(parents=True, exist_ok=True)
    return path
