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
length alone. Rebuild the index after a save, checkout or merge.

Both `select(query, max_threads=0)` methods accept SQL or a reusable `FonSelect`.
Each result is a list of original IDs paired with independently owned collections.
For an in-memory dump, `select_ids` avoids copying field values.
Use context managers or `close()` to release resources.

Queries support comparisons, `AND`, `OR`, `IN`, inclusive `BETWEEN`, `EXISTS`,
`ORDER BY` and `LIMIT`. A projected path such as `meta.rank` becomes a literal key
in the result. Missing fields are omitted. Use `SELECT *` for full records.
`UPDATE` and `DELETE` require `WHERE` and return the affected count. A failed
arithmetic update leaves the original values intact.
