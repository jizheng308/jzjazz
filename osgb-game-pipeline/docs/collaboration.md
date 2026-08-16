# 协作时序与扩展

## 一次样板跑通的时序

```text
User                Director           Intake/Convert/...        Tools           Human
  |                    |                      |                    |               |
  |-- submit job ----->|                      |                    |               |
  |                    |-- intake ----------->|-- scan_osgb_tree ->|               |
  |                    |<----- manifest ------|                    |               |
  |                    |--------------- G0 request ------------------------------->|
  |                    |<-------------- G0 approve -------------------------------|
  |                    |-- plan tile jobs                                         |
  |                    |-- convert/optimize (parallel per tile) -->| convert/simplify
  |                    |-- partition/collide/pack ---------------->|               |
  |                    |-- QA ------------------------------------>| check_metrics |
  |                    |-- Reviewer brief                                         |
  |                    |--------------- G1 request ------------------------------->|
  |                    |<-------------- G1 approve -------------------------------|
  |<--- package -------|                                                      |
```

## 失败协作

```text
QAAgent --qa.failed{code, suggest_stage}--> Director
Director --tighten budget / retry stage--> OptimizeAgent (or Convert/Collide)
retries exhausted --> ReviewerAgent --> Human Gate escalate
```

## 推荐进程拓扑

| 部署 | 说明 |
|------|------|
| 单机 MVP | 本仓库 Orchestrator 进程内 EventBus |
| 团队版 | Director 服务 + Worker 池（按 Tile 拉取任务）+ 对象存储 |
| 有 LLM | Director/Reviewer/失败诊断接模型 API；Stage 工具仍本地/集群跑 |

## 扩展新 Stage

1. 在 `Stage` 枚举增加阶段名  
2. 实现 `BaseAgent.run`  
3. 在 `Orchestrator.run` DAG 中挂接  
4. 如需质检，在 `configs/quality_gates.yaml` 增加检查码  

## 扩展新引擎

实现 Pack 适配逻辑（可继续放在 `EnginePackAgent` 内按 `config.engine` 分支，或拆 `adapters/unity.py` 等），输出统一 `engine_package` Artifact。
