# Queries and indexed reads in Python

An indexed source scans the input once and keeps record offsets and requested
scalar indexes in memory. Put grouping keys such as `groupId` before large binary fields
and specify them at open time. Equality and `IN` can then narrow the records read.
Projection skips unrequested values. Use a full parse to validate every field.
The library opens paths read-only and writes no index or cache files.

```python
from fon import FonDump, FonIndexedFile, FonSelect


data: bytes = b"groupId=i:1,score=i:10\ngroupId=i:37,score=i:80\n"
with FonSelect.parse("SELECT score WHERE groupId = 37 ORDER BY score DESC LIMIT 10") as query:
    with FonIndexedFile.from_bytes(data, ["groupId"]) as records:
        assert records.lookup("groupId", 37) == [1]
        rows = records.select(query)
    for record_id, record in rows:
        with record:
            print(record_id, record.get_int("score"))

    with FonDump.deserialize(data.decode()) as dump:
        assert query.matches(dump[1])
        assert dump.select_ids(query) == [1]
        dump.execute("UPDATE SET score = score + 10 WHERE groupId = 37")
        dump.execute("DELETE WHERE groupId = 1")
```

Use `FonIndexedFile.open(path, ["groupId", "category"])` for a file on disk.
`from_bytes` stores a copy. `len(records)` gives the record count.
`get(id)` returns an owned record and `byte_range(id)` returns the start and
exclusive end including the line ending. Both return `None` for an absent ID.
`lookup(field, value)` returns `None` without a usable index and `[]` for no matches.
`create_index("category")` and `execute("CREATE INDEX ON category")` add an index by scanning again.

Use `detach()` to release the source and keep offsets and lookups. Call
`rebind_file(path)` or `rebind_bytes(data)` only with identical data. The library checks
the length and reads the source to verify its checksum. Rebuild the index if any bytes changed.

Both `select(query, max_threads=0)` methods accept SQL or a reusable `FonSelect`.
Each result is a list of original IDs paired with independently owned collections.
For an in-memory dump, `select_ids` avoids copying field values.
Use context managers or `close()` to release resources.

Queries support comparisons, `AND`, `OR`, `IN`, inclusive `BETWEEN`, `EXISTS`,
`ORDER BY` and `LIMIT`. A projected path such as `meta.rank` becomes a literal key
in the result. Missing fields are omitted. Use `SELECT *` for full records.
`UPDATE` and `DELETE` require `WHERE` and return the affected count. A failed
arithmetic update leaves the original values intact.

## Deferred fields

Use `FonLazyFile` to open a document while leaving selected values on disk.
Opening scans all bytes once and keeps an in-memory directory of top-level
fields. A byte-array source is copied in full. Use a file path for bounded
input buffering. No index or cache files are created.

```python
from fon import FonCollection, FonLazyFile


with FonLazyFile("records.fon", fields=["history"], above_bytes=1_048_576) as file:
    with file.get(0) as first:
        print(first.get_int("score"))
    loaded: int = file.preload(max_bytes=65_536)
    with file.load(0, "payload") as payload:
        print(payload.get_raw("payload")[:8])
    file.unload(0, "payload")
    with FonCollection() as changes:
        changes.add_int("score", 42)
        file.update(0, changes)
    file.save_new("updated.fon")
```

Use an application executor to run `preload` in the background. Calls on the
same file run one at a time. Inspect `FonError.code` for the specific failure,
such as `FON_ERROR_SOURCE_MODIFIED` or `FON_ERROR_DATA_CORRUPTED`.

The opening policy defers RAW by default. A matching type letter, a named
field or a size above the limit defers that field. Use an empty type string
to select by name or size alone. Arrays and nested objects load as a unit.
Sizes count encoded bytes, including quotes and brackets.

Preloading selects remaining fields by type or name, then applies the
inclusive size limit to each value. Omit both filters to select all types.
Call it again without a size limit to finish loading. Earlier successful
batches remain available if a later batch fails.

Use `fields` to inspect original offsets, sizes, types and current load
and edit flags. `get` returns a snapshot of loaded fields. Loading one field
returns a separate one-field snapshot. `update` replaces existing top-level
fields. Edited fields cannot be unloaded.

Keep the source unchanged. Range reads check file metadata and the selected
bytes. `verify` checks the full source checksum. A checksum detects changes
since opening. It cannot validate a payload that was already malformed.
Decoding errors may surface only on load. Reopen after a checkout or merge.

Use `save_new` to stream the complete document to a new path. Unchanged bytes
are copied directly, including deferred values. Existing paths are refused.
Serializing the full document into memory allocates the complete output.
