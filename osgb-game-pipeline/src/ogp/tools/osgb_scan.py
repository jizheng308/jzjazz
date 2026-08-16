from __future__ import annotations

from pathlib import Path
from typing import Any


def scan_osgb_tree(root: str) -> dict[str, Any]:
    """Scan an OSGB production folder.

    Real deployments should parse metadata.xml and Tile_* folders.
    This stub supports dry-runs and demo fixtures.
    """
    path = Path(root)
    tile_ids: list[str] = []
    risk_flags: list[dict[str, str]] = []

    if path.exists():
        # Common layouts: root/Data/Tile_xxx or root/Tile_xxx
        candidates = []
        data_dir = path / "Data"
        search_roots = [data_dir if data_dir.exists() else path]
        for base in search_roots:
            for child in sorted(base.iterdir() if base.exists() else []):
                if child.is_dir() and (
                    child.name.startswith("Tile_") or (child / f"{child.name}.osgb").exists()
                ):
                    candidates.append(child.name)
                elif child.suffix.lower() == ".osgb":
                    candidates.append(child.stem)
        tile_ids = sorted(set(candidates))
        if not (path / "metadata.xml").exists() and not (data_dir / "metadata.xml").exists():
            risk_flags.append(
                {
                    "tile_id": "*",
                    "code": "NO_METADATA",
                    "message": "metadata.xml not found; bbox/CRS may be unknown",
                }
            )
    else:
        # Fixture mode for framework dry-run
        tile_ids = [f"Tile_+000_+{i:03d}" for i in range(12)]
        risk_flags.append(
            {
                "tile_id": "*",
                "code": "FIXTURE_ROOT",
                "message": f"osgb_root does not exist ({root}); using fixture tiles",
            }
        )

    return {
        "osgb_root": root,
        "tile_count": len(tile_ids),
        "tile_ids": tile_ids,
        "lod_depth": 0,
        "bbox": {"min": [0.0, 0.0, 0.0], "max": [100.0, 30.0, 100.0]},
        "crs_hint": None,
        "risk_flags": risk_flags,
    }


def estimate_cost(manifest: dict[str, Any], budget: dict[str, Any]) -> dict[str, Any]:
    tiles = manifest.get("tile_count", 0)
    return {
        "est_disk_gb": round(tiles * 0.15, 2),
        "est_convert_minutes": tiles * 2,
        "budget": budget,
    }
