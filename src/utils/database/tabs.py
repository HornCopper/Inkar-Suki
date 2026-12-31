from collections.abc import Iterator
from functools import cached_property, lru_cache

@lru_cache(maxsize = None)
def read_tab(tab_path: str) -> list[list]:
    with open(tab_path, encoding = "gb18030", mode = "r") as f:
        return [a.strip().split("\t") for a in f.read().strip().split("\n")]

class IndexedTab:

    def __init__(self, tab_path: str):
        with open(tab_path, "rb") as source:
            self._rows = list(source)
        self._by_id: dict[bytes, bytes] = {}
        self._duplicates: dict[bytes, list[bytes]] = {}
        for row in self._rows:
            delimiter = row.find(b"\t")
            key = row[:delimiter].lstrip() if delimiter >= 0 else row.strip()
            if key in self._by_id:
                self._duplicates.setdefault(key, []).append(row)
            else:
                self._by_id[key] = row

    @staticmethod
    def _split(row: bytes) -> list[str]:
        return row.decode("gb18030").strip().split("\t")

    def __iter__(self) -> Iterator[list[str]]:
        return iter(self._decoded_rows)

    @cached_property
    def _decoded_rows(self) -> list[list[str]]:
        return [self._split(row) for row in self._rows]

    def get(self, key: int | str) -> list[str] | None:
        row = self._by_id.get(str(key).encode("gb18030"))
        return self._split(row) if row is not None else None

    def get_all(self, key: int | str) -> Iterator[list[str]]:
        encoded = str(key).encode("gb18030")
        first = self._by_id.get(encoded)
        if first is not None:
            yield self._split(first)
        for row in self._duplicates.get(encoded, ()):
            yield self._split(row)
