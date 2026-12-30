"""Build an attribution and geometry inventory from a directory of glTF assets."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .scanner import (
    MODEL_EXTENSIONS,
    ModelEntry,
    build_model,
    build_stats,
    iter_model_files,
    parse_gltf_json,
)

SCHEMA_VERSION = 1
FRAME_BUDGET_MS = 1000 / 60
ATTRIBUTION_FIELDS = ("author", "license", "source")


def model_id(rel_path: str) -> str:
    """Stable, unique id: readable stem plus a hash of the full relative path."""
    stem = re.sub(r"[^a-z0-9]+", "-", Path(rel_path).stem.lower()).strip("-") or "model"
    return f"{stem}-{hashlib.sha1(rel_path.encode()).hexdigest()[:8]}"


def select_models(root: Path, assets: list[Any] | None) -> list[Path]:
    """Resolve the scene's model files, rejecting anything that leaves root."""
    root = root.resolve(strict=True)
    if assets is None:
        return sorted(iter_model_files(root))
    if not isinstance(assets, list):
        raise ValueError("assets must be a JSON list of paths relative to root")
    selected: list[Path] = []
    for item in assets:
        if not isinstance(item, str) or not item:
            raise ValueError(f"invalid asset entry: {item!r}")
        relative = Path(item)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"asset path must stay inside root: {item}")
        if relative.suffix.lower() not in MODEL_EXTENSIONS:
            raise ValueError(f"not a .glb/.gltf model: {item}")
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"asset resolves outside root: {item}")
        if not path.is_file():
            raise ValueError(f"asset not found: {item}")
        if path in selected:
            raise ValueError(f"duplicate asset: {item}")
        selected.append(path)
    return selected


def _embedded_source(path: Path) -> str | None:
    try:
        extras = (parse_gltf_json(path).get("asset") or {}).get("extras") or {}
    except (OSError, ValueError):
        return None
    source = extras.get("source") if isinstance(extras, dict) else None
    return source if isinstance(source, str) and source else None


def describe_model(entry: ModelEntry, path: Path, root: Path) -> dict[str, Any]:
    rel_path = path.relative_to(root).as_posix()
    model = {
        "id": model_id(rel_path),
        "rel_path": rel_path,
        "name": entry.name,
        "format": entry.format,
        "size_bytes": entry.size,
        "category": entry.category,
        "meshes": entry.meshes,
        "vertices": entry.vertices,
        "materials": entry.materials,
        "textures": entry.textures,
        "animations": entry.animations,
        "animated": entry.animations > 0,
        "title": entry.title,
        "author": entry.author,
        "license": entry.license,
        "source": None if entry.error else _embedded_source(path),
        "generator": entry.generator,
        "error": entry.error,
    }
    model["missing_attribution"] = [field for field in ATTRIBUTION_FIELDS if not model[field]]
    return model


def percentile(ordered: list[float], fraction: float) -> float:
    """Nearest-rank percentile of an ascending list."""
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def frame_stats(raw: Any) -> dict[str, Any]:
    """Summarise measured frame durations (ms); unknown without a trace."""
    if raw is None:
        return {"source": None, "count": 0, "p50_ms": None, "p95_ms": None,
                "share_over_budget": None, "budget_ms": round(FRAME_BUDGET_MS, 3)}
    source = None
    samples = raw
    if isinstance(raw, dict):
        source, samples = raw.get("source"), raw.get("frames_ms")
    if not isinstance(samples, list) or not samples:
        raise ValueError("frames must be a nonempty list of frame durations in milliseconds")
    for value in samples:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"frame duration is not a number: {value!r}")
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"frame duration must be finite and positive: {value!r}")
    ordered = sorted(float(value) for value in samples)
    over = sum(1 for value in ordered if value > FRAME_BUDGET_MS)
    return {"source": source, "count": len(ordered),
            "p50_ms": round(percentile(ordered, 0.5), 3),
            "p95_ms": round(percentile(ordered, 0.95), 3),
            "share_over_budget": round(over / len(ordered), 4),
            "budget_ms": round(FRAME_BUDGET_MS, 3)}


def build_inventory(root: Path, scene: str, assets: list[Any] | None = None,
                    frames: Any = None) -> dict[str, Any]:
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", scene):
        raise ValueError("scene must be a lowercase identifier such as 'garden'")
    root = root.expanduser().resolve(strict=True)
    paths = select_models(root, assets)
    entries = [build_model(path, root) for path in paths]
    models = [describe_model(entry, path, root) for entry, path in zip(entries, paths)]
    stats = build_stats(entries)
    stats.update(
        parse_errors=sum(1 for model in models if model["error"]),
        missing_author=sum(1 for model in models if "author" in model["missing_attribution"]),
        missing_license=sum(1 for model in models if "license" in model["missing_attribution"]),
        missing_source=sum(1 for model in models if "source" in model["missing_attribution"]),
    )
    stats.pop("projects", None)
    return {
        "schema_version": SCHEMA_VERSION,
        "scene": scene,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),

        "asset_selection": "explicit" if assets is not None else "scan",
        "models": models,
        "stats": stats,
        "frames": frame_stats(frames),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--scene", default="scene")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--frames", type=Path)
    parser.add_argument("--strict", action="store_true", help="Exit 1 on parse errors or missing attribution")
    args = parser.parse_args(argv)
    assets = json.loads(args.assets.read_text()) if args.assets else None
    frames = json.loads(args.frames.read_text()) if args.frames else None
    inventory = build_inventory(args.root, args.scene, assets, frames)
    if args.out.suffix.lower() != ".json" or args.out.exists():
        parser.error("Choose a new .json output file")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(inventory, stream, indent=2)
        stream.write("\n")
    stats = inventory["stats"]
    print(f"{args.out}: {stats['total_models']} models, {stats['animated']} animated, "
          f"{stats['total_vertices']} vertices, {stats['missing_license']} without a license")
    if args.strict and any(m["error"] or m["missing_attribution"] for m in inventory["models"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
