# glTF Inspect

Scan a folder of .glb and .gltf files for geometry counts, animation counts and missing attribution. The CLI reads the JSON chunk of a GLB without loading its binary mesh data. No network, API key or rendering engine is required.

## First report

From a clone with Python 3.11 or later, run the following in a virtual environment.

```sh
python -m pip install .
gltf-inspect --root examples --out inventory.json --strict
```

The sample includes one node with attribution. Open the JSON to see the relative path, missing fields and totals. Use a new output filename for each run. Existing files are protected.

## Check a scene

```sh
gltf-inspect --root ./models --scene garden --out garden.json \
  --assets assets.json --frames frames.json
```

- Omit `--assets` to scan the directory. To select files, supply a JSON list such as `["props/lamp.glb", "tree.gltf"]`. Paths must stay inside the root.
- Optional `--frames` accepts measured durations in milliseconds, e.g. `[12, 14, 16, 22]`. Reports include p50, p95 and the fraction exceeding 16.67 ms. The tool does not render or benchmark the scene.
- `--strict` writes the report and exits 1 for parse errors or missing author, license or source. These fields come from `asset.extras`. Check the actual permissions separately.
- Vertex counts sum POSITION accessor counts per primitive. Shared geometry can be counted more than once. This is an inventory tool, not a glTF conformance validator.

## Python

```python
from pathlib import Path
from gltf_inspect.scene import build_inventory

report = build_inventory(Path("examples"), "demo")
print(report["stats"])
```

Run tests with `python -m pip install ".[test]"` and `python -m pytest -q`.

[MIT license](LICENSE)
