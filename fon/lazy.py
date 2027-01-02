from __future__ import annotations

from ctypes import byref, c_int64
from os import PathLike
from threading import RLock
from typing import Any, Iterable, Union

from . import _native as native
from ._collection import FonCollection
from .query import Bytes, NativeResource, Path, field_bytes


def rules(types: str, fields: Iterable[str], limit: int) -> bytes:
    if not isinstance(limit, int) or not -1 <= limit < 2**63:
        raise ValueError("expected an encoded byte limit")
    if "\n" in types or "\r" in types:
        raise ValueError("expected FON type letters")
    names: bytes = field_bytes(fields)
    return native.encode_text(types) + (b"\n" + names if names else b"")


class FonLazyFile:
    """A seekable source with explicitly resident fields. Calls on one instance are serialized."""

    def __init__(
        self, source: Union[Path, Bytes], *, types: str = "r", fields: Iterable[str] = (), above_bytes: int = -1
    ) -> None:
        self.gate: RLock = RLock()
        is_path: bool = isinstance(source, (str, PathLike))
        data: bytes = native.path_bytes(source) if is_path else native.raw_bytes(source)
        policy: bytes = rules(types, fields, above_bytes)
        err: native._FonError = native._FonError()
        handle: int = native.fon_lazy_open(
            data, len(data), int(is_path), policy, len(policy), above_bytes, byref(err)
        )
        self.resource: NativeResource = NativeResource(
            native.require_handle(handle, err, native.FON_ERROR_PARSE_FAILED), native.fon_lazy_free
        )


    def get(self, record_id: int) -> FonCollection:
        """Return an owned snapshot of resident fields only."""
        return self.read(record_id, "", 0)


    def fields(self, record_id: int) -> FonCollection:
        return self.read(record_id, "", 2)


    def load(self, record_id: int, field: str) -> FonCollection:
        return self.read(record_id, field, 1)


    def unload(self, record_id: int, field: str) -> None:
        key: bytes = native.encode_text(field)
        self.command(native.fon_lazy_unload, native.uint64_id(record_id), key, len(key))


    def update(self, record_id: int, changes: FonCollection) -> None:
        self.command(native.fon_lazy_update, native.uint64_id(record_id), changes._resolve())


    def preload(
        self, *, types: str = "", fields: Iterable[str] = (), max_bytes: int = -1, max_threads: int = 0
    ) -> int:
        policy: bytes = rules(types, fields, max_bytes)
        count: c_int64 = c_int64()
        self.command(
            native.fon_lazy_preload, policy, len(policy), max_bytes, native.int32_saturated(max_threads), byref(count)
        )
        return count.value


    def verify(self) -> None:
        self.command(native.fon_lazy_verify)


    def save_new(self, path: Path) -> None:
        name: bytes = native.path_bytes(path)
        self.command(native.fon_lazy_save_new, name, len(name))


    def serialize(self) -> bytes:
        with self.gate:
            return native.take_output(native.fon_lazy_serialize, self.resource.require())


    def close(self) -> None:
        with self.gate:
            self.resource.close()


    def __len__(self) -> int:
        with self.gate:
            return int(native.fon_lazy_size(self.resource.require()))


    def __enter__(self) -> FonLazyFile:
        with self.gate:
            self.resource.require()
        return self


    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()


    def command(self, fn: Any, *args: Any) -> None:
        with self.gate:
            err: native._FonError = native._FonError()
            native.check(fn(self.resource.require(), *args, byref(err)), err)


    def read(self, record_id: int, field: str, mode: int) -> FonCollection:
        with self.gate:
            key: bytes = native.encode_text(field)
            err: native._FonError = native._FonError()
            record: int = native.fon_lazy_get(
                self.resource.require(), native.uint64_id(record_id), key, len(key), mode, byref(err)
            )
            return FonCollection._adopt(native.require_handle(record, err, native.FON_ERROR_PARSE_FAILED))
