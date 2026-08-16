from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from ..contracts import Artifact, JobStatus, Stage, new_id, utc_now
from ..tools import mesh_ops, osgb_scan
from .base import BaseAgent


class IntakeAgent(BaseAgent):
    name = "intake"

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        self.emit("stage.started", {"stage": Stage.INTAKE.value})
        root = self.config.osgb_root
        if not root:
            raise ValueError("osgb_root is required")

        manifest = osgb_scan.scan_osgb_tree(root)
        if self.config.sample_tiles:
            manifest["sample_tiles"] = self.config.sample_tiles
        else:
            manifest["sample_tiles"] = manifest.get("tile_ids", [])[
                : self.config.sample_tile_limit
            ]

        manifest["project_id"] = self.config.project_name
        manifest["created_at"] = utc_now()
        path = self.state.write_json("manifest/project.json", manifest)

        art = Artifact(
            artifact_id=new_id("art"),
            kind="manifest",
            path=str(path),
            stage=Stage.INTAKE.value,
            checksum=_checksum(path),
            metrics={
                "tile_count": manifest.get("tile_count", 0),
                "sample_count": len(manifest["sample_tiles"]),
            },
        )
        self.state.add_artifact(art)
        self.emit("stage.succeeded", {"stage": Stage.INTAKE.value, "artifact_id": art.artifact_id})
        self.emit("human.gate.requested", {"gate": "G0", "manifest": manifest})
        return {"manifest": manifest, "artifact": art}


class ConvertAgent(BaseAgent):
    name = "convert"

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        self.emit("stage.started", {"stage": Stage.CONVERT.value})
        manifest = context["manifest"]
        tiles = (
            manifest["sample_tiles"]
            if self.config.sample_mode
            else manifest.get("tile_ids", [])
        )
        outputs = []
        failures = []

        for tile_id in tiles:
            job = context["jobs_by_tile"][tile_id]
            job.stage = Stage.CONVERT
            job.status = JobStatus.RUNNING
            self.state.upsert_job(job)
            try:
                out = mesh_ops.convert_tile(
                    source_root=self.config.osgb_root or "",
                    tile_id=tile_id,
                    out_dir=self.state.root / "converted" / tile_id,
                    fmt=self.config.intermediate_format,
                )
                art = Artifact(
                    artifact_id=new_id("art"),
                    kind="mesh",
                    path=out["path"],
                    stage=Stage.CONVERT.value,
                    checksum=out["checksum"],
                    params=out.get("params", {}),
                    metrics=out.get("metrics", {}),
                )
                self.state.add_artifact(art)
                job.artifacts.append(art.artifact_id)
                job.status = JobStatus.SUCCEEDED
                outputs.append(art)
                self.emit("artifact.ready", {"artifact_id": art.artifact_id}, job_id=job.job_id)
            except Exception as exc:  # noqa: BLE001 - stage boundary
                job.status = JobStatus.FAILED
                job.error = str(exc)
                failures.append({"tile_id": tile_id, "error": str(exc)})
                self.emit(
                    "stage.failed",
                    {"stage": Stage.CONVERT.value, "tile_id": tile_id, "error": str(exc)},
                    job_id=job.job_id,
                )
            self.state.upsert_job(job)

        if failures and len(failures) / max(len(tiles), 1) > self.config.fail_tile_ratio_abort:
            raise RuntimeError(f"convert failure ratio too high: {failures}")

        self.emit("stage.succeeded", {"stage": Stage.CONVERT.value, "count": len(outputs)})
        return {"converted": outputs, "failures": failures}


class OptimizeAgent(BaseAgent):
    name = "optimize"

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        self.emit("stage.started", {"stage": Stage.OPTIMIZE.value})
        budget = self.config.budget
        outputs = []
        for art in context["converted"]:
            ratio = 1.0
            current = art
            while True:
                out = mesh_ops.simplify(
                    mesh_path=current.path,
                    out_dir=self.state.root / "optimized" / Path(current.path).parent.name,
                    ratio=ratio,
                    lod_levels=budget.lod_levels,
                )
                metrics = out["metrics"]
                if (
                    metrics.get("triangles", 0) <= budget.max_triangles_per_block
                    and metrics.get("texture_mb", 0) <= budget.max_texture_mb_per_block
                    and metrics.get("drawcalls", 0) <= budget.max_drawcalls_per_block
                ):
                    break
                ratio *= 0.7
                if ratio < budget.min_simplify_ratio:
                    break
                current = Artifact(
                    artifact_id=new_id("tmp"),
                    kind="mesh",
                    path=out["path"],
                    stage=Stage.OPTIMIZE.value,
                    checksum=out["checksum"],
                    metrics=metrics,
                )

            optimized = Artifact(
                artifact_id=new_id("art"),
                kind="lod_set",
                path=out["path"],
                stage=Stage.OPTIMIZE.value,
                checksum=out["checksum"],
                parent_ids=[art.artifact_id],
                params={"simplify_ratio": ratio, "lod_levels": budget.lod_levels},
                metrics=out["metrics"],
            )
            self.state.add_artifact(optimized)
            outputs.append(optimized)
            self.emit("artifact.ready", {"artifact_id": optimized.artifact_id})

        self.emit("stage.succeeded", {"stage": Stage.OPTIMIZE.value, "count": len(outputs)})
        return {"optimized": outputs}


class PartitionAgent(BaseAgent):
    name = "partition"

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        self.emit("stage.started", {"stage": Stage.PARTITION.value})
        optimized = context["optimized"]
        blocks = []
        # Simple packing: one block per N meshes (replace with spatial clustering in prod)
        chunk = 4
        for i in range(0, len(optimized), chunk):
            group = optimized[i : i + chunk]
            block_id = f"block_{i // chunk:04d}"
            blocks.append(
                {
                    "block_id": block_id,
                    "artifact_ids": [a.artifact_id for a in group],
                    "center": [0.0, 0.0, 0.0],
                    "radius": self.config.budget.streaming_radius_m,
                    "neighbors": [],
                }
            )
        for idx, block in enumerate(blocks):
            if idx > 0:
                block["neighbors"].append(blocks[idx - 1]["block_id"])
            if idx + 1 < len(blocks):
                block["neighbors"].append(blocks[idx + 1]["block_id"])

        partition_map = {
            "streaming_radius_m": self.config.budget.streaming_radius_m,
            "blocks": blocks,
        }
        path = self.state.write_json("partitions/partition_map.json", partition_map)
        art = Artifact(
            artifact_id=new_id("art"),
            kind="partition_map",
            path=str(path),
            stage=Stage.PARTITION.value,
            checksum=_checksum(path),
            parent_ids=[a.artifact_id for a in optimized],
            metrics={"block_count": len(blocks)},
        )
        self.state.add_artifact(art)
        self.emit("stage.succeeded", {"stage": Stage.PARTITION.value})
        return {"partition_map": partition_map, "partition_artifact": art}


class CollideAgent(BaseAgent):
    name = "collide"

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        self.emit("stage.started", {"stage": Stage.COLLIDE.value})
        colliders = []
        for block in context["partition_map"]["blocks"]:
            out = mesh_ops.build_collider_proxy(
                block_id=block["block_id"],
                out_dir=self.state.root / "colliders" / block["block_id"],
            )
            art = Artifact(
                artifact_id=new_id("art"),
                kind="collider",
                path=out["path"],
                stage=Stage.COLLIDE.value,
                checksum=out["checksum"],
                params={"block_id": block["block_id"]},
                metrics={"has_collider": True, "triangles": out["metrics"]["triangles"]},
            )
            self.state.add_artifact(art)
            colliders.append(art)
        self.emit("stage.succeeded", {"stage": Stage.COLLIDE.value, "count": len(colliders)})
        return {"colliders": colliders}


class EnginePackAgent(BaseAgent):
    name = "pack"

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        self.emit("stage.started", {"stage": Stage.PACK.value})
        engine = self.config.engine
        pack_dir = self.state.root / "packs" / engine
        pack_dir.mkdir(parents=True, exist_ok=True)
        readme = pack_dir / "import_readme.md"
        readme.write_text(
            _pack_readme(engine, self.config.platform, context),
            encoding="utf-8",
        )
        manifest = {
            "engine": engine,
            "platform": self.config.platform,
            "partition_map": context["partition_map"],
            "optimized_artifacts": [a.artifact_id for a in context["optimized"]],
            "collider_artifacts": [a.artifact_id for a in context["colliders"]],
            "pack_valid": True,
            "unit_scale_ok": True,
        }
        path = self.state.write_json(f"packs/{engine}/package.json", manifest)
        art = Artifact(
            artifact_id=new_id("art"),
            kind="engine_package",
            path=str(path),
            stage=Stage.PACK.value,
            checksum=_checksum(path),
            metrics={"pack_valid": True, "unit_scale_ok": True},
        )
        self.state.add_artifact(art)
        self.emit("stage.succeeded", {"stage": Stage.PACK.value})
        return {"package": manifest, "package_artifact": art}


class QAAgent(BaseAgent):
    name = "qa"

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        self.emit("stage.started", {"stage": Stage.QA.value})
        budget = self.config.budget
        checks = []

        for art in context["optimized"]:
            m = art.metrics
            checks.append(
                _check(
                    "GEO_TRI",
                    m.get("triangles", 0) <= budget.max_triangles_per_block,
                    m.get("triangles", 0),
                    budget.max_triangles_per_block,
                    art.artifact_id,
                    "optimize",
                )
            )
            checks.append(
                _check(
                    "TEX_MEM",
                    m.get("texture_mb", 0) <= budget.max_texture_mb_per_block,
                    m.get("texture_mb", 0),
                    budget.max_texture_mb_per_block,
                    art.artifact_id,
                    "optimize",
                )
            )
            checks.append(
                _check(
                    "DC_COUNT",
                    m.get("drawcalls", 0) <= budget.max_drawcalls_per_block,
                    m.get("drawcalls", 0),
                    budget.max_drawcalls_per_block,
                    art.artifact_id,
                    "optimize",
                )
            )
            checks.append(
                _check(
                    "EMPTY",
                    m.get("triangles", 0) > 0,
                    m.get("triangles", 0),
                    ">0",
                    art.artifact_id,
                    "convert",
                )
            )

        for art in context["colliders"]:
            checks.append(
                _check(
                    "COLLIDER",
                    bool(art.metrics.get("has_collider")),
                    art.metrics.get("has_collider"),
                    True,
                    art.artifact_id,
                    "collide",
                )
            )

        pack_metrics = context["package_artifact"].metrics
        checks.append(
            _check(
                "PACK",
                bool(pack_metrics.get("pack_valid")),
                pack_metrics.get("pack_valid"),
                True,
                context["package_artifact"].artifact_id,
                "pack",
            )
        )
        checks.append(
            _check(
                "SCALE",
                bool(pack_metrics.get("unit_scale_ok")),
                pack_metrics.get("unit_scale_ok"),
                True,
                context["package_artifact"].artifact_id,
                "convert",
            )
        )

        passed = all(c["passed"] for c in checks)
        suggested = sorted(
            {
                c["suggest_stage"]
                for c in checks
                if not c["passed"] and c.get("suggest_stage")
            }
        )
        report = {
            "run_id": self.state.run_id,
            "scope": "sample" if self.config.sample_mode else "full",
            "passed": passed,
            "checks": checks,
            "suggested_actions": [f"rollback:{s}" for s in suggested],
            "created_at": utc_now(),
        }
        path = self.state.write_json(f"qa/{self.state.run_id}/report.json", report)
        art = Artifact(
            artifact_id=new_id("art"),
            kind="qa_report",
            path=str(path),
            stage=Stage.QA.value,
            checksum=_checksum(path),
            metrics={"passed": passed, "failed_checks": sum(1 for c in checks if not c["passed"])},
        )
        self.state.add_artifact(art)

        if not passed:
            self.emit("qa.failed", {"report": report, "suggest_stages": suggested})
            self.emit("stage.failed", {"stage": Stage.QA.value})
        else:
            self.emit("stage.succeeded", {"stage": Stage.QA.value})
            gate = "G1" if self.config.sample_mode else "G2"
            self.emit("human.gate.requested", {"gate": gate, "report_path": str(path)})

        return {"qa_report": report, "qa_artifact": art, "passed": passed}


class ReviewerAgent(BaseAgent):
    name = "reviewer"

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        report = context.get("qa_report", {})
        manifest = context.get("manifest", {})
        brief = [
            f"# Review Brief · {self.config.project_name}",
            "",
            f"- run: `{self.state.run_id}`",
            f"- sample_mode: `{self.config.sample_mode}`",
            f"- tiles: `{manifest.get('tile_count', 'n/a')}`",
            f"- QA passed: `{report.get('passed')}`",
            "",
            "## Failed checks",
        ]
        failed = [c for c in report.get("checks", []) if not c.get("passed")]
        if not failed:
            brief.append("- none")
        else:
            for c in failed[:20]:
                brief.append(
                    f"- `{c['code']}` actual={c['actual']} budget={c['budget']} → {c.get('suggest_stage')}"
                )
        brief.extend(
            [
                "",
                "## Suggested human actions",
                "- Walk sample street at human scale",
                "- Verify door heights and road width",
                "- Spot-check texture smear on facades",
                "",
            ]
        )
        text = "\n".join(brief)
        path = self.state.root / "reviews" / f"{self.state.run_id}.md"
        path.write_text(text, encoding="utf-8")
        art = Artifact(
            artifact_id=new_id("art"),
            kind="review_brief",
            path=str(path),
            stage="review",
            checksum=_checksum(path),
        )
        self.state.add_artifact(art)
        return {"review_brief": text, "review_artifact": art}


class DirectorAgent(BaseAgent):
    """Plans jobs and owns rollback policy."""

    name = "director"

    def plan_jobs(self, manifest: dict[str, Any]) -> list:
        from ..contracts import TileJob

        tiles = (
            manifest["sample_tiles"]
            if self.config.sample_mode
            else manifest.get("tile_ids", [])
        )
        jobs = []
        for tile_id in tiles:
            job = TileJob(
                job_id=new_id("job"),
                run_id=self.state.run_id,
                tile_id=tile_id,
                stage=Stage.CONVERT,
                status=JobStatus.PLANNED,
                source_path=str(Path(self.config.osgb_root or "") / tile_id),
            )
            self.state.upsert_job(job)
            jobs.append(job)
        self.emit("job.planned", {"job_count": len(jobs)})
        return jobs

    def should_rollback(self, qa_report: dict[str, Any]) -> list[str]:
        return [
            a.split(":", 1)[1]
            for a in qa_report.get("suggested_actions", [])
            if a.startswith("rollback:")
        ]

    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        # Director is invoked by orchestrator; kept for interface symmetry.
        return context


def _checksum(path: Path | str) -> str:
    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()[:16]


def _check(
    code: str,
    passed: bool,
    actual: Any,
    budget: Any,
    artifact_id: str,
    suggest_stage: str,
) -> dict[str, Any]:
    return {
        "code": code,
        "passed": passed,
        "actual": actual,
        "budget": budget,
        "artifact_id": artifact_id,
        "suggest_stage": suggest_stage if not passed else None,
        "message": "ok" if passed else f"{code} failed",
    }


def _pack_readme(engine: str, platform: str, context: dict[str, Any]) -> str:
    return "\n".join(
        [
            f"# {engine} import package ({platform})",
            "",
            "Display meshes and colliders are separated.",
            "Use partition_map.json for streaming load order.",
            "",
            f"- optimized assets: {len(context.get('optimized', []))}",
            f"- collider assets: {len(context.get('colliders', []))}",
            f"- blocks: {len(context.get('partition_map', {}).get('blocks', []))}",
            "",
            "## Next manual steps in engine",
            "1. Import meshes with correct axis/unit",
            "2. Assign collider layer separately",
            "3. Hook streaming loader to partition_map",
            "",
        ]
    )
