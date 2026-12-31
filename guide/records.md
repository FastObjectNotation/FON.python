# Records in Python

## A single record

```python
from fon import FonCollection

col = FonCollection()
col.add_int("id", 42)
col.add_string("name", "Test Item")
col.add_double("price", 99.99)
col.add_bool("active", True)

line = col.serialize()
# id=i:42,name=s:"Test Item",price=d:99.99,active=b:1

restored = FonCollection.deserialize(line)
print(restored.get_int("id"))        # 42
print(restored.get_string("name"))   # Test Item
print(restored.get_double("price"))  # 99.99
print(restored.get_bool("active"))   # True
```

## Many records

```python
from fon import FonCollection, FonDump

dump = FonDump()
for i in range(1000):
    col = FonCollection()
    col.add_int("id", i)
    col.add_string("label", f"row_{i}")
    dump.add(i, col)  # col is moved into the dump and must not be used again

text = dump.serialize()

restored = FonDump.deserialize(text)
entry = restored.get(0)
print(entry.get_string("label"))  # row_0
```

## Nested objects and arrays of objects

```python
from fon import FonCollection

customer = FonCollection()
customer.add_string("name", "Ann")

item1 = FonCollection()
item1.add_int("sku", 1)
item2 = FonCollection()
item2.add_int("sku", 2)

order = FonCollection()
order.add_collection("customer", customer)            # customer is moved into order
order.add_collection_array("items", [item1, item2])   # item1 and item2 are moved too

line = order.serialize()
# customer=o:{name=s:"Ann"},items=o:[{sku=i:1},{sku=i:2}]

restored = FonCollection.deserialize(line)
print(restored.get_collection("customer").get_string("name"))  # Ann
for item in restored.get_collection_array("items"):
    print(item.get_int("sku"))  # 1, then 2
```

## Editing records

```python
from fon import FonCollection

col = FonCollection.deserialize('name=s:"Ann",age=i:30,tags=s:["admin"]')
col.set_int("age", 31)           # set replaces the value; the type may change
col.set_string("name", "Anna")
col.add_bool("active", True)     # add raises AlreadyExistsError if the key exists
col["score"] = 9.5               # assignment infers the kind: double
print(col.remove("tags"))        # True; False when the key was absent
print(col.serialize())           # name=s:"Anna",age=i:31,active=b:1,score=d:9.5
```

Records in a dump are edited the same way, by id:

```python
from fon import FonCollection, FonDump

dump = FonDump()
dump.add(10, FonCollection.deserialize("n=i:1"))           # add: the id must be new
dump.set(11, FonCollection.deserialize("n=i:2"))           # set: insert or replace
dump.replace(11, FonCollection.deserialize("n=i:3"))       # replace: the id must exist
print(dump.remove(10))                                     # True
print(dump.remove_many([11, 99]))                          # 1; absent ids are ignored
```

Ids stay fixed while the dump is in memory. Serializing writes the remaining records in ascending id order, one line each, so reading the text back numbers them from 0:

```python
from fon import FonDump

dump = FonDump.deserialize("a=i:1\nb=i:2\nc=i:3")
dump.remove(1)
print(dump.ids())                                    # [0, 2]
print(FonDump.deserialize(dump.serialize()).ids())   # [0, 1]
```

## Binary data and parse options

```python
import fon
from fon import FonCollection

col = FonCollection()
col.add_raw("key", b"\xde\xad\xbe\xef")
line = col.serialize()
# key=r:"?MsJX"

restored = FonCollection.deserialize(line)
print(restored.get_raw("key"))  # b'\xde\xad\xbe\xef'

fon.set_raw_unpack(True)  # decode blobs while parsing; default False
fon.set_max_depth(32)     # reject nesting deeper than 32; default 64
```

`get_raw` returns the bytes whether or not raw unpacking is enabled. `set_raw_unpack` and `set_max_depth` apply to every later parse in the process.

The `max_threads` argument of `serialize`, `serialize_to_file`, `deserialize` and `deserialize_from_file` limits the worker threads for that call. `0` uses all cores.

## Memory and lifetime

A FON object is one of three kinds:

- **Owned collections** come from `FonCollection()`, `clone()` or `FonCollection.deserialize()`. They own their memory until `close()` is called or a `with` block ends. If neither happens, the memory is released when Python collects the object.
- **Dumps** come from `FonDump()`, `FonDump.deserialize()` or `deserialize_dump_from_file()`. They follow the same rules.
- **Views** never own memory. `dump.get(id)`, `dump[id]` and `dump.items()` return record views; `get_collection()` and `get_collection_array()` return nested views.

**Views keep their owner alive.** A view holds a reference to the dump or owned collection it came from, so the data stays valid while the view is in use, even after the variable that held the owner is gone.

**Stale views.** A view raises `StaleViewError` when the value it refers to has changed:

- A record view goes stale when its record is removed or replaced. Field edits made through the record view itself do not make it stale.
- A nested view goes stale after a change to its record, unless the change was made through that same view.
- A nested view of an owned collection goes stale after any change to that collection, unless the change was made through that same view.

**Closed owners.** Using a view after its dump or owned collection was closed raises `RuntimeError`. Using a closed owned collection or dump raises `RuntimeError` too.

**Ownership transfer.** Adding a collection to another collection or to a dump moves it: the Python object is closed, and using it afterwards raises `RuntimeError`. Only owned collections can be added. Adding a view raises `InvalidArgumentError`; call `clone()` on the view first. A collection cannot be added to itself, to a view of itself, or twice in one array. When the call fails, for example with `AlreadyExistsError`, nothing is moved and the collection stays usable.

**Copies.** `clone()` returns an independent owned deep copy of any collection, owned or view. Changing the copy does not change the original.

**Threads.** Use one dump or collection tree from one thread at a time.
