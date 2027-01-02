# FON for Python

[![CI](https://github.com/FastObjectNotation/FON.python/actions/workflows/ci.yml/badge.svg)](https://github.com/FastObjectNotation/FON.python/actions/workflows/ci.yml)

Fast Object Notation (FON) is a text format for typed records. Each line is one record, and each
field uses `key=type:value`. A file can contain different kinds of records.

```text
id=i:42,name=s:"Ada",active=b:1
id=i:43,name=s:"Lin",active=b:0
```

Here `i` means a 32-bit integer, `s` a string, and `b` a boolean. FON also
supports other numeric types, nested records, arrays and binary data encoded
as Z85. Separate lines let Git merge edits to different records.

## Install

Download the [wheel for your Python version and platform](https://github.com/FastObjectNotation/FON.python/releases/latest)
and pass its full filename to `python -m pip install`. The wheel includes the
native library. Python 3.9 or later is required.

## Read and write a record

```python
from fon import FonCollection


with FonCollection.deserialize('id=i:42,name=s:"Ada",active=b:1') as record:
    print(record.get_string("name"))
    record.set_bool("active", False)
    print(record.serialize())
```

Use `FonDump.deserialize_from_file(path)` to load and edit a whole file.
For selective reads, `FonIndexedFile.open(path, ["id"])` builds an in-memory
index and leaves the file unchanged.

Use `FonLazyFile(path)` to leave RAW fields on disk after an initial scan.
[Deferred fields](https://github.com/FastObjectNotation/FON.python/blob/master/guide/queries.md#deferred-fields)
can also be selected by name or size. Load them on demand and save edits
without loading the remaining values into memory.

## Documentation

- [Reading, writing and editing records](https://github.com/FastObjectNotation/FON.python/blob/master/guide/records.md)
- [Queries and indexed reads](https://github.com/FastObjectNotation/FON.python/blob/master/guide/queries.md)
- [Format, API and build instructions](https://github.com/FastObjectNotation/FON.python/blob/master/guide/reference.md)
