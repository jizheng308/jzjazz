# OSGB → 游戏场景：多 Agent 协作框架

## 1. 目标

用可编排的 Agent 协作，替代从原始 OSGB 到可用游戏场景中的重复人工操作：

- 解析与盘点 OSGB 瓦片树
- 分块转换、减面、贴图压缩
- 场景分区与流式加载清单
- 碰撞/导航辅助资产生成
- 引擎打包（Unity / Unreal / Web）
- 质量门禁与人工抽检闭环

原则：**显示层用实景，玩法层单独构建；先小样板验证，再全量扩跑。**

## 2. 系统分层

```text
┌─────────────────────────────────────────────────────────────┐
│  Director Agent（总控）                                       │
│  目标拆解 · 预算分配 · 失败重试 · 人工门禁 · 进度汇报           │
└───────────────────────────┬─────────────────────────────────┘
                            │ Job Graph / Event Bus
┌───────────────────────────▼─────────────────────────────────┐
│  Stage Agents（阶段工人）                                     │
│  Intake → Convert → Optimize → Partition → Collide → Pack → QA│
└───────────────────────────┬─────────────────────────────────┘
                            │ Tool Calls
┌───────────────────────────▼─────────────────────────────────┐
│  Tool Runtime（确定性工具，非 LLM）                             │
│  osgconv / 转码 / 减面 / 贴图压缩 / 引擎导入脚本 / 校验器         │
└───────────────────────────┬─────────────────────────────────┘
                            │ Artifacts
┌───────────────────────────▼─────────────────────────────────┐
│  Artifact Store + Manifest DB                                │
│  tiles/ · meshes/ · textures/ · colliders/ · packs/ · reports│
└─────────────────────────────────────────────────────────────┘
```

LLM Agent 负责：**决策、排程、异常诊断、参数建议、报告生成**。  
确定性工具负责：**转换、减面、压缩、导出**（可复现、可回放）。

## 3. 端到端流水线

```text
[OSGB Root]
    │
    ▼
① IntakeAgent        扫描瓦片树 → ProjectManifest
    │
    ▼  (Human Gate: 范围确认)
② ConvertAgent       OSGB Tile → 中间网格 (glTF/OBJ) 分块任务
    │
    ▼
③ OptimizeAgent      减面 / LOD / 贴图压缩 / 合并 DrawCall
    │
    ▼
④ PartitionAgent     空间索引、加载半径、区块依赖图
    │
    ▼
⑤ CollideAgent       简化碰撞、可行走近似、触发器占位
    │
    ▼
⑥ EnginePackAgent    Unity/UE/Web 工程结构 + 流式清单
    │
    ▼
⑦ QAAgent            指标校验 → QAReport；不通过则回退对应 Stage
    │
    ▼  (Human Gate: 样板抽检)
[Game-Ready Package]
```

## 4. 协作模型

### 4.1 编排方式

- **主模式**：Director 驱动的 **DAG 编排**（阶段有依赖，同阶段 Tile 可并行）。
- **辅模式**：Event Bus 广播 `tile.converted`、`qa.failed` 等事件，便于扩展观察者（通知、看板、成本统计）。

### 4.2 并行策略

| 粒度 | 并行单位 | 说明 |
|------|----------|------|
| Tile | 单 OSGB 叶子瓦片 | Convert / Optimize 主并行 |
| Block | 空间区块（多 Tile） | Partition / Collide / Pack |
| Sample | 样板街区 | 全流程先验通，再全量 |

### 4.3 回退与重试

```text
QA 失败
  ├─ 几何超标 → 回退 Optimize（提高减面比）
  ├─ 贴图超标 → 回退 Optimize（降分辨率/更强压缩）
  ├─ 缺碰撞 → 回退 Collide
  ├─ 引擎导入失败 → 回退 Pack（或 Convert 轴/单位修正）
  └─ 不可自动修复 → 升级 Human Gate + 诊断报告
```

## 5. 状态机（单 Job）

```text
PENDING → PLANNED → RUNNING → AWAITING_HUMAN → RUNNING → SUCCEEDED
                              │
                              └→ FAILED → (retry | escalate)
```

每个 Artifact 带：`stage`、`parent_ids`、`params`、`checksum`、`metrics`。

## 6. 人工门禁（不可全自动替代）

| Gate | 时机 | 人审什么 |
|------|------|----------|
| G0 Scope | Intake 后 | 处理范围、目标引擎、性能预算 |
| G1 Sample | 样板区 QA 后 | 观感、比例、贴图脏迹、可玩性 |
| G2 Ship | 全量 Pack 后 | 包体、加载体验、版权合规 |

Agent 可自动准备 diff 截图、指标对比、失败 Tile 列表，降低人审成本。

## 7. 性能预算（由 Director 下发）

示例（可配置）：

```yaml
budget:
  platform: unity_pc
  max_triangles_per_block: 500000
  max_texture_mb_per_block: 128
  max_drawcalls_per_block: 80
  lod_levels: [1.0, 0.35, 0.12]
  streaming_radius_m: 120
```

各 Stage Agent 只在预算内调参；超预算必须走 QA 回退，不得静默超标交付。

## 8. 扩展点

- 新引擎：实现 `EnginePackAdapter`
- 新减面器：实现 `MeshSimplifyTool`
- 新存储：S3 / 本地 / NAS 的 `ArtifactStore`
- 新通知：Webhook / 飞书 / Slack Observer
