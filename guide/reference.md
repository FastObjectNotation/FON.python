# FON reference for Python

## Format

Each line is one record: a comma-separated list of `key=type:value` pairs. A `.fon` file is a sequence of records, indexed by line number (0-based), so an empty line is an empty record.

Parsing is strict: malformed text is an error, never a guess. An integer with trailing characters, a bool other than `0` or `1`, a missing, doubled or trailing comma, a repeated key and an unknown escape are all rejected, and an error in a dump names the line (`line 12: ...`).

Values are stored as given or not at all: a bool setter takes only `True` or `False` (`TypeError` otherwise), and a finite number outside the 32-bit float range raises `OverflowError`.

```
name=s:"John",age=i:30,balance=d:1234.56
scores=i:[95,87,92],tags=s:["admin","user"]
user=o:{id=i:42,name=s:"Bob",addr=o:{city=s:"NY",zip=i:10001}}
items=o:[{id=i:1,qty=i:5},{id=i:2,qty=i:3}]
blob=r:"?MsJX"
```

Arrays put square brackets after the type code. The `o` code marks a nested object (braces) or an array of nested objects (square brackets).

### Type codes

| Code | Python type | Example |
|------|-------------|---------|
| `e` | `int`, 0 to 255 | `count=e:255` |
| `t` | `int`, -32768 to 32767 | `year=t:2024` |
| `i` | `int`, 32-bit signed | `id=i:42` |
| `u` | `int`, 0 to 4294967295 | `flags=u:12345` |
| `l` | `int`, 64-bit signed | `ts=l:1700000000` |
| `g` | `int`, 0 to 18446744073709551615 | `big=g:18446744073709551615` |
| `f` | `float`, 32-bit | `ratio=f:3.14` |
| `d` | `float`, 64-bit | `pi=d:3.141592653589793` |
| `s` | `str` | `name=s:"Hello"` |
| `b` | `bool` | `active=b:1` |
| `r` | `bytes`, stored as Z85 text | `data=r:"?MsJX"` |
| `o` | `FonCollection` | `user=o:{id=i:1}` |

## Install

Each release provides a wheel for each supported platform. Install the wheel that matches yours:

```bash
pip install path/to/fastobjectnotation-0.7.0-<platform>.whl
```

The import name is `fon`. Requires Python 3.9 or later.

> **Note:** The wheel bundles a prebuilt shared library for its platform. To build the library from source, see [Build and test](#build-and-test).

## API

### FonCollection

| Member | Description |
|--------|-------------|
| `FonCollection()` | New empty owned collection. |
| `FonCollection.deserialize(line)` | Parse one line into a new owned collection. Raises `FonError` on malformed text. |
| `add_<kind>(key, value)` | Add a value. Raises `AlreadyExistsError` if the key exists. |
| `set_<kind>(key, value)` | Set a value, replacing any value of any kind under the key. |
| `get_<kind>(key)` | Typed read. Raises `NotFoundError` if the key is absent and `TypeMismatchError` if the kind differs. |
| `remove(key)` | Remove a key. Returns `bool`. |
| `has(key)` | `True` when the key is present. |
| `kind(key)` | `FonKind(type, is_array)` for the key, or `None`. |
| `keys()` | Keys in insertion order. |
| `get(key)` | Read any kind dynamically. Arrays become lists; nested collections become views. |
| `clone()` | Independent owned deep copy. |
| `serialize()` | The collection as one FON line. |
| `close()` | Release an owned collection. Has no effect on a view. |
| `len(col)`, `key in col`, `iter(col)` | Key count, key test, and iteration over keys. |
| `col[key]` | Same as `get(key)`. |
| `col[key] = value` | Same as `set` with inferred kind (see below). |
| `del col[key]` | Same as `remove`, but raises `NotFoundError` if the key is absent. |

The `<kind>` names are `byte`, `short`, `int`, `uint`, `long`, `ulong`, `float`, `double`, `bool`, `string`, `raw`, `byte_array`, `short_array`, `int_array`, `uint_array`, `long_array`, `ulong_array`, `float_array`, `double_array`, `bool_array`, `string_array`, `collection` and `collection_array`.

- `raw` takes and returns `bytes`.
- Each `*_array` kind takes and returns a `list`.
- `collection` takes an owned collection, which is moved on success. `get_collection` returns a nested view.
- `collection_array` takes a list of owned collections, which are moved on success. `get_collection_array` returns a list of nested views.
- `get_string(key, buffer_size=None)` accepts `buffer_size` for compatibility and ignores it.

**Inferred kinds for `col[key] = value`:** `bool` stores `bool`; `int` stores `long`; `float` stores `double`; `str` stores `string`; `bytes`, `bytearray` and `memoryview` store `raw`; `FonCollection` stores `collection`. A non-empty list of one kind stores the matching array kind, and a list mixing `int` and `float` stores `double_array`. Anything else, including an empty list, raises `TypeError`.

`kind(key)` returns a `FonKind` named tuple with `type` set to one of `byte`, `short`, `int`, `uint`, `long`, `ulong`, `float`, `double`, `bool`, `string`, `raw` or `object` (a nested collection), and `is_array` set to a `bool`.

### FonDump

| Member | Description |
|--------|-------------|
| `FonDump()` | New empty dump. |
| `FonDump.deserialize(text, max_threads=0)` | Parse a multi-line string into a new dump. |
| `FonDump.deserialize_from_file(path, max_threads=0)` | Read a dump file into a new dump. Raises `FonError` with code 1 if the file is missing. |
| `add(id, collection)` | Add a record. Raises `AlreadyExistsError` if the id exists. Moves the collection. |
| `set(id, collection)` | Insert or replace the record under the id. Moves the collection. |
| `replace(id, collection)` | Replace an existing record. Raises `NotFoundError` if the id is absent. Moves the collection. |
| `remove(id)` | Remove a record. Returns `bool`. |
| `remove_many(ids)` | Remove several records. Returns the number removed. |
| `has(id)` | `True` when the id is present. |
| `ids()` | Live ids in ascending order. |
| `select(query, max_threads=0)` | Ordered pairs of IDs and owned projections. |
| `select_ids(query, max_threads=0)` | Only matching IDs in query order. |
| `execute(sql, max_threads=0)` | Apply an UPDATE or DELETE in memory. |
| `get(id)` | Record view, or `None` when the id is absent. |
| `dump[id]` | Record view. Raises `NotFoundError` if the id is absent. |
| `dump[id] = collection` | Same as `set`. |
| `del dump[id]` | Same as `remove`, but raises `NotFoundError` if the id is absent. |
| `items()` | `(id, view)` pairs in ascending id order. |
| `len(dump)`, `id in dump`, `iter(dump)` | Record count, id test, and iteration over ids. |
| `serialize(max_threads=0)` | The dump as a multi-line string. |
| `serialize_to_file(path, max_threads=0)` | Write the dump to a file. |
| `close()` | Release the dump. Its views raise `RuntimeError` afterwards. |

### Module-level functions

| Function | Description |
|----------|-------------|
| `native_version()` | Version string of the bundled library. |
| `set_raw_unpack(enable)` | Decode blobs while parsing. Default `False`. |
| `set_max_depth(depth)` | Maximum nesting depth accepted when parsing. Default 64; values below 1 are treated as 1 and values above 128 as 128. |
| `deserialize_dump_from_file(path, max_threads=0)` | Same as `FonDump.deserialize_from_file`. |

### Errors

| Class | Raised when |
|-------|-------------|
| `FonError` | Any other failure, such as malformed text or a file that cannot be written. It has `code` and `message` attributes. |
| `NotFoundError` | A key or id is absent. Also a `KeyError`. |
| `TypeMismatchError` | A key holds a value of another kind. Also a `TypeError`. |
| `AlreadyExistsError` | An add targets an existing key or id. |
| `StaleViewError` | A view refers to a value that was changed or removed. |
| `InvalidArgumentError` | An argument is rejected, such as a key with a reserved character or a view passed where an owned collection is required. Also a `ValueError`. |

Using a closed or moved object raises the built-in `RuntimeError`, not one of the classes above.

### FonLazyFile

[Examples and load policies](queries.md#deferred-fields) cover staged loading
and editing. Opening scans the entire source once. Only selected top-level
values are deferred. Each array or nested object is a single value.

| Operation | Behavior |
| --- | --- |
| `FonLazyFile(path)` | Defers RAW by default. Select by type, name or encoded size. |
| `get(id)` | Returns an independent snapshot of loaded fields. |
| `fields(id)` | Reports original byte ranges and types, plus loaded and dirty flags. |
| `load(id, key)` | Reads one field on demand and returns a one-field snapshot. |
| `unload(id, key)` | Releases a clean value. Existing snapshots remain valid. |
| `preload(max_bytes=n)` | Loads matching deferred fields up to a per-value size limit and returns the count. |
| `update(id, changes)` | Replaces existing fields in memory. |
| `verify()` | Checks all source bytes against the original checksum. |
| `save_new(path)` | Streams the complete document to a new path, preserving untouched bytes. |
| `serialize()` | Materializes the complete output in memory. |

Set `types` to an empty string to select only by field name or size.
`above_bytes` defers values strictly above the threshold, including quotes or
brackets in the byte count. The application chooses when to preload.
Keep the source unchanged. Rebinding a detached record index now checks the
length and checksum before reusing offsets.

Use context managers for the file and snapshots. Inspect `FonError.code`
using `FON_ERROR_SOURCE_UNAVAILABLE`, `FON_ERROR_SOURCE_MODIFIED` or
`FON_ERROR_DATA_CORRUPTED`.

## Build and test

Building from source needs a Rust toolchain with `cargo`, and Python 3.9 or later.

```bash
git clone --recurse-submodules https://github.com/FastObjectNotation/FON.python.git
cd FON.python

# Build the native library
cargo build --release --manifest-path native/Cargo.toml

# Run the tests
python -m unittest discover -s tests -v
```

The build writes `native/target/release/fon_native.dll` (Windows), `libfon_native.so` (Linux) or `libfon_native.dylib` (macOS). The package looks for the library in that folder first, then next to the `fon/` package. The `--recurse-submodules` flag fetches the core sources that the native build needs.
