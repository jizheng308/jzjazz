"""GeoTIFF reading: geospatial headers and preview rendering."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image
from rasterio.crs import CRS
from rasterio.warp import transform_bounds


def _safe_crs_info(crs: CRS | None) -> dict[str, Any]:
    if crs is None or crs.to_string() in ("", "None"):
        return {
            "present": False,
            "wkt": None,
            "epsg": None,
            "proj4": None,
            "name": None,
        }
    epsg = None
    try:
        epsg = crs.to_epsg()
    except Exception:
        pass
    name = None
    try:
        name = crs.name
    except Exception:
        pass
    wkt = crs.to_wkt()
    if not name and wkt:
        # Fallback: PROJCS["Name",...] or GEOGCS["Name",...]
        for prefix in ('PROJCS["', 'GEOGCS["'):
            if wkt.startswith(prefix):
                end = wkt.find('"', len(prefix))
                if end > len(prefix):
                    name = wkt[len(prefix) : end]
                break
    proj4 = None
    try:
        proj4 = crs.to_proj4()
    except Exception:
        pass
    return {
        "present": True,
        "wkt": wkt,
        "epsg": epsg,
        "proj4": proj4,
        "name": name,
        "authority": f"EPSG:{epsg}" if epsg else None,
    }


def _transform_to_dict(transform) -> dict[str, float]:
    return {
        "a": float(transform.a),
        "b": float(transform.b),
        "c": float(transform.c),
        "d": float(transform.d),
        "e": float(transform.e),
        "f": float(transform.f),
        "pixel_width": float(transform.a),
        "pixel_height": float(abs(transform.e)),
        "origin_x": float(transform.c),
        "origin_y": float(transform.f),
        "affine": list(transform)[:6],
    }


def _bounds_info(dataset) -> dict[str, Any]:
    b = dataset.bounds
    result: dict[str, Any] = {
        "left": float(b.left),
        "bottom": float(b.bottom),
        "right": float(b.right),
        "top": float(b.top),
        "width": float(b.right - b.left),
        "height": float(b.top - b.bottom),
    }
    crs = dataset.crs
    if crs and not crs.is_geographic:
        try:
            wgs84 = transform_bounds(crs, "EPSG:4326", b.left, b.bottom, b.right, b.top)
            result["wgs84"] = {
                "west": float(wgs84[0]),
                "south": float(wgs84[1]),
                "east": float(wgs84[2]),
                "north": float(wgs84[3]),
            }
        except Exception:
            result["wgs84"] = None
    elif crs and crs.is_geographic:
        result["wgs84"] = {
            "west": float(b.left),
            "south": float(b.bottom),
            "east": float(b.right),
            "north": float(b.top),
        }
    else:
        result["wgs84"] = None
    return result


def _band_stats(dataset, max_samples: int = 500_000) -> list[dict[str, Any]]:
    bands: list[dict[str, Any]] = []
    for i in range(1, dataset.count + 1):
        info: dict[str, Any] = {
            "index": i,
            "dtype": str(dataset.dtypes[i - 1]),
            "nodata": dataset.nodatavals[i - 1],
            "colorinterp": str(dataset.colorinterp[i - 1]),
        }
        try:
            data = dataset.read(i, masked=True)
            if data.size > max_samples:
                step = int(np.ceil(np.sqrt(data.size / max_samples)))
                data = data[::step, ::step]
            if data.count() > 0:
                info["min"] = float(data.min())
                info["max"] = float(data.max())
                info["mean"] = float(data.mean())
            else:
                info["min"] = info["max"] = info["mean"] = None
        except Exception:
            info["min"] = info["max"] = info["mean"] = None
        bands.append(info)
    return bands


def read_geotiff_metadata(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    with rasterio.open(path) as ds:
        tags = dict(ds.tags())
        band_tags = {str(i): dict(ds.tags(i)) for i in range(1, ds.count + 1)}
        overviews = [ds.overviews(i) for i in range(1, ds.count + 1)]
        gcps = []
        try:
            gcp_list, gcp_crs = ds.gcps
            for g in gcp_list:
                gcps.append(
                    {
                        "row": float(g.row),
                        "col": float(g.col),
                        "x": float(g.x),
                        "y": float(g.y),
                        "z": float(g.z) if g.z is not None else None,
                        "id": g.id,
                        "info": g.info,
                    }
                )
            gcp_crs_info = _safe_crs_info(gcp_crs) if gcp_crs else None
        except Exception:
            gcps = []
            gcp_crs_info = None

        meta = {
            "filename": path.name,
            "driver": ds.driver,
            "width": ds.width,
            "height": ds.height,
            "count": ds.count,
            "dtype": ds.dtypes[0] if ds.count else None,
            "dtypes": list(ds.dtypes),
            "nodata": ds.nodata,
            "crs": _safe_crs_info(ds.crs),
            "transform": _transform_to_dict(ds.transform),
            "bounds": _bounds_info(ds),
            "res": [float(r) for r in ds.res],
            "is_tiled": ds.is_tiled,
            "block_shapes": list(ds.block_shapes),
            "compressions": (
                [str(c) for c in ds.compressions] if hasattr(ds, "compressions") else None
            ),
            "interleaving": (
                str(ds.interleaving) if getattr(ds, "interleaving", None) is not None else None
            ),
            "photometric": (
                str(ds.photometric) if getattr(ds, "photometric", None) is not None else None
            ),
            "units": [u if u is not None else None for u in ds.units] if ds.units else None,
            "descriptions": (
                [d if d is not None else None for d in ds.descriptions] if ds.descriptions else None
            ),
            "overviews": overviews,
            "tags": tags,
            "band_tags": band_tags,
            "bands": _band_stats(ds),
            "gcps": {"count": len(gcps), "points": gcps[:50], "crs": gcp_crs_info},
            "indexes": list(ds.indexes),
        }
        return meta


def _stretch_to_uint8(arr: np.ndarray, p_low: float = 2.0, p_high: float = 98.0) -> np.ndarray:
    """Percentile stretch a 2D array to uint8."""
    data = np.asarray(arr, dtype=np.float64)
    mask = np.isfinite(data)
    if not mask.any():
        return np.zeros(data.shape, dtype=np.uint8)
    lo, hi = np.percentile(data[mask], [p_low, p_high])
    if hi <= lo:
        lo = float(np.nanmin(data))
        hi = float(np.nanmax(data))
    if hi <= lo:
        return np.zeros(data.shape, dtype=np.uint8)
    out = (data - lo) / (hi - lo)
    out = np.clip(out, 0, 1)
    out = (out * 255).astype(np.uint8)
    out[~mask] = 0
    return out


def render_preview(
    path: str | Path,
    max_size: int = 2048,
    bands: list[int] | None = None,
) -> bytes:
    """Render a PNG preview of the GeoTIFF for browser display."""
    path = Path(path)
    with rasterio.open(path) as ds:
        scale = max(ds.width / max_size, ds.height / max_size, 1.0)
        out_w = max(1, int(ds.width / scale))
        out_h = max(1, int(ds.height / scale))

        if bands is None:
            if ds.count >= 3:
                bands = [1, 2, 3]
            else:
                bands = [1]

        # Validate band indexes
        bands = [b for b in bands if 1 <= b <= ds.count]
        if not bands:
            bands = [1]

        data = ds.read(
            bands,
            out_shape=(len(bands), out_h, out_w),
            resampling=rasterio.enums.Resampling.bilinear,
        )

        if len(bands) == 1:
            gray = _stretch_to_uint8(data[0])
            img = Image.fromarray(gray, mode="L")
        else:
            channels = [_stretch_to_uint8(data[i]) for i in range(min(3, len(bands)))]
            while len(channels) < 3:
                channels.append(channels[-1])
            rgb = np.stack(channels[:3], axis=-1)
            img = Image.fromarray(rgb, mode="RGB")

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def pixel_to_geo(path: str | Path, col: float, row: float) -> dict[str, Any]:
    path = Path(path)
    with rasterio.open(path) as ds:
        x, y = ds.xy(row, col)
        result: dict[str, Any] = {
            "col": col,
            "row": row,
            "x": float(x),
            "y": float(y),
            "crs": _safe_crs_info(ds.crs),
        }
        if ds.crs and not ds.crs.is_geographic:
            try:
                from rasterio.warp import transform as warp_transform

                lon, lat = warp_transform(ds.crs, "EPSG:4326", [x], [y])
                result["lon"] = float(lon[0])
                result["lat"] = float(lat[0])
            except Exception:
                pass
        elif ds.crs and ds.crs.is_geographic:
            result["lon"] = float(x)
            result["lat"] = float(y)
        return result
