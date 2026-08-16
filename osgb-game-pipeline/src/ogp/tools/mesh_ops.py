from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def convert_tile(
    source_root: str,
    tile_id: str,
    out_dir: Path,
    fmt: str = "gltf",
) -> dict[str, Any]:
    """Placeholder converter.

    Replace body with osgconv / commercial SDK / CesiumLab CLI calls.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{tile_id}.{fmt}"
    # Synthetic metrics for dry-run; real tool should inspect mesh.
    payload = {
        "tile_id": tile_id,
        "source_root": source_root,
        "format": fmt,
        "axis_conversion": "z_up_to_y_up",
        "unit_scale": 1.0,
        "triangles": 850_000,
        "drawcalls": 120,
        "texture_mb": 180.0,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "path": str(out_path),
        "checksum": _checksum(out_path),
        "params": {
            "axis_conversion": payload["axis_conversion"],
            "unit_scale": payload["unit_scale"],
            "format": fmt,
        },
        "metrics": {
            "triangles": payload["triangles"],
            "drawcalls": payload["drawcalls"],
            "texture_mb": payload["texture_mb"],
            "filesize_mb": round(out_path.stat().st_size / (1024 * 1024), 4),
        },
    }


def simplify(
    mesh_path: str,
    out_dir: Path,
    ratio: float,
    lod_levels: list[float],
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    src = json.loads(Path(mesh_path).read_text(encoding="utf-8"))
    base_tri = int(src.get("triangles", 100000))
    base_dc = int(src.get("drawcalls", 50))
    base_tex = float(src.get("texture_mb", 64.0))

    tri = max(1000, int(base_tri * ratio))
    # Assume merge/compress improves with stronger simplify
    dc = max(1, int(base_dc * max(ratio, 0.2)))
    tex = max(4.0, base_tex * max(ratio, 0.25))

    out_path = out_dir / f"optimized_r{ratio:.3f}.json"
    payload = {
        "source": mesh_path,
        "simplify_ratio": ratio,
        "lod_levels": lod_levels,
        "triangles": tri,
        "drawcalls": dc,
        "texture_mb": tex,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "path": str(out_path),
        "checksum": _checksum(out_path),
        "metrics": {
            "triangles": tri,
            "drawcalls": dc,
            "texture_mb": tex,
            "filesize_mb": round(out_path.stat().st_size / (1024 * 1024), 4),
        },
    }


def build_collider_proxy(block_id: str, out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "collider_proxy.json"
    payload = {
        "block_id": block_id,
        "type": "voxel_approx",
        "triangles": 2500,
        "has_collider": True,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {
        "path": str(out_path),
        "checksum": _checksum(out_path),
        "metrics": {"triangles": 2500, "has_collider": True},
    }


def _checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
