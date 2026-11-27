"""Smoke test for nyaraka.utils.hashing."""
import tempfile
from pathlib import Path

from nyaraka.utils import hashing


def main() -> None:
    h = hashing.sha256_bytes(b"abc")
    expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert h == expected, h
    print("sha256_bytes: ok")

    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"abc")
        path = f.name
    try:
        assert hashing.sha256_file(path) == h
        print("sha256_file: ok")
    finally:
        Path(path).unlink()

    a = hashing.canonical_json({"b": 2, "a": 1})
    b = hashing.canonical_json({"a": 1, "b": 2})
    assert a == b == chr(123) + chr(34) + "a" + chr(34) + ":1," + chr(34) + "b" + chr(34) + ":2" + chr(125), a
    print("canonical_json deterministic: ok")

    j1 = hashing.sha256_json({"x": [1, 2, 3], "y": None})
    j2 = hashing.sha256_json({"y": None, "x": [1, 2, 3]})
    assert j1 == j2
    print("sha256_json deterministic: ok")


if __name__ == "__main__":
    main()
