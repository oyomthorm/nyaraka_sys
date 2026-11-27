"""Smoke test for nyaraka.services.storage."""
import os
import tempfile
from pathlib import Path


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["NYARAKA_STORAGE_ROOT"] = tmp

        from nyaraka.services import storage

        data = b"hello nyaraka"
        uri, sha = storage.put("masters", data)
        print(f"put -> uri={uri} sha={sha}")
        assert uri == f"masters/{sha}"
        assert storage.get_bytes(uri) == data
        print("get_bytes: ok")

        uri2, sha2 = storage.put("masters", data)
        assert (uri, sha) == (uri2, sha2)
        print("dedup idempotent: ok")

        try:
            storage.put("nope", data)
            raise AssertionError("expected ValueError")
        except ValueError:
            print("bad bucket rejected: ok")

        assert storage.root() == Path(tmp)
        assert storage.exists(uri)
        print("root + exists: ok")

    del os.environ["NYARAKA_STORAGE_ROOT"]


if __name__ == "__main__":
    main()
