# 数据契约与目录约定

## 工作区布局

```text
{WORKSPACE}/
  input/
    osgb/                    # 原始 Production_1 等
  work/
    manifest/project.json
    converted/{tile_id}/...
    optimized/{tile_id}/...
    partitions/partition_map.json
    colliders/{block_id}/...
    packs/{engine}/...
    qa/{run_id}/report.json
    reviews/{gate_id}.md
  cache/
    tool_calls/{hash}/       # 工具结果缓存
  logs/
    {run_id}/...
```

## 核心对象

### ProjectManifest
Intake 产出，全流程只读源真相。

### TileJob
最小并行单元：一个源瓦片从 Convert→Optimize 的作业。

### Block
Partition 后的空间加载单元，含多个优化网格。

### Artifact
任意阶段产物，带血缘与指标。

### QAReport
门禁判定依据。

### EnginePackage
最终交付物描述（不是必须含完整引擎工程）。

JSON Schema 见 `../schemas/`。

## 坐标系约定

- 内部统一：**Y-up，米制**，原点取样板区中心或 manifest.bbox 中心。
- Convert 阶段必须写入 `axis_conversion` 与 `unit_scale`。
- EnginePack 按目标引擎再映射（Unity Y-up / Unreal Z-up）。

## 幂等与续跑

- 工具调用键：`hash(tool_name + params + input_checksums)`
- 命中 cache 则跳过执行，仅重绑 Artifact 引用
- Job 状态落盘；进程崩溃后从 `RUNNING` 未完成节点续跑
