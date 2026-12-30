import json
import pytest
from gltf_inspect.scene import main


def test_strict_writes_relocatable_report(tmp_path):
    (tmp_path / "bad.gltf").write_text('{"asset": {"version": "2.0"}, "meshes": [null]}')
    output = tmp_path / "report.json"
    args = ["--root", str(tmp_path), "--out", str(output), "--strict"]
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 1
    assert json.loads(output.read_text())["stats"]["parse_errors"] == 1
    assert str(tmp_path) not in output.read_text()
    with pytest.raises(SystemExit) as exists:
        main(args)
    assert exists.value.code == 2
