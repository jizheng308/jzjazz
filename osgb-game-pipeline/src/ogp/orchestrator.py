from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import yaml

from .agents import (
    CollideAgent,
    ConvertAgent,
    DirectorAgent,
    EnginePackAgent,
    IntakeAgent,
    OptimizeAgent,
    PartitionAgent,
    QAAgent,
    ReviewerAgent,
)
from .bus import EventBus
from .contracts import Budget, JobStatus, PipelineConfig, new_id
from .state import RunState, ensure_workspace


def load_config(path: str | Path) -> PipelineConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    # Support shallow "extends"
    if "extends" in raw:
        base_path = (Path(path).parent / raw["extends"]).resolve()
        base = yaml.safe_load(base_path.read_text(encoding="utf-8"))
        raw = _deep_merge(base, {k: v for k, v in raw.items() if k != "extends"})

    budget_raw = raw.get("budget", {})
    budget = Budget(
        max_triangles_per_block=int(budget_raw.get("max_triangles_per_block", 500000)),
        max_texture_mb_per_block=float(budget_raw.get("max_texture_mb_per_block", 128)),
        max_drawcalls_per_block=int(budget_raw.get("max_drawcalls_per_block", 80)),
        lod_levels=list(budget_raw.get("lod_levels", [1.0, 0.35, 0.12])),
        streaming_radius_m=float(budget_raw.get("streaming_radius_m", 120)),
        min_simplify_ratio=float(budget_raw.get("min_simplify_ratio", 0.05)),
    )
    project = raw.get("project", {})
    inp = raw.get("input", {})
    target = raw.get("target", {})
    orch = raw.get("orchestration", {})
    gates = raw.get("gates", {})

    return PipelineConfig(
        project_name=project.get("name", "ogp-project"),
        workspace=project.get("workspace", "./workspace-run"),
        osgb_root=inp.get("osgb_root"),
        sample_mode=bool(inp.get("sample_mode", True)),
        sample_tile_limit=int(inp.get("sample_tile_limit", 8)),
        sample_tiles=list(inp.get("sample_tiles") or []),
        engine=target.get("engine", "unity"),
        platform=target.get("platform", "pc"),
        intermediate_format=target.get("intermediate_format", "gltf"),
        budget=budget,
        max_parallel_tiles=int(orch.get("max_parallel_tiles", 4)),
        max_retries=int(orch.get("max_retries", 3)),
        fail_tile_ratio_abort=float(orch.get("fail_tile_ratio_abort", 0.05)),
        auto_approve_gates=bool(gates.get("auto_approve_gates", False)),
    )


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Orchestrator:
    """Director-led DAG runner with human gates and QA rollback hooks."""

    def __init__(self, config: PipelineConfig) -> None:
        self.config = config
        self.workspace = ensure_workspace(config)
        self.run_id = new_id("run")
        self.state = RunState(self.workspace, self.run_id)
        self.bus = EventBus()
        self.bus.on("*", self._log_event)

        self.director = DirectorAgent(config, self.state, self.bus)
        self.intake = IntakeAgent(config, self.state, self.bus)
        self.convert = ConvertAgent(config, self.state, self.bus)
        self.optimize = OptimizeAgent(config, self.state, self.bus)
        self.partition = PartitionAgent(config, self.state, self.bus)
        self.collide = CollideAgent(config, self.state, self.bus)
        self.pack = EnginePackAgent(config, self.state, self.bus)
        self.qa = QAAgent(config, self.state, self.bus)
        self.reviewer = ReviewerAgent(config, self.state, self.bus)

    def _log_event(self, event) -> None:  # noqa: ANN001
        line = f"{event.ts} {event.name} {event.payload}\n"
        (self.state.logs / "events.log").open("a", encoding="utf-8").write(line)

    def _approve_gate(self, gate_id: str, auto: bool = False) -> None:
        from .contracts import Event

        self.state.gate(gate_id, True, note="auto-approved" if auto else "approved")
        self.bus.emit(
            Event(
                name="human.gate.approved",
                run_id=self.run_id,
                payload={"gate": gate_id, "auto": auto},
            )
        )

    def _await_gate(self, gate_id: str) -> None:
        if self.config.auto_approve_gates:
            self._approve_gate(gate_id, auto=True)
            return
        self.state.set_status(JobStatus.AWAITING_HUMAN)
        raise SystemExit(
            f"Human gate {gate_id} required. "
            f"Re-run with --auto-approve for dry-run, "
            f"or approve via state and resume (run_id={self.run_id})."
        )

    def run(self) -> dict[str, Any]:
        from .contracts import Event

        self.state.set_status(JobStatus.RUNNING)
        context: dict[str, Any] = {}

        # 1) Intake + G0
        context.update(self.intake.run(context))
        self._await_gate("G0")

        # 2) Plan tile jobs
        jobs = self.director.plan_jobs(context["manifest"])
        context["jobs"] = jobs
        context["jobs_by_tile"] = {j.tile_id: j for j in jobs}

        # 3-7) Stages with limited QA rollback on optimize
        retries = 0
        while True:
            context.update(self.convert.run(context))
            context.update(self.optimize.run(context))
            context.update(self.partition.run(context))
            context.update(self.collide.run(context))
            context.update(self.pack.run(context))
            context.update(self.qa.run(context))
            context.update(self.reviewer.run(context))

            if context["passed"]:
                break

            rollback = self.director.should_rollback(context["qa_report"])
            retries += 1
            if retries > self.config.max_retries or not rollback:
                self.state.set_status(JobStatus.FAILED)
                self.bus.emit(
                    Event(
                        name="run.completed",
                        run_id=self.run_id,
                        payload={"status": "failed", "retries": retries},
                    )
                )
                return {
                    "run_id": self.run_id,
                    "status": "failed",
                    "qa_report": context["qa_report"],
                    "workspace": str(self.workspace),
                }

            # Budget tightening for next optimize pass
            if "optimize" in rollback:
                self.config.budget.max_triangles_per_block = int(
                    self.config.budget.max_triangles_per_block * 0.85
                )
                self.config.budget.max_texture_mb_per_block *= 0.85
                self.config.budget.max_drawcalls_per_block = max(
                    8, int(self.config.budget.max_drawcalls_per_block * 0.85)
                )

        # Final human gate
        gate = "G1" if self.config.sample_mode else "G2"
        self._await_gate(gate)

        self.state.set_status(JobStatus.SUCCEEDED)
        self.bus.emit(
            Event(
                name="run.completed",
                run_id=self.run_id,
                payload={"status": "succeeded"},
            )
        )
        return {
            "run_id": self.run_id,
            "status": "succeeded",
            "qa_report": context["qa_report"],
            "package": context.get("package"),
            "review": context.get("review_brief"),
            "workspace": str(self.workspace),
        }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="OSGB → Game Scene Agent Pipeline")
    parser.add_argument(
        "-c",
        "--config",
        default="examples/pingyao_sample_job.yaml",
        help="Path to job YAML",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="Skip human gates (dry-run / CI)",
    )
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    if args.auto_approve:
        cfg.auto_approve_gates = True

    result = Orchestrator(cfg).run()
    print(yaml.safe_dump(result, allow_unicode=True, sort_keys=False))


if __name__ == "__main__":
    main()
