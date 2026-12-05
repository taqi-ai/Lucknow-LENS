#!/usr/bin/env python3
"""Validate free satellite/aerial imagery coverage over Lucknow.

Queries Esri World Imagery Metadata across a 7x7 sampling grid plus named
landmarks, queries OpenAerialMap once for the bounding box, writes a CSV of
per-point Esri results, and prints a coverage summary.

Standard-library-only Python 3 script; requires no API keys.
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from statistics import median
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_ESRI_SERVICE = "World_Imagery_Metadata_2026_r02"
DEFAULT_OUT = "imagery_coverage.csv"
USER_AGENT = "imagery-coverage-check"
REQUEST_TIMEOUT_S = 20
REQUEST_DELAY_S = 0.2
HIGH_RES_THRESHOLD_M = 0.6

LON_MIN = 80.85
LON_MAX = 81.05
LAT_MIN = 26.76
LAT_MAX = 26.94
GRID_N = 7

NAMED_POINTS: list[tuple[str, float, float]] = [
    ("Hazratganj", 80.9462, 26.8506),
    ("Bara Imambara", 80.9131, 26.8691),
    ("Charbagh", 80.9200, 26.8320),
    ("Gomti corridor", 80.9660, 26.8610),
    ("Gomti Nagar", 81.0010, 26.8570),
]

OAM_URL = (
    f"https://api.openaerialmap.org/meta"
    f"?bbox={LON_MIN},{LAT_MIN},{LON_MAX},{LAT_MAX}&limit=100"
)


def build_sample_points() -> list[dict[str, Any]]:
    """Build the 7x7 grid points and named points over Lucknow."""
    points: list[dict[str, Any]] = []
    lon_step = (LON_MAX - LON_MIN) / (GRID_N - 1)
    lat_step = (LAT_MAX - LAT_MIN) / (GRID_N - 1)

    for row_idx in range(GRID_N):
        lat = LAT_MIN + row_idx * lat_step
        for col_idx in range(GRID_N):
            lon = LON_MIN + col_idx * lon_step
            points.append(
                {
                    "name": f"grid_{row_idx}_{col_idx}",
                    "kind": "grid",
                    "lon": round(lon, 6),
                    "lat": round(lat, 6),
                }
            )

    for name, lon, lat in NAMED_POINTS:
        points.append(
            {
                "name": name,
                "kind": "named",
                "lon": lon,
                "lat": lat,
            }
        )
    return points


def fetch_json(url: str, timeout: int = REQUEST_TIMEOUT_S) -> Any:
    """Perform an HTTP GET request and parse the JSON response."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read().decode(charset, errors="replace")
    return json.loads(raw)


def _clean_attr(value: Any) -> str | None:
    """Normalize missing or sentinel attribute values to None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"null", "none", "nan"}:
        return None
    return text


def _parse_float(value: Any) -> float | None:
    """Parse a finite float from an attribute value, or return None."""
    cleaned = _clean_attr(value)
    if cleaned is None:
        return None
    try:
        parsed = float(cleaned)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def _normalize_date(value: Any) -> str | None:
    """Normalize common Esri date formats (YYYYMMDD, epoch ms, ISO, M/D/Y) to YYYY-MM-DD."""
    cleaned = _clean_attr(value)
    if cleaned is None:
        return None

    if cleaned.isdigit():
        if len(cleaned) == 8:
            try:
                return datetime.strptime(cleaned, "%Y%m%d").strftime("%Y-%m-%d")
            except ValueError:
                pass
        if len(cleaned) >= 12:
            try:
                return datetime.fromtimestamp(
                    int(cleaned) / 1000.0, tz=timezone.utc
                ).strftime("%Y-%m-%d")
            except (OverflowError, OSError, ValueError):
                pass
        if len(cleaned) >= 9:
            try:
                return datetime.fromtimestamp(
                    int(cleaned), tz=timezone.utc
                ).strftime("%Y-%m-%d")
            except (OverflowError, OSError, ValueError):
                pass

    if len(cleaned) >= 10:
        try:
            datetime.strptime(cleaned[:10], "%Y-%m-%d")
            return cleaned[:10]
        except ValueError:
            pass

    date_part = cleaned.split()[0]
    for fmt in ("%m/%d/%Y", "%Y/%m/%d", "%d-%m-%Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(date_part, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    return cleaned


def build_esri_identify_url(service: str, lon: float, lat: float) -> str:
    """Construct the Esri MapServer identify URL for a lon/lat point."""
    service_encoded = urllib.parse.quote(service, safe="")
    extent = f"{lon - 0.01:.6f},{lat - 0.01:.6f},{lon + 0.01:.6f},{lat + 0.01:.6f}"
    return (
        f"https://services.arcgisonline.com/arcgis/rest/services/"
        f"{service_encoded}/MapServer/identify"
        f"?geometry={lon:.6f},{lat:.6f}"
        f"&geometryType=esriGeometryPoint"
        f"&sr=4326"
        f"&layers=all"
        f"&tolerance=1"
        f"&mapExtent={extent}"
        f"&imageDisplay=400,400,96"
        f"&returnGeometry=false"
        f"&f=json"
    )


def select_best_esri_attributes(results: list[Any]) -> tuple[dict[str, Any] | None, float | None]:
    """Return attributes of the result with the smallest numeric SRC_RES."""
    attr_candidates: list[tuple[float | None, dict[str, Any]]] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        attrs = item.get("attributes")
        if not isinstance(attrs, dict):
            continue
        res_val = _parse_float(attrs.get("SRC_RES"))
        attr_candidates.append((res_val, attrs))

    if not attr_candidates:
        return None, None

    numeric = [(res_val, attrs) for res_val, attrs in attr_candidates if res_val is not None]
    if numeric:
        best_res, best_attrs = min(numeric, key=lambda pair: pair[0])
        return best_attrs, best_res

    return attr_candidates[0][1], None


def query_esri_point(service: str, point: dict[str, Any]) -> dict[str, Any]:
    """Query Esri metadata for one point, catching and recording errors."""
    row: dict[str, Any] = {
        "name": point["name"],
        "kind": point["kind"],
        "lon": point["lon"],
        "lat": point["lat"],
        "res_m": None,
        "date": "",
        "sensor": "",
        "accuracy": "",
        "error": "",
    }
    url = build_esri_identify_url(service, point["lon"], point["lat"])
    try:
        payload = fetch_json(url)
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {exc}"
        return row

    if not isinstance(payload, dict):
        row["error"] = "Unexpected non-object JSON payload"
        return row

    if "error" in payload:
        err = payload["error"]
        if isinstance(err, dict):
            code = err.get("code", "")
            msg = err.get("message", str(err))
            row["error"] = f"ArcGIS error {code}: {msg}".strip()
        else:
            row["error"] = f"ArcGIS error: {err}"
        return row

    results = payload.get("results")
    if not isinstance(results, list) or not results:
        row["error"] = "No results returned"
        return row

    attrs, best_res = select_best_esri_attributes(results)
    if attrs is None:
        row["error"] = "No attribute objects in results"
        return row

    row["res_m"] = best_res
    row["date"] = _normalize_date(attrs.get("SRC_DATE2")) or _normalize_date(attrs.get("SRC_DATE")) or ""
    row["sensor"] = _clean_attr(attrs.get("NICE_DESC")) or ""
    row["accuracy"] = _clean_attr(attrs.get("SRC_ACC")) or ""
    return row


def query_openaerialmap() -> dict[str, Any]:
    """Query OpenAerialMap metadata once for the Lucknow bounding box."""
    summary: dict[str, Any] = {
        "total_found": 0,
        "items": [],
        "error": "",
    }
    try:
        payload = fetch_json(OAM_URL)
    except Exception as exc:
        summary["error"] = f"{type(exc).__name__}: {exc}"
        return summary

    if not isinstance(payload, dict):
        summary["error"] = "Unexpected non-object JSON payload"
        return summary

    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    results = payload.get("results") if isinstance(payload.get("results"), list) else []
    found = meta.get("found")
    summary["total_found"] = int(found) if isinstance(found, (int, float)) else len(results)

    for item in results:
        if not isinstance(item, dict):
            continue
        props = item.get("properties") if isinstance(item.get("properties"), dict) else {}
        summary["items"].append(
            {
                "title": _clean_attr(item.get("title") or props.get("title")) or "",
                "gsd": item.get("gsd") if item.get("gsd") is not None else props.get("gsd"),
                "acquisition_start": _clean_attr(
                    item.get("acquisition_start") or props.get("acquisition_start")
                )
                or "",
                "provider": _clean_attr(item.get("provider") or props.get("provider")) or "",
                "license": _clean_attr(item.get("license") or props.get("license")) or "",
            }
        )

    return summary


def write_csv(out_path: Path, rows: list[dict[str, Any]]) -> None:
    """Write per-point Esri coverage rows to a CSV file."""
    fieldnames = [
        "name",
        "kind",
        "lon",
        "lat",
        "res_m",
        "date",
        "sensor",
        "accuracy",
        "error",
    ]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            csv_row = dict(row)
            csv_row["res_m"] = "" if row["res_m"] is None else f"{row['res_m']:g}"
            writer.writerow(csv_row)


def print_summary(
    rows: list[dict[str, Any]],
    oam: dict[str, Any],
    service: str,
    out_path: Path,
) -> None:
    """Print Esri and OpenAerialMap coverage summary to stdout."""
    total_points = len(rows)
    error_rows = [r for r in rows if r["error"]]
    res_values = [r["res_m"] for r in rows if r["res_m"] is not None]
    dates = [r["date"] for r in rows if r["date"]]
    iso_dates = [d for d in dates if len(d) == 10 and d[4] == "-" and d[7] == "-"]
    date_pool = iso_dates if iso_dates else dates

    sensor_counts = Counter(r["sensor"] for r in rows if r["sensor"])
    coarse_points = [
        r for r in rows if r["res_m"] is not None and r["res_m"] > HIGH_RES_THRESHOLD_M
    ]

    print(f"Esri service: {service}")
    print(f"CSV written: {out_path}")
    print(
        f"Points queried: {total_points} "
        f"(with res_m: {len(res_values)}, errors/no-result: {len(error_rows)})"
    )

    if res_values:
        print(
            f"res_m (m): min={min(res_values):.4g}, "
            f"median={median(res_values):.4g}, max={max(res_values):.4g}"
        )
    else:
        print("res_m (m): N/A")

    if date_pool:
        print(f"Date range: {min(date_pool)} .. {max(date_pool)}")
    else:
        print("Date range: N/A")

    print("Sensors:")
    if sensor_counts:
        for sensor, count in sorted(sensor_counts.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  - {sensor}: {count}")
    else:
        print("  - (none)")

    print(f"Points with res_m > {HIGH_RES_THRESHOLD_M} m ({len(coarse_points)}):")
    if coarse_points:
        for r in coarse_points:
            print(
                f"  - {r['name']} ({r['lon']}, {r['lat']}): "
                f"res_m={r['res_m']:g}, date={r['date'] or 'N/A'}, "
                f"sensor={r['sensor'] or 'N/A'}"
            )
    else:
        print("  - None")

    if error_rows:
        print(f"Errors ({len(error_rows)}):")
        for r in error_rows:
            print(f"  - {r['name']} ({r['lon']}, {r['lat']}): {r['error']}")

    print("\nOpenAerialMap summary:")
    if oam["error"]:
        print(f"  Error: {oam['error']}")
    else:
        print(f"  Total found: {oam['total_found']} (returned: {len(oam['items'])})")
        for idx, item in enumerate(oam["items"], start=1):
            print(
                f"  {idx}. title={item['title'] or 'N/A'} | "
                f"gsd={item['gsd'] if item['gsd'] is not None else 'N/A'} | "
                f"acquisition_start={item['acquisition_start'] or 'N/A'} | "
                f"provider={item['provider'] or 'N/A'} | "
                f"license={item['license'] or 'N/A'}"
            )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Validate free Esri and OpenAerialMap imagery coverage over Lucknow."
    )
    parser.add_argument(
        "--esri-metadata-service",
        default=DEFAULT_ESRI_SERVICE,
        help=f"Esri MapServer service name (default: {DEFAULT_ESRI_SERVICE})",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT,
        help=f"Output CSV path (default: {DEFAULT_OUT})",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the imagery coverage check."""
    args = parse_args(argv)
    points = build_sample_points()

    rows: list[dict[str, Any]] = []
    for idx, point in enumerate(points):
        if idx > 0:
            time.sleep(REQUEST_DELAY_S)
        rows.append(query_esri_point(args.esri_metadata_service, point))

    time.sleep(REQUEST_DELAY_S)
    oam_summary = query_openaerialmap()

    out_path = Path(args.out)
    write_csv(out_path, rows)
    print_summary(rows, oam_summary, args.esri_metadata_service, out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
