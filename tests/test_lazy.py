from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from fon import FON_ERROR_SOURCE_MODIFIED, FonCollection, FonError, FonLazyFile


def test_lazy_file(tmp_path: Path) -> None:
    source: Path = tmp_path / "source.fon"
    destination: Path = tmp_path / "out.fon"
    source.write_bytes(b'id=i:1,p=r:"00000",title=s:"test"\r\n')
    with FonLazyFile(source, fields=["title"]) as doc:
        assert len(doc) == 1
        assert doc.get(0).get_int("id") == 1
        assert doc.preload(max_bytes=6) == 1
        assert doc.load(0, "p").get_raw("p") == bytes(4)
        doc.unload(0, "p")
        patch: FonCollection = FonCollection()
        patch.add_int("id", 2)
        doc.update(0, patch)
        doc.save_new(destination)
        assert doc.serialize() == destination.read_bytes() == source.read_bytes().replace(b"i:1", b"i:2")
        source.write_bytes(b"id=i:9")
        with pytest.raises(FonError) as error:
            doc.verify()
        assert error.value.code == FON_ERROR_SOURCE_MODIFIED


def test_concurrent_snapshots_survive_unload_and_close() -> None:
    with FonLazyFile(b"score=i:123", fields=["score"]) as doc:
        with ThreadPoolExecutor(max_workers=4) as executor:
            results: list[FonCollection] = list(executor.map(lambda i: doc.load(0, "score"), range(16)))
        doc.unload(0, "score")
    for row in results:
        with row:
            assert row.get_int("score") == 123
