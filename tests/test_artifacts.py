import base64

import pytest

from arc.runtime.artifacts import decode_files, freeze, manifest


@pytest.mark.parametrize(
    "name", ["", "..", "../a", "a/../evil", "/absolute", "a//b", "a\\b", "s\x00cript", "a/./b"]
)
def test_unsafe_filenames(name):
    with pytest.raises(ValueError):
        decode_files({name: "dGVzdA=="})


def test_freeze(tmp_path):
    assert manifest(tmp_path) == {}
    program = {"main.py": base64.b64encode(b"print(7)").decode(), "data/table": "YQ=="}
    frozen = freeze(tmp_path / "delivery", program, "notes")
    assert (tmp_path / "delivery/program/data/table").read_bytes() == b"a"
    assert set(frozen) == {"program/main.py", "program/data/table", "report.md"}
    with pytest.raises(ValueError):
        freeze(tmp_path / "no-main", {}, "no")
    with pytest.raises(ValueError):
        decode_files({"app": "YQ==", "app/file": "YQ=="})
    with pytest.raises(ValueError):
        decode_files({"file": "bad-base64"})
