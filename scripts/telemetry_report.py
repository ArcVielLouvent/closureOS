#!/usr/bin/env python3
"""
Closure OS — Per-Job & Cross-Job Resource Telemetry Reporter
Calculates RAM, CPU, Power (W / Wh), and Storage (GB) deltas per CI job and aggregates
all jobs into a single comparison report + Markdown summary for GitHub Actions Artifacts.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List


def summarize_csv(job_name: str, csv_path: Path) -> Dict[str, Any]:
    rows: List[Dict[str, float]] = []
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                try:
                    rows.append(
                        {
                            "elapsed_s": float(r["elapsed_s"]),
                            "cpu_pct": float(r["cpu_pct"]),
                            "ram_used_mb": float(r["ram_used_mb"]),
                            "ram_total_mb": float(r["ram_total_mb"]),
                            "ram_pct": float(r["ram_pct"]),
                            "disk_used_gb": float(r["disk_used_gb"]),
                            "disk_avail_gb": float(r["disk_avail_gb"]),
                            "disk_pct": float(r["disk_pct"]),
                            "power_watts": float(r["power_watts"]),
                        }
                    )
                except (KeyError, ValueError):
                    continue

    if not rows:
        return {"job": job_name, "samples": 0}

    duration_s = max(1.0, rows[-1]["elapsed_s"] - rows[0]["elapsed_s"])
    avg_power = sum(r["power_watts"] for r in rows) / len(rows)
    energy_wh = (avg_power * duration_s) / 3600.0

    return {
        "job": job_name,
        "samples": len(rows),
        "duration_s": round(duration_s, 1),
        "cpu_pct": {
            "start": round(rows[0]["cpu_pct"], 2),
            "avg": round(sum(r["cpu_pct"] for r in rows) / len(rows), 2),
            "peak": round(max(r["cpu_pct"] for r in rows), 2),
            "end": round(rows[-1]["cpu_pct"], 2),
        },
        "ram_mb": {
            "total": round(rows[0]["ram_total_mb"], 1),
            "start": round(rows[0]["ram_used_mb"], 1),
            "avg": round(sum(r["ram_used_mb"] for r in rows) / len(rows), 1),
            "peak": round(max(r["ram_used_mb"] for r in rows), 1),
            "end": round(rows[-1]["ram_used_mb"], 1),
            "delta": round(rows[-1]["ram_used_mb"] - rows[0]["ram_used_mb"], 1),
        },
        "disk_gb": {
            "start_used": round(rows[0]["disk_used_gb"], 2),
            "peak_used": round(max(r["disk_used_gb"] for r in rows), 2),
            "end_used": round(rows[-1]["disk_used_gb"], 2),
            "delta_gb": round(rows[-1]["disk_used_gb"] - rows[0]["disk_used_gb"], 2),
            "min_avail_gb": round(min(r["disk_avail_gb"] for r in rows), 2),
        },
        "power": {
            "avg_watts": round(avg_power, 2),
            "peak_watts": round(max(r["power_watts"] for r in rows), 2),
            "estimated_energy_wh": round(energy_wh, 4),
        },
    }


def render_markdown_table(summaries: List[Dict[str, Any]]) -> str:
    lines = [
        "# Closure OS — Resource Telemetry Delta Report (RAM / CPU / Power / Storage)",
        "",
        "| Job | Duration (s) | CPU Avg / Peak (%) | RAM Start → Peak → End (MB, Δ) | Disk Start → End (GB, Δ) | Power Avg / Peak (W) | Est. Energy (Wh) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summaries:
        if s.get("samples", 0) == 0:
            lines.append(f"| `{s['job']}` | 0 | N/A | N/A | N/A | N/A | N/A |")
            continue
        lines.append(
            f"| `{s['job']}` | {s['duration_s']} | "
            f"{s['cpu_pct']['avg']}% / {s['cpu_pct']['peak']}% | "
            f"{s['ram_mb']['start']} → {s['ram_mb']['peak']} → {s['ram_mb']['end']} (Δ {s['ram_mb']['delta']:+}) | "
            f"{s['disk_gb']['start_used']} → {s['disk_gb']['end_used']} (Δ {s['disk_gb']['delta_gb']:+}) | "
            f"{s['power']['avg_watts']}W / {s['power']['peak_watts']}W | "
            f"{s['power']['estimated_energy_wh']} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS Telemetry Reporter")
    parser.add_argument("--summarize-job", help="Single job name to summarize")
    parser.add_argument("--input", help="Input CSV path (single job) or root directory (aggregate)")
    parser.add_argument("--output", required=True, help="Output directory")
    parser.add_argument("--aggregate", action="store_true", help="Aggregate all summary.json files under --input")
    args = parser.parse_args()

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.summarize_job:
        summary = summarize_csv(args.summarize_job, Path(args.input))
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        md = render_markdown_table([summary])
        (out_dir / "summary.md").write_text(md, encoding="utf-8")
        print(md)
        return 0

    if args.aggregate:
        root = Path(args.input)
        summaries = []
        for p in sorted(root.rglob("summary.json")):
            try:
                summaries.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                continue
        (out_dir / "all_jobs_telemetry.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")
        md = render_markdown_table(summaries)
        (out_dir / "all_jobs_telemetry.md").write_text(md, encoding="utf-8")
        print(md)
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
