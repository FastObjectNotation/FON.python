"""Compiled queries and read-only indexed sources. Use each handle on one thread at a time."""

from __future__ import annotations

from contextlib import nullcontext
from ctypes import byref, c_int32, c_uint64
from os import PathLike
from typing import Any, Callable, Iterable, List, Optional, Tuple, Union

from . import _native as native
from ._collection import FonCollection
from ._errors import NotFoundError


Path = Union[str, PathLike]
Bytes = Union[bytes, bytearray, memoryview]
Scalar = Union[str, bool, int, float]


class NativeResource:
    """Keep the release operation and the handle together across shallow copies."""

    def __init__(self, handle: int, release: Callable[[int], None]) -> None:
        self.handle: int = handle
        self.release: Callable[[int], None] = release


    def close(self) -> None:
        if self.handle:
            handle: int = self.handle
            self.handle = 0
            self.release(handle)


    def require(self) -> int:
        if not self.handle:
            raise RuntimeError("This resource has been closed")
        return self.handle


    def __del__(self) -> None:
        self.close()


    def __copy__(self) -> NativeResource:
        return self


    def __deepcopy__(self, memo: Any) -> NativeResource:
        raise TypeError("Cannot copy a native resource")


class FonSelect:
    """An immutable SELECT plan, reusable across dumps and indexed sources."""

    def __init__(self, sql: str) -> None:
        data: bytes = native.encode_text(sql)
        err: native._FonError = native._FonError()
        handle: int = native.fon_select_parse(data, len(data), byref(err))
        self.resource: NativeResource = NativeResource(
            native.require_handle(handle, err, native.FON_ERROR_PARSE_FAILED), native.fon_select_free
        )


    @classmethod
    def parse(cls, sql: str) -> FonSelect:
        return cls(sql)


    def matches(self, record: FonCollection) -> bool:
        """Evaluate the WHERE clause without sorting or applying LIMIT."""
        if not isinstance(record, FonCollection):
            raise TypeError("expected FonCollection")
        matched: c_int32 = c_int32()
        err: native._FonError = native._FonError()
        rc: int = native.fon_select_matches(self.resource.require(), record._resolve(), byref(matched), byref(err))
        native.check(rc, err)
        return bool(matched.value)


    def close(self) -> None:
        self.resource.close()


    def __enter__(self) -> FonSelect:
        self.resource.require()
        return self


    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()


def run_select(
    handle: int,
    query: Union[str, FonSelect],
    max_threads: int,
    *,
    indexed: bool = False,
    ids_only: bool = False
) -> int:
    err: native._FonError = native._FonError()
    threads: int = native.int32_saturated(max_threads)
    with nullcontext(query) if isinstance(query, FonSelect) else FonSelect(query) as plan:
        compiled: int = plan.resource.require()
        rows: int
        if indexed:
            rows = native.fon_indexed_select(handle, compiled, threads, byref(err))
        else:
            rows = native.fon_dump_select(handle, compiled, threads, int(ids_only), byref(err))
        return native.require_handle(rows, err, native.FON_ERROR_PARSE_FAILED)


def collect_rows(rows: int) -> List[Tuple[int, FonCollection]]:
    try:
        ids: List[int] = native.read_array(native.fon_rows_ids, rows, native.TC_ULONG, None).tolist()
        records: List[Tuple[int, FonCollection]] = []
        err: native._FonError = native._FonError()
        for position, record_id in enumerate(ids):
            handle: int = native.fon_rows_take(rows, position, byref(err))
            record: FonCollection = FonCollection._adopt(native.require_handle(handle, err, native.FON_ERROR_NOT_FOUND))
            records.append((record_id, record))
        return records
    finally:
        native.fon_rows_free(rows)


def field_bytes(fields: Iterable[str]) -> bytes:
    if isinstance(fields, str):
        raise TypeError("expected an iterable of field names, e.g. ['canvasId']")
    keys: List[bytes] = []
    for field in fields:
        key: bytes = native.encode_text(field)
        if not key or b"\n" in key or b"\r" in key:
            raise ValueError("index fields must be nonempty and contain no line breaks")
        keys.append(key)
    return b"\n".join(keys)


def set_probe(probe: FonCollection, value: Scalar) -> None:
    if isinstance(value, bool):
        probe.add_bool("value", value)
    elif isinstance(value, int):
        if value < 0:
            probe.add_long("value", value)
        else:
            probe.add_ulong("value", value)
    elif isinstance(value, float):
        probe.add_double("value", value)
    elif isinstance(value, str):
        probe.add_string("value", value)
    else:
        raise TypeError("expected a boolean, integer, float or string")


def indexed_command(function: Callable[..., int], resource: NativeResource, data: bytes, flag: bool) -> None:
    err: native._FonError = native._FonError()
    rc: int = function(resource.require(), data, len(data), int(flag), byref(err))
    native.check(rc, err)


class FonIndexedFile:
    """Read records by ID or query. Keep the source unchanged while the index is in use."""

    def __init__(self, source: Union[Path, Bytes], fields: Iterable[str] = ()) -> None:
        is_path: bool = isinstance(source, (str, PathLike))
        data: bytes = native.path_bytes(source) if is_path else native.raw_bytes(source)
        keys: bytes = field_bytes(fields)
        err: native._FonError = native._FonError()
        handle: int = native.fon_indexed_open(data, len(data), int(is_path), keys, len(keys), byref(err))
        self.resource: NativeResource = NativeResource(
            native.require_handle(handle, err, native.FON_ERROR_PARSE_FAILED), native.fon_indexed_free
        )


    @classmethod
    def open(cls, path: Path, fields: Iterable[str] = ()) -> FonIndexedFile:
        """Scan a file once and retain a read-only file handle."""
        if not isinstance(path, (str, PathLike)):
            raise TypeError("expected a string or path-like object")
        return cls(path, fields)


    @classmethod
    def from_bytes(cls, data: Bytes, fields: Iterable[str] = ()) -> FonIndexedFile:
        """Index an owned copy of bytes supplied by the caller."""
        return cls(native.raw_bytes(data), fields)


    def get(self, record_id: int) -> Optional[FonCollection]:
        handle: int = self.resource.require()
        number: Optional[int] = native.find_id(record_id)
        if number is None:
            return None
        err: native._FonError = native._FonError()
        record: int = native.fon_indexed_get(handle, number, byref(err))
        if not record and err.code == native.FON_ERROR_NOT_FOUND:
            return None
        return FonCollection._adopt(native.require_handle(record, err, native.FON_ERROR_PARSE_FAILED))


    def byte_range(self, record_id: int) -> Optional[Tuple[int, int]]:
        """Return (start, exclusive end) including the line ending, or None."""
        handle: int = self.resource.require()
        number: Optional[int] = native.find_id(record_id)
        if number is None:
            return None
        start: c_uint64 = c_uint64()
        end: c_uint64 = c_uint64()
        err: native._FonError = native._FonError()
        rc: int = native.fon_indexed_range(handle, number, byref(start), byref(end), byref(err))
        if rc == native.FON_ERROR_NOT_FOUND:
            return None
        native.check(rc, err)
        return start.value, end.value


    def lookup(self, field: str, value: Scalar) -> Optional[List[int]]:
        """Return matching IDs, an empty list for a miss, or None if no index is usable."""
        key: bytes = native.encode_text(field)
        with FonCollection() as probe:
            set_probe(probe, value)
            try:
                return native.read_array(
                    native.fon_indexed_lookup, self.resource.require(), native.TC_ULONG, key, probe._resolve()
                ).tolist()
            except NotFoundError:
                return None


    def select(self, query: Union[str, FonSelect], max_threads: int = 0) -> List[Tuple[int, FonCollection]]:
        """Read owned projections without materializing the complete dump."""
        return collect_rows(run_select(self.resource.require(), query, max_threads, indexed=True))


    def create_index(self, field: str) -> None:
        indexed_command(native.fon_indexed_execute, self.resource, field_bytes([field]), True)


    def execute(self, sql: str) -> None:
        """Accept CREATE INDEX ON field. The source remains read-only."""
        indexed_command(native.fon_indexed_execute, self.resource, native.encode_text(sql), False)


    def detach(self) -> None:
        """Release the source while keeping offsets and field indexes in memory."""
        err: native._FonError = native._FonError()
        native.check(native.fon_indexed_detach(self.resource.require(), byref(err)), err)


    def rebind_bytes(self, data: Bytes) -> None:
        """Attach identical bytes without rescanning. Only length is checked."""
        indexed_command(native.fon_indexed_rebind, self.resource, native.raw_bytes(data), False)


    def rebind_file(self, path: Path) -> None:
        """Attach a file with identical contents. Only length is checked."""
        indexed_command(native.fon_indexed_rebind, self.resource, native.path_bytes(path), True)


    def close(self) -> None:
        self.resource.close()


    def __len__(self) -> int:
        return int(native.fon_indexed_size(self.resource.require()))


    def __enter__(self) -> FonIndexedFile:
        self.resource.require()
        return self


    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()
