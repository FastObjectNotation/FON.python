import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from fon import FON_ERROR_SOURCE_MODIFIED, FonCollection, FonError, FonLazyFile


class TestLazyFile(unittest.TestCase):
    def test_save_and_detect_source_change(self) -> None:
        with TemporaryDirectory() as folder:
            source: Path = Path(folder) / "source.fon"
            destination: Path = Path(folder) / "out.fon"
            source.write_bytes(b'id=i:1,p=r:"00000",title=s:"test"\r\n')
            with FonLazyFile(source, fields=["title"]) as doc:
                self.assertEqual(len(doc), 1)
                with doc.get(0) as row:
                    self.assertEqual(row.get_int("id"), 1)
                self.assertEqual(doc.preload(max_bytes=6), 1)
                with doc.load(0, "p") as payload:
                    self.assertEqual(payload.get_raw("p"), bytes(4))
                doc.unload(0, "p")
                with FonCollection() as patch:
                    patch.add_int("id", 2)
                    doc.update(0, patch)
                doc.save_new(destination)
                expected: bytes = source.read_bytes().replace(b"i:1", b"i:2")
                self.assertEqual(doc.serialize(), expected)
                self.assertEqual(destination.read_bytes(), expected)
                source.write_bytes(b"id=i:9")
                with self.assertRaises(FonError) as error:
                    doc.verify()
                self.assertEqual(error.exception.code, FON_ERROR_SOURCE_MODIFIED)


    def test_concurrent_snapshots_survive_unload_and_close(self) -> None:
        with FonLazyFile(b"score=i:123", fields=["score"]) as doc:
            with ThreadPoolExecutor(max_workers=4) as executor:
                pending: list[Future[FonCollection]] = [executor.submit(doc.load, 0, "score") for i in range(16)]
            doc.unload(0, "score")
        for result in pending:
            with result.result() as row:
                self.assertEqual(row.get_int("score"), 123)
