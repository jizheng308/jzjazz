# OSGB → Game Scene Agent Framework (OGP)

从原始倾斜摄影 **OSGB** 到可用游戏场景的多 Agent 协作框架：用确定性工具做转换/减面，用 Agent 做排程、调参、质检与人工门禁。

## 快速开始

```bash
cd osgb-game-pipeline
pip install -r requirements.txt
PYTHONPATH=src python -m ogp.orchestrator -c examples/pingyao_sample_job.yaml --auto-approve
```

`--auto-approve` 跳过 G0/G1/G2，适合本地 dry-run。真实生产关闭该开关，在门禁处人工确认。

## 文档

| 文档 | 内容 |
|------|------|
| [docs/architecture.md](docs/architecture.md) | 分层架构、流水线、回退策略 |
| [docs/agents.md](docs/agents.md) | 各 Agent 职责与工具边界 |
| [docs/data-contracts.md](docs/data-contracts.md) | 目录与产物契约 |
| [docs/human-gates.md](docs/human-gates.md) | 人工验收清单 |
| [docs/collaboration.md](docs/collaboration.md) | 协作时序与扩展指南 |

## Agent 一览

```text
Director ──► Intake → Convert → Optimize → Partition → Collide → Pack → QA
                │                                              │
                └── G0 人工范围 ────────────────────────────────┴── G1/G2 抽检
                                         Reviewer 生成人审简报
```

## 设计原则

1. **显示与玩法解耦**：实景网格只做显示；碰撞/触发器单独层。
2. **样板先行**：默认 `sample_mode`，G1 通过后再全量。
3. **工具确定性 + Agent 决策**：转码/减面可缓存复现；LLM 只调参与诊断。
4. **预算驱动**：面数/贴图/DrawCall 超标必须回退 Optimize，禁止静默超标。

## 替换真实工具

当前 `src/ogp/tools/mesh_ops.py` 为可运行 stub（写出 JSON 占位产物）。接入生产时替换为：

- OSGB→glTF：`osgconv` / ContextCapture 导出 / 商业转换链
- 减面：Simplygon / Blender / 自研
- 引擎包：Unity Editor 脚本 / Unreal Python / 3D Tiles 发布

保持工具函数签名不变，Agent 与编排层无需改动。

## 配置

- 默认：`configs/pipeline.default.yaml`
- 示例任务：`examples/pingyao_sample_job.yaml`（修改 `input.osgb_root`）
