"""Scanner for glTF binary (.glb) and glTF (.gltf) exports."""

from __future__ import annotations

import json
import os
import struct
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

MODEL_EXTENSIONS = {".glb", ".gltf"}
PRUNE_DIRS = {
    ".git",
    "node_modules",
    ".build",
    "Pods",
    "Carthage",
    "DerivedData",
    "dist",
    "build",
    ".cache",
    ".venv",
    "venv",
    "__pycache__",
}

MODEL_CATEGORIES = ("character", "environment", "effect", "prop", "model")

_ENVIRONMENT_KEYWORDS = (
    "ocean",
    "cloud",
    "grass",
    "mountain",
    "island",
    "isle",
    "map",
    "sphere",
    "sky",
    "terrain",
    "tree",
    "water",
    "wave",
    "lighthouse",
    "stage",
    "world",
    "environment",
    "scene",
)
_EFFECT_KEYWORDS = (
    "storm",
    "rain",
    "thunder",
    "drop",
    "smoke",
    "fire",
    "vfx",
    "effect",
    "explosion",
    "spark",
    "lightning",
)
_PROP_KEYWORDS = (
    "chair",
    "table",
    "door",
    "window",
    "weapon",
    "sword",
    "lamp",
    "car",
    "truck",
    "sign",
)


@dataclass(slots=True)
class ModelEntry:
    path: str
    rel_path: str
    name: str
    format: str
    project: str
    project_path: str
    size: int
    mtime: float
    meshes: int
    materials: int
    animations: int
    nodes: int
    textures: int
    vertices: int
    generator: str | None
    gltf_version: str | None
    title: str | None
    author: str | None
    license: str | None
    category: str
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def iter_model_files(root: Path) -> list[Path]:
    """Return all supported model files under root."""
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name
            for name in dirnames
            if name not in PRUNE_DIRS and not name.endswith(".app")
        ]
        for name in filenames:
            if Path(name).suffix.lower() in MODEL_EXTENSIONS and not (Path(dirpath) / name).is_symlink():
                out.append(Path(dirpath) / name)
    return out


def parse_gltf_json(file_path: Path) -> dict[str, Any]:
    """Return glTF JSON. For GLB, read only the JSON chunk, not the BIN chunk."""
    ext = file_path.suffix.lower()
    if ext == ".glb":
        with file_path.open("rb") as file:
            header = file.read(20)
            if len(header) < 20 or header[0:4] != b"glTF":
                raise ValueError("not a valid GLB: bad magic")
            chunk_length = struct.unpack_from("<I", header, 12)[0]
            if header[16:20] != b"JSON":
                raise ValueError("not a valid GLB: first chunk is not JSON")
            if chunk_length > file_path.stat().st_size - 20:
                raise ValueError("truncated GLB JSON chunk")
            return json.loads(file.read(chunk_length))
    if ext == ".gltf":
        return json.loads(file_path.read_text(encoding="utf-8"))
    raise ValueError(f"unsupported model extension: {ext}")


def _count_vertices(gltf: dict[str, Any]) -> int:
    accessors = gltf.get("accessors", [])
    vertices = 0
    for mesh in gltf.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            position_index = primitive.get("attributes", {}).get("POSITION")
            if isinstance(position_index, int) and 0 <= position_index < len(accessors):
                vertices += int(accessors[position_index].get("count", 0) or 0)
    return vertices


def _categorize(name: str, animations: int) -> str:
    lowered = name.lower()
    if any(keyword in lowered for keyword in _EFFECT_KEYWORDS):
        return "effect"
    if any(keyword in lowered for keyword in _ENVIRONMENT_KEYWORDS):
        return "environment"
    if any(keyword in lowered for keyword in _PROP_KEYWORDS):
        return "prop"
    if animations > 0:
        return "character"
    return "model"


def _nearest_project(file_path: Path, root: Path) -> Path:
    directory = file_path.parent
    while True:
        if (directory / "package.json").exists() or list(directory.glob("*.xcodeproj")):
            return directory
        if directory == root or directory.parent == directory:
            return root
        directory = directory.parent


def build_model(file_path: Path, root: Path | None = None) -> ModelEntry:
    """Parse one model file into a ModelEntry. Parse errors are captured in entry.error."""
    file_path = file_path.expanduser().resolve()
    root = root.expanduser().resolve() if root else file_path.parent
    ext = file_path.suffix.lower()

    try:
        stat = file_path.stat()
        size, mtime = stat.st_size, stat.st_mtime
    except OSError:
        size, mtime = 0, 0.0

    try:
        rel_path = str(file_path.relative_to(root))
    except ValueError:
        rel_path = file_path.name

    project = _nearest_project(file_path, root)
    base = dict(
        path=str(file_path),
        rel_path=rel_path,
        name=file_path.stem,
        format=ext,
        project=project.name,
        project_path=str(project),
        size=size,
        mtime=mtime,
        meshes=0,
        materials=0,
        animations=0,
        nodes=0,
        textures=0,
        vertices=0,
        generator=None,
        gltf_version=None,
        title=None,
        author=None,
        license=None,
        category="model",
    )

    try:
        gltf = parse_gltf_json(file_path)
        if not isinstance(gltf, dict) or not isinstance(gltf.get("asset"), dict):
            raise ValueError("missing asset object")
        if not isinstance(gltf["asset"].get("extras", {}), dict):
            gltf["asset"]["extras"] = {}
        for key in ("animations", "meshes", "materials", "nodes", "textures", "accessors"):
            if not isinstance(gltf.get(key, []), list):
                raise ValueError(f"invalid {key} array")
        vertex_count = _count_vertices(gltf)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, struct.error) as exc:
        return ModelEntry(**base, error=str(exc).replace(str(file_path), rel_path)[:200])

    asset = gltf.get("asset", {}) or {}
    extras = asset.get("extras", {}) or {}
    animations = len(gltf.get("animations", []))

    base.update(
        meshes=len(gltf.get("meshes", [])),
        materials=len(gltf.get("materials", [])),
        animations=animations,
        nodes=len(gltf.get("nodes", [])),
        textures=len(gltf.get("textures", [])),
        vertices=vertex_count,
        generator=asset.get("generator"),
        gltf_version=asset.get("version"),
        title=extras.get("title"),
        author=extras.get("author"),
        license=extras.get("license"),
        category=_categorize(file_path.stem, animations),
    )
    return ModelEntry(**base)


def scan_models(root: Path) -> tuple[list[ModelEntry], dict[str, Any]]:
    """Scan a directory and return model entries plus scan metadata."""
    root = root.expanduser().resolve()
    files = iter_model_files(root)
    entries = [build_model(file_path, root) for file_path in files]
    entries.sort(key=lambda entry: (entry.category, entry.name.lower()))
    return entries, {
        "files_scanned": len(files),
        "models_found": len(entries),
        "parse_errors": sum(1 for entry in entries if entry.error),
    }


def build_stats(entries: list[ModelEntry]) -> dict[str, Any]:
    by_category: dict[str, int] = {category: 0 for category in MODEL_CATEGORIES}
    projects: set[str] = set()
    animated = 0
    total_vertices = 0
    total_size = 0

    for entry in entries:
        by_category[entry.category] = by_category.get(entry.category, 0) + 1
        projects.add(entry.project_path)
        if entry.animations:
            animated += 1
        total_vertices += entry.vertices
        total_size += entry.size

    return {
        "total_models": len(entries),
        "animated": animated,
        "projects": len(projects),
        "total_vertices": total_vertices,
        "total_size": total_size,
        "by_category": by_category,
    }
