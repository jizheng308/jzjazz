#!/usr/bin/env python3
"""Generate a small demo GeoTIFF with CRS and geotransform."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

OUT = Path(__file__).resolve().parent / "sample.tif"


def main() -> None:
    width, height = 512, 384
    # Roughly around Wuhan, UTM zone 50N
    transform = from_origin(240000.0, 3390000.0, 30.0, 30.0)
    crs = "EPSG:32650"

    y, x = np.mgrid[0:height, 0:width]
    # Synthetic terrain-like RGB
    band1 = (120 + 80 * np.sin(x / 28) + 40 * np.cos(y / 35)).astype(np.float32)
    band2 = (90 + 70 * np.sin((x + y) / 40) + 50 * (y / height)).astype(np.float32)
    band3 = (70 + 60 * np.cos(x / 50) + 90 * (1 - x / width)).astype(np.float32)
    # Add a bright "river" diagonal
    river = np.exp(-((x - y * 1.2 - 40) ** 2) / 180)
    band1 = np.clip(band1 + river * 90, 0, 255)
    band2 = np.clip(band2 + river * 110, 0, 255)
    band3 = np.clip(band3 + river * 130, 0, 255)

    data = np.stack([band1, band2, band3]).astype(np.uint8)

    profile = {
        "driver": "GTiff",
        "height": height,
        "width": width,
        "count": 3,
        "dtype": "uint8",
        "crs": crs,
        "transform": transform,
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
        "compress": "deflate",
        "photometric": "RGB",
    }

    with rasterio.open(OUT, "w", **profile) as dst:
        dst.write(data)
        dst.update_tags(
            AREA_OR_POINT="Area",
            TIFFTAG_SOFTWARE="jzjazz sample generator",
            TIFFTAG_IMAGEDESCRIPTION="Demo GeoTIFF around Wuhan (synthetic)",
        )
        dst.set_band_description(1, "Red")
        dst.set_band_description(2, "Green")
        dst.set_band_description(3, "Blue")

    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
