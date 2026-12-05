"""Build free, legally redistributable Sentinel-2 true-colour XYZ WebP tiles for Lucknow.

Provides 10 m imagery for regional context — NOT sharp street-level imagery.

Usage:
    python -I scripts/py/build_free_imagery.py [--layer s2] [--out public/imagery] [--max-scenes 8] [--dry-run]

Source & License:
    - s2: Sentinel-2 L2A true colour via Element84 Earth Search STAC (Copernicus Sentinel data;
      free, full and open; commercial use and redistribution allowed with attribution).
      Attribution: "Contains modified Copernicus Sentinel data 2025-2026, processed by Lucknow Lens"
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import time
from typing import Any

import numpy as np
from PIL import Image
from pystac_client import Client
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject

# App equirectangular inner ground extent around Lucknow center
C_LAT = 26.84997035
C_LON = 80.95005255000001
HALF_EXTENT_M = 22528.0
M_PER_LAT = 111320.0
M_PER_LON = 111320.0 * math.cos(math.radians(C_LAT))

ORIGIN_SHIFT = math.pi * 6378137.0
TILE_SIZE = 256
ZMIN = 8
MAX_RETRIES = 3

EARTH_SEARCH_URL = "https://earth-search.aws.element84.com/v1"
S2_WINDOWS = ("2025-10-15/2026-04-30", "2026-10-01/2026-12-05")

GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF",
    "GDAL_HTTP_MULTIRANGE": "YES",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
}

LAYER_CFG: dict[str, dict[str, Any]] = {
    "s2": {
        "zmax": 14,
        "title": "Sentinel-2 L2A True Color (Lucknow)",
        "native_resolution_m": 10,
        "license": "Copernicus Sentinel data terms (free, full and open; commercial use and redistribution allowed)",
        "attribution": "Contains modified Copernicus Sentinel data 2025-2026, processed by Lucknow Lens",
    },
}


def compute_bbox() -> list[float]:
    dlon = HALF_EXTENT_M / M_PER_LON
    dlat = HALF_EXTENT_M / M_PER_LAT
    return [C_LON - dlon, C_LAT - dlat, C_LON + dlon, C_LAT + dlat]


def tile_range_for_bbox(bbox: list[float], zoom: int) -> tuple[int, int, int, int]:
    min_lon, min_lat, max_lon, max_lat = bbox
    n = 1 << zoom

    def lon_to_tx(lon: float) -> int:
        return max(0, min(n - 1, math.floor((lon + 180.0) / 360.0 * n)))

    def lat_to_ty(lat: float) -> int:
        ty = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
        return max(0, min(n - 1, math.floor(ty)))

    return lon_to_tx(min_lon), lon_to_tx(max_lon), lat_to_ty(max_lat), lat_to_ty(min_lat)


def canvas_geometry(bbox: list[float], zoom: int) -> tuple[int, int, int, int, Any]:
    x_min, x_max, y_min, y_max = tile_range_for_bbox(bbox, zoom)
    tile_m = (2.0 * ORIGIN_SHIFT) / (1 << zoom)
    left = -ORIGIN_SHIFT + x_min * tile_m
    right = -ORIGIN_SHIFT + (x_max + 1) * tile_m
    top = ORIGIN_SHIFT - y_min * tile_m
    bottom = ORIGIN_SHIFT - (y_max + 1) * tile_m
    width = (x_max - x_min + 1) * TILE_SIZE
    height = (y_max - y_min + 1) * TILE_SIZE
    return x_min, x_max, y_min, y_max, from_bounds(left, bottom, right, top, width, height)


def search_scenes(bbox: list[float], max_scenes: int) -> list[Any]:
    by_id: dict[str, Any] = {}
    client = Client.open(EARTH_SEARCH_URL)
    for window in S2_WINDOWS:
        search = client.search(
            collections=["sentinel-2-l2a"],
            bbox=bbox,
            datetime=window,
            query={"eo:cloud_cover": {"lt": 15}},
        )
        for item in search.items():
            by_id[item.id] = item

    def sort_key(item: Any) -> tuple[int, float]:
        cloud = round(float(item.properties.get("eo:cloud_cover", 100.0)))
        ts = item.datetime.timestamp() if item.datetime else 0.0
        return (cloud, -ts)

    return sorted(by_id.values(), key=sort_key)[:max_scenes]


def s2_scale_offset(item: Any, asset: Any) -> tuple[float, float]:
    bands = asset.extra_fields.get("raster:bands") or []
    if bands and isinstance(bands[0], dict) and ("scale" in bands[0] or "offset" in bands[0]):
        return float(bands[0].get("scale", 1.0)), float(bands[0].get("offset", 0.0))
    try:
        baseline = float(str(item.properties.get("s2:processing_baseline", "0")))
    except ValueError:
        baseline = 0.0
    return (0.0001, -0.1) if baseline >= 4.0 else (0.0001, 0.0)


def reproject_band(
    href: str,
    width: int,
    height: int,
    dst_transform: Any,
    dst_crs: CRS,
    resampling: Resampling,
    zero_is_nodata: bool = True,
) -> np.ndarray:
    vsi_href = f"/vsicurl/{href}" if href.startswith(("http://", "https://")) else href
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            dst = np.full((height, width), np.nan, dtype=np.float32)
            with rasterio.open(vsi_href) as src:
                src_nodata = src.nodata if src.nodata is not None else (0 if zero_is_nodata else None)
                reproject(
                    source=rasterio.band(src, 1),
                    destination=dst,
                    src_transform=src.transform,
                    src_crs=src.crs,
                    src_nodata=src_nodata,
                    dst_transform=dst_transform,
                    dst_crs=dst_crs,
                    dst_nodata=np.nan,
                    resampling=resampling,
                )
            return dst
        except Exception as exc:
            if attempt == MAX_RETRIES:
                raise
            wait = 2 ** attempt
            print(f"    Retry {attempt}/{MAX_RETRIES} after error ({exc}); waiting {wait}s...")
            time.sleep(wait)
    raise RuntimeError("Unreachable")


def build_valid_masks(
    scenes: list[Any], width: int, height: int, dst_transform: Any, dst_crs: CRS
) -> np.ndarray:
    masks = np.zeros((len(scenes), height, width), dtype=bool)
    for i, item in enumerate(scenes):
        print(f"  [{i + 1}/{len(scenes)}] Reading scl for {item.id}...")
        arr = reproject_band(
            item.assets["scl"].href,
            width,
            height,
            dst_transform,
            dst_crs,
            Resampling.nearest,
            zero_is_nodata=True,
        )
        scl = np.where(np.isfinite(arr), np.rint(arr), -1).astype(np.int16)
        masks[i] = (scl >= 4) & (scl <= 7)
    return masks


def composite_band(
    scenes: list[Any],
    band_name: str,
    valid_masks: np.ndarray,
    width: int,
    height: int,
    dst_transform: Any,
    dst_crs: CRS,
) -> np.ndarray:
    stack = np.full((len(scenes), height, width), np.nan, dtype=np.float32)
    for i, item in enumerate(scenes):
        print(f"  [{i + 1}/{len(scenes)}] Reading {band_name} for {item.id}...")
        asset = item.assets[band_name]
        arr = reproject_band(
            asset.href, width, height, dst_transform, dst_crs, Resampling.bilinear, zero_is_nodata=True
        )
        scale, offset = s2_scale_offset(item, asset)
        arr = arr * np.float32(scale) + np.float32(offset)
        stack[i] = arr

    finite = np.isfinite(stack)
    has_valid = np.any(valid_masks & finite, axis=0)
    out = np.full((height, width), np.nan, dtype=np.float32)
    if np.any(has_valid):
        masked_vals = np.where(valid_masks[:, has_valid], stack[:, has_valid], np.nan)
        out[has_valid] = np.nanmedian(masked_vals, axis=0)
    fallback = (~has_valid) & np.any(finite, axis=0)
    if np.any(fallback):
        out[fallback] = np.nanmedian(stack[:, fallback], axis=0)
    return out


def render_rgba(bands: dict[str, np.ndarray]) -> np.ndarray:
    r, g, b = bands["red"], bands["green"], bands["blue"]
    valid = np.isfinite(r) & np.isfinite(g) & np.isfinite(b)
    h, w = r.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    if not np.any(valid):
        return rgba
    rgb = np.stack([r[valid], g[valid], b[valid]], axis=-1)
    # Common stretch for all bands (keeps colour balance): map the 1st..99th percentile of
    # brightness to 0..1, then a display gamma. A fixed gain left the city and crops too dark.
    lo = float(np.percentile(rgb, 1.0))
    hi = float(np.percentile(rgb, 99.0))
    rgb = np.clip((rgb - lo) / max(hi - lo, 1e-6), 0.0, 1.0) ** (1.0 / 1.6)
    luma = 0.2126 * rgb[:, 0:1] + 0.7152 * rgb[:, 1:2] + 0.0722 * rgb[:, 2:3]
    rgb = np.clip(luma + 1.15 * (rgb - luma), 0.0, 1.0)
    rgba[valid, :3] = np.rint(rgb * 255.0).clip(0, 255).astype(np.uint8)
    rgba[valid, 3] = 255
    return rgba


def write_tiles(
    rgba: np.ndarray,
    out_dir: Path,
    layer: str,
    zmax: int,
    x_min: int,
    x_max: int,
    y_min: int,
    y_max: int,
) -> dict[str, dict[str, int]]:
    bounds_by_zoom: dict[str, dict[str, int]] = {}
    current: dict[tuple[int, int], Image.Image] = {}

    for ty in range(y_min, y_max + 1):
        py = (ty - y_min) * TILE_SIZE
        for tx in range(x_min, x_max + 1):
            px = (tx - x_min) * TILE_SIZE
            tile = rgba[py : py + TILE_SIZE, px : px + TILE_SIZE]
            if not np.any(tile[:, :, 3]):
                continue
            img = Image.fromarray(tile, mode="RGBA")
            p = out_dir / layer / str(zmax) / str(tx) / f"{ty}.webp"
            p.parent.mkdir(parents=True, exist_ok=True)
            img.save(p, format="WEBP", quality=82)
            current[(tx, ty)] = img

    def record_zoom(z: int, tiles: dict[tuple[int, int], Image.Image]) -> None:
        xs = [k[0] for k in tiles]
        ys = [k[1] for k in tiles]
        bounds_by_zoom[str(z)] = {
            "x_min": min(xs) if xs else 0,
            "x_max": max(xs) if xs else 0,
            "y_min": min(ys) if ys else 0,
            "y_max": max(ys) if ys else 0,
            "tiles": len(tiles),
        }
        print(f"Zoom {z}: wrote {len(tiles)} tiles")

    record_zoom(zmax, current)
    lanczos = getattr(Image, "Resampling", Image).LANCZOS

    for z in range(zmax - 1, ZMIN - 1, -1):
        parents = sorted({(cx // 2, cy // 2) for (cx, cy) in current})
        nxt: dict[tuple[int, int], Image.Image] = {}
        for px, py in parents:
            mosaic = Image.new("RGBA", (TILE_SIZE * 2, TILE_SIZE * 2), (0, 0, 0, 0))
            for dx in (0, 1):
                for dy in (0, 1):
                    child = current.get((px * 2 + dx, py * 2 + dy))
                    if child is not None:
                        mosaic.paste(child, (dx * TILE_SIZE, dy * TILE_SIZE))
            down = mosaic.resize((TILE_SIZE, TILE_SIZE), lanczos)
            if down.getextrema()[3][1] == 0:
                continue
            p = out_dir / layer / str(z) / str(px) / f"{py}.webp"
            p.parent.mkdir(parents=True, exist_ok=True)
            down.save(p, format="WEBP", quality=82)
            nxt[(px, py)] = down
        current = nxt
        record_zoom(z, current)

    return bounds_by_zoom


def main() -> int:
    parser = argparse.ArgumentParser(description="Build free WebP XYZ tiles for Lucknow.")
    parser.add_argument("--layer", default="s2", choices=["s2"])
    parser.add_argument("--out", default="public/imagery")
    parser.add_argument("--max-scenes", type=int, default=8)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    for k, v in GDAL_ENV.items():
        os.environ[k] = v

    bbox = compute_bbox()
    print(f"Target lon/lat bbox: {[round(v, 6) for v in bbox]}")
    scenes = search_scenes(bbox, args.max_scenes)
    if not scenes:
        print("No matching scenes found.")
        return 1

    print(f"Chosen {len(scenes)} scene(s) for layer '{args.layer}':")
    for item in scenes:
        dt = item.datetime.isoformat() if item.datetime else item.properties.get("datetime", "")
        cloud = item.properties.get("eo:cloud_cover")
        print(f"  - {item.id} | date={dt} | cloud={cloud}%")
    if args.dry_run:
        return 0

    cfg = LAYER_CFG[args.layer]
    zmax = cfg["zmax"]
    x_min, x_max, y_min, y_max, dst_transform = canvas_geometry(bbox, zmax)
    width = (x_max - x_min + 1) * TILE_SIZE
    height = (y_max - y_min + 1) * TILE_SIZE
    dst_crs = CRS.from_epsg(3857)
    print(f"Canvas z={zmax}: tiles x=[{x_min},{x_max}] y=[{y_min},{y_max}], size={width}x{height}px")

    needed_bands = ("red", "green", "blue")

    with rasterio.Env(**GDAL_ENV):
        valid_masks = build_valid_masks(scenes, width, height, dst_transform, dst_crs)
        composited: dict[str, np.ndarray] = {}
        for band_name in needed_bands:
            print(f"Compositing band '{band_name}' across {len(scenes)} scenes...")
            composited[band_name] = composite_band(
                scenes, band_name, valid_masks, width, height, dst_transform, dst_crs
            )
        del valid_masks

    print(f"Rendering '{args.layer}' RGBA canvas...")
    rgba = render_rgba(composited)
    del composited

    out_dir = Path(args.out)
    tile_bounds = write_tiles(rgba, out_dir, args.layer, zmax, x_min, x_max, y_min, y_max)

    meta = {
        "layer": args.layer,
        "title": cfg["title"],
        "native_resolution_m": cfg["native_resolution_m"],
        "zmin": ZMIN,
        "zmax": zmax,
        "tile_bounds": tile_bounds,
        "bbox_lonlat": bbox,
        "scenes": [
            {
                "id": item.id,
                "datetime": item.datetime.isoformat() if item.datetime else item.properties.get("datetime"),
                "cloud_cover": item.properties.get("eo:cloud_cover"),
                "platform": item.properties.get("platform"),
            }
            for item in scenes
        ],
        "processing_summary": (
            f"Reprojected COG bands to EPSG:3857 z={zmax} XYZ grid (bilinear data, nearest QA/SCL), "
            "cloud/shadow masked with nanmedian compositing and unmasked fallback, "
            f"rendered to 256px RGBA WebP (quality=82) pyramid z={ZMIN}..{zmax}."
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "license": cfg["license"],
        "attribution": cfg["attribution"],
    }
    meta_path = out_dir / args.layer / "meta.json"
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Wrote {meta_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
