import json
from gltf_inspect.scene import build_inventory


def test_partial_attribution(tmp_path):
    for name, extras in [
        ("lantern", {"author": "Demo Studio"}),
        ("bridge", {"source": "https://example.org/bridge", "license": "CC0-1.0"}),
    ]:
        data = {"asset": {"version": "2.0", "extras": extras}}
        (tmp_path / f"{name}.gltf").write_text(json.dumps(data))

    inventory = build_inventory(tmp_path, "demo")
    for key in ("missing_author", "missing_license", "missing_source"):
        assert inventory["stats"][key] == 1
    missing = {m["name"]: m["missing_attribution"] for m in inventory["models"]}
    assert missing == {"lantern": ["license", "source"], "bridge": ["author"]}
