import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import List, Tuple

from fon import (
    FonCollection, FonDump, FonError, FonIndexedFile, FonSelect, InvalidArgumentError, StaleViewError, set_raw_unpack
)


DRAWING: str = (
    'canvasId=i:37,x=i:10,y=i:5,meta=o:{z=i:1},layer=s:"ink"\r\n'
    'canvasId=i:2,x=i:25,y=i:8,layer=s:"paper"\r\n'
    'canvasId=i:37,x=i:20,y=i:9,meta=o:{z=i:9},layer=s:"ink"\r\n'
)
SQL: str = "SELECT x, meta.z, absent WHERE canvasId IN (37, 99) AND x BETWEEN 10 AND 20 ORDER BY x DESC LIMIT 2"


class QueryTests(unittest.TestCase):
    def test_compiled_select_and_owned_results(self) -> None:
        with FonDump.deserialize(DRAWING) as dump, FonSelect.parse(SQL) as query:
            self.assertTrue(query.matches(dump[0]))
            self.assertFalse(query.matches(dump[1]))
            self.assertEqual(dump.select_ids(query, 2), [2, 0])
            self.assertEqual(dump.select_ids("SELECT * LIMIT 0"), [])
            rows: List[Tuple[int, FonCollection]] = dump.select(query)
            self.assertEqual([row[0] for row in rows], [2, 0])
            rows[1][1].set_int("x", 123)
            self.assertEqual(dump[0].get_int("x"), 10)
        self.assertEqual(rows[0][1].keys(), ["x", "meta.z"])
        self.assertEqual(rows[0][1].get_int("meta.z"), 9)
        with self.assertRaises(RuntimeError):
            query.matches(rows[0][1])


    def test_update_and_delete_validate_views(self) -> None:
        with FonDump.deserialize(DRAWING) as dump:
            record: FonCollection = dump[0]
            child: FonCollection = record.get_collection("meta")
            other: FonCollection = dump[2].get_collection("meta")
            with self.assertRaises(InvalidArgumentError):
                dump.execute("UPDATE SET x = x + 1, y = y / 0 WHERE canvasId = 37")
            self.assertEqual(record.get_int("x"), 10)
            self.assertEqual(child.get_int("z"), 1)
            self.assertEqual(dump.execute("UPDATE SET x = x * 3, y = y - 1 WHERE x = 10", 2), 1)
            self.assertEqual((record.get_int("x"), record.get_int("y")), (30, 4))
            with self.assertRaises(StaleViewError):
                child.get_int("z")
            self.assertEqual(other.get_int("z"), 9)
            self.assertEqual(dump.execute("DELETE WHERE x = 30"), 1)
            with self.assertRaises(StaleViewError):
                record.keys()
            with self.assertRaises(FonError):
                dump.execute("DELETE")


    def test_maximum_id_and_invalid_query(self) -> None:
        with FonDump() as dump:
            dump.add(2**64 - 1, FonCollection())
            self.assertEqual(dump.select_ids("SELECT *"), [2**64 - 1])
            with self.assertRaises(FonError):
                dump.select("SELECT * WHERE x =")
        with self.assertRaises(RuntimeError):
            dump.select("SELECT *")


    def test_indexed_path_and_retained_index(self) -> None:
        data: bytes = DRAWING.encode()
        with TemporaryDirectory() as folder:
            path: Path = Path(folder) / "canvas.fon"
            path.write_bytes(data)
            with FonIndexedFile.open(path, ["canvasId"]) as source, FonSelect.parse(SQL) as query:
                self.assertEqual(len(source), 3)
                self.assertEqual(source.byte_range(0), (0, data.index(b"\n") + 1))
                self.assertIsNone(source.byte_range(4))
                self.assertIsNone(source.get(4))
                self.assertEqual(source.lookup("canvasId", 37), [0, 2])
                self.assertEqual(source.lookup("canvasId", 300), [])
                self.assertIsNone(source.lookup("layer", "ink"))
                source.execute("CREATE INDEX ON layer")
                source.create_index("x")
                self.assertEqual(source.lookup("layer", "ink"), [0, 2])
                self.assertEqual(source.lookup("x", 20.0), [2])
                rows: List[Tuple[int, FonCollection]] = source.select(query, 2)
                self.assertEqual([row[0] for row in rows], [2, 0])
                source.detach()
                self.assertEqual(source.lookup("canvasId", 37), [0, 2])
                with self.assertRaises(InvalidArgumentError):
                    source.get(0)
                with self.assertRaises(InvalidArgumentError):
                    source.rebind_bytes(data[:-1])
                source.rebind_bytes(data)
                self.assertEqual(source.select("SELECT x LIMIT 1")[0][1].get_int("x"), 10)
                source.detach()
                source.rebind_file(path)
                self.assertEqual(source.get(1).get_string("layer"), "paper")
            self.assertEqual(rows[0][1].get_int("meta.z"), 9)
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(path.read_bytes(), data)
            with self.assertRaises(RuntimeError):
                source.select(query)


    def test_project_one_canvas_without_decoding_other_assets(self) -> None:
        data: bytes = b"".join(
            f'canvasId=i:{index},x=i:5,image=r:"bad"\n'.encode() for index in range(50)
        )
        set_raw_unpack(True)
        try:
            with FonIndexedFile.from_bytes(data, ["canvasId"]) as source:
                rows: List[Tuple[int, FonCollection]] = source.select("SELECT x, x WHERE canvasId = 37")
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][0], 37)
                self.assertEqual(rows[0][1].serialize(), "x=i:5")
                with self.assertRaises(FonError):
                    source.select("SELECT image WHERE canvasId = 37")
        finally:
            set_raw_unpack(False)


    def test_bytes_skip_unrequested_bad_data_and_handle_large_lookups(self) -> None:
        data: bytearray = bytearray(b"canvasId=i:7,x=i:1\n" * 350 + b"canvasId=i:9,x=i:oops")
        with FonIndexedFile.from_bytes(data, ["canvasId"]) as source:
            data.clear()
            self.assertEqual(source.lookup("canvasId", 7), list(range(350)))
            self.assertEqual(len(source.select("SELECT x WHERE canvasId = 7")), 350)
            with self.assertRaises(FonError):
                source.get(350)
            with self.assertRaises(FonError):
                source.execute("DELETE WHERE canvasId = 9")
        with self.assertRaises(ValueError):
            FonIndexedFile.from_bytes(b"", ["a\nb"])
        with FonIndexedFile.from_bytes(b"key=g:18446744073709551615,ok=b:1", ["key", "ok"]) as source:
            self.assertEqual(source.lookup("key", 2**64 - 1), [0])
            self.assertEqual(source.lookup("ok", True), [0])
