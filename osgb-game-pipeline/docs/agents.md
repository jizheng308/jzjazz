# Agent 设计规格

## 角色总览

| Agent | 类型 | 职责 | 主要输出 |
|-------|------|------|----------|
| Director | LLM + 规则 | 拆解目标、排程、预算、门禁、重试 | JobGraph, RunReport |
| Intake | 工具为主 | 扫描 OSGB、建索引、估规模 | ProjectManifest |
| Convert | 工具 + LLM 诊断 | 瓦片转中间格式 | MeshArtifact[] |
| Optimize | 工具 + LLM 调参 | 减面/LOD/贴图 | OptimizedMesh[] |
| Partition | 规则 + LLM | 空间分块与流式清单 | PartitionMap |
| Collide | 工具为主 | 碰撞/导航近似 | ColliderSet |
| EnginePack | 适配器 | 生成引擎工程包 | EnginePackage |
| QA | 规则 + LLM | 指标与回归判定 | QAReport |
| Reviewer | LLM | 面向人的摘要与抽检清单 | ReviewBrief |

---

## DirectorAgent

**输入**：用户目标（平台、范围、样板区、预算）+ 仓库路径  
**输出**：`JobGraph`、阶段参数、人工门禁请求  

**决策规则**：
1. 默认先跑 `sample_mode=true`（指定 bbox 或 Tile 列表）。
2. 样板 G1 通过后，再生成全量 JobGraph。
3. 任一阶段失败率 > 阈值 → 暂停扩跑并升级 Reviewer。
4. 根据 QA 失败码选择回退 Stage，最多 `max_retries` 次。

**提示词职责边界**：只做编排与参数建议，不直接改二进制网格。

---

## IntakeAgent

**工具**：
- `scan_osgb_tree(root)` → 瓦片层级、metadata、体积
- `estimate_cost(manifest, budget)` → 预估时延/磁盘

**输出 `ProjectManifest` 关键字段**：
- `root`, `tile_count`, `lod_depth`, `bbox`, `crs_hint`
- `sample_tiles[]`, `risk_flags[]`（缺 metadata、破损 Tile 等）

**自动完成、替代人工**：目录盘点、坏块标记、样板候选推荐。

---

## ConvertAgent

**工具**：
- `convert_tile(osgb, format=gltf)` 
- `validate_mesh(path)`（流形、单位、空网格）

**LLM 介入时机**：转换失败时读日志，建议轴修正、单位缩放、跳过损坏子树。

**契约**：一 Tile 一任务；输出必须写回 `source_tile_id`。

---

## OptimizeAgent

**工具**：
- `simplify(mesh, ratio)` / `build_lod(mesh, levels)`
- `atlas_or_compress(textures, format)`
- `merge_by_material(meshes)`

**调参策略**（在预算内二分/启发式）：
```text
while triangles > budget and ratio > min_ratio:
    ratio *= 0.7
    simplify(...)
```

**禁止**：为过 QA 而删除整块几何且不写 `degradation_note`。

---

## PartitionAgent

**输入**：优化后网格 + 预算中的 `streaming_radius_m`  
**输出**：
- `blocks[]`: id, tile_ids, center, radius, neighbors
- `load_graph`: 进入/离开时的预取顺序

**规则**：优先按原 OSGB 空间邻近聚类；避免跨过大的不规则岛屿。

---

## CollideAgent

**工具**：
- `voxel_collision_approx(mesh, resolution)`
- `extract_ground_proxy(mesh)`（可选）
- `navmesh_bake_hint(ground)`（导出引擎侧烘焙输入）

**原则**：碰撞精度服务于玩法，不追求贴合实景每一处檐角。  
输出与显示网格 **解耦**（独立 Collider 层）。

---

## EnginePackAgent

**适配器**：
- `UnityPackAdapter`：Prefab/Addressables 清单、坐标系说明
- `UnrealPackAdapter`：World Partition 单元、Nanite 开关建议
- `WebPackAdapter`：glTF/3D Tiles + 加载清单

**输出**：可直接打开的工程片段或导入包 + `import_readme.md`。

---

## QAAgent

**检查项**（可配置）：

| 代码 | 项 | 失败回退 |
|------|----|----------|
| GEO_TRI | 每块三角面数 | Optimize |
| TEX_MEM | 贴图内存 | Optimize |
| DC_COUNT | DrawCall | Optimize |
| EMPTY | 空网格 | Convert |
| COLLIDER | 缺碰撞 | Collide |
| PACK | 引擎结构 | EnginePack |
| SCALE | 尺度异常 | Convert |

输出 `QAReport`：pass/fail、指标、失败样本、建议动作。

---

## ReviewerAgent

面向人审：
- 汇总样板区前后对比指标
- 列出 Top-N 风险 Tile
- 生成抽检路径（建议相机点）
- 用非技术语言写 G0/G1/G2 结论草稿

---

## Agent 通信协议（事件）

```text
job.planned
stage.started | stage.succeeded | stage.failed
artifact.ready
qa.failed {code, artifact_id, suggest_stage}
human.gate.requested | human.gate.approved | human.gate.rejected
run.completed
```

消息体统一含：`run_id`, `job_id`, `ts`, `payload`。

---

## 工具 vs Agent 边界

```text
Agent（可非确定性）          Tool（必须确定性）
─────────────────          ────────────────
选参数、排顺序、写报告       转码、减面、压缩、哈希校验
读 QA 决定回退              生成碰撞体、导出包结构
解释失败原因                跑单元校验脚本
```

同一输入 + 同一工具参数 → 同一输出（便于缓存与断点续跑）。
