import json
import struct
from pathlib import Path

import pytest

from gltf_inspect.scene import build_inventory, frame_stats, main, model_id


def gltf(animations=0, extras=None, vertices=3):
    return {
        "asset": {"version": "2.0", "generator": "test", "extras": extras or {}},
        "accessors": [{"count": vertices}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "materials": [{}],
        "nodes": [{"mesh": 0}],
        "animations": [{"channels": []}] * animations,
    }


def write_glb(path: Path, document: dict) -> None:
    chunk = json.dumps(document).encode()
    chunk += b" " * (-len(chunk) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(chunk))
                     + struct.pack("<I4s", len(chunk), b"JSON") + chunk)


@pytest.fixture
def scene_root(tmp_path):
    root = tmp_path / "attached_assets"
    (root / "props").mkdir(parents=True)
    write_glb(root / "props" / "lantern.glb", gltf(
        animations=2, vertices=1200,
        extras={"title": "Lantern", "author": "modeler", "license": "CC-BY-4.0",
                "source": "https://example.org/models/lantern"}))
    (root / "garden_region.gltf").write_text(json.dumps(gltf(vertices=50000)))
    (root / "broken.glb").write_bytes(b"not a model")
    (root / "unused.glb").write_bytes(b"")
    return root


def test_explicit_assets_report_animation_size_and_attribution(scene_root):
    inventory = build_inventory(scene_root, "garden", ["props/lantern.glb", "garden_region.gltf"])

    assert inventory["scene"] == "garden" and inventory["asset_selection"] == "explicit"
    lantern, region = inventory["models"]
    assert lantern["rel_path"] == "props/lantern.glb"
    assert (lantern["animated"], lantern["animations"], lantern["vertices"]) == (True, 2, 1200)
    assert (lantern["author"], lantern["license"]) == ("modeler", "CC-BY-4.0")
    assert lantern["source"] == "https://example.org/models/lantern"
    assert lantern["missing_attribution"] == []
    assert region["animated"] is False
    assert region["missing_attribution"] == ["author", "license", "source"]
    assert inventory["stats"]["total_models"] == 2
    assert inventory["stats"]["animated"] == 1
    assert inventory["stats"]["total_vertices"] == 51200
    assert inventory["stats"]["missing_license"] == 1
    assert inventory["frames"]["count"] == 0 and inventory["frames"]["p95_ms"] is None


def test_ids_are_stable_and_unique_per_path():
    assert model_id("a/tree.glb") == model_id("a/tree.glb")
    assert model_id("a/tree.glb") != model_id("b/tree.glb")
    assert model_id("a/tree.glb").startswith("tree-")


def test_scan_mode_includes_parse_errors(scene_root):
    inventory = build_inventory(scene_root, "garden")
    assert inventory["asset_selection"] == "scan"
    assert inventory["stats"]["total_models"] == 4
    assert inventory["stats"]["parse_errors"] == 2
    broken = next(model for model in inventory["models"] if model["name"] == "broken")
    assert broken["error"] and broken["source"] is None


@pytest.mark.parametrize("assets", [
    ["../outside.glb"],
    ["/etc/hosts.glb"],
    ["props/missing.glb"],
    ["garden_region.gltf", "garden_region.gltf"],
    ["notes.txt"],
    [42],
    "garden_region.gltf",
])
def test_rejects_unsafe_or_invalid_asset_lists(scene_root, assets):
    with pytest.raises(ValueError):
        build_inventory(scene_root, "garden", assets)


def test_rejects_symlink_out_of_root(scene_root, tmp_path):
    outside = tmp_path / "outside.glb"
    write_glb(outside, gltf())
    (scene_root / "link.glb").symlink_to(outside)
    with pytest.raises(ValueError, match="outside root"):
        build_inventory(scene_root, "garden", ["link.glb"])


def test_frame_stats_use_measured_durations():
    stats = frame_stats({"source": "headless trace", "frames_ms": [10, 16, 17, 20, 40] + [16] * 15})
    assert stats["source"] == "headless trace"
    assert stats["count"] == 20
    assert stats["p50_ms"] == 16
    assert stats["p95_ms"] == 20
    assert stats["share_over_budget"] == 0.15
    assert frame_stats([16.0, 33.4])["source"] is None


@pytest.mark.parametrize("frames", [
    [], [16, float("nan")], [16, float("inf")], [0], [-1], ["16"], [True], {"frames_ms": None},
])
def test_frame_stats_reject_invalid_samples(frames):
    with pytest.raises(ValueError):
        frame_stats(frames)


def test_cli_writes_inventory(scene_root, tmp_path, capsys):
    assets = tmp_path / "assets.json"
    assets.write_text(json.dumps(["props/lantern.glb"]))
    frames = tmp_path / "frames.json"
    frames.write_text(json.dumps([16.5, 17.0, 33.0]))
    out = tmp_path / "inventory" / "garden.json"

    main(["--root", str(scene_root), "--scene", "garden", "--assets", str(assets),
          "--frames", str(frames), "--out", str(out)])

    inventory = json.loads(out.read_text())
    assert [model["name"] for model in inventory["models"]] == ["lantern"]
    assert inventory["frames"]["count"] == 3
    assert "1 models, 1 animated" in capsys.readouterr().out


def test_scene_name_must_be_an_identifier(scene_root):
    with pytest.raises(ValueError):
        build_inventory(scene_root, "../garden")
