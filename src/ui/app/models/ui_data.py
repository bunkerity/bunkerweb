from contextlib import contextmanager
from fcntl import LOCK_EX, flock
from json import dumps, loads
from pathlib import Path
from tempfile import NamedTemporaryFile


class UIData(dict):
    def __init__(self, file_path: Path):
        super().__init__()
        self.file_path = file_path
        self.load_from_file()

    @contextmanager
    def _locked(self):
        # Lock a stable inode shared by every worker. The JSON file itself is replaced on each write.
        with self.file_path.with_name(f"{self.file_path.name}.flock").open("a") as handle:
            flock(handle, LOCK_EX)
            yield

    def _read(self):
        try:
            data = self.file_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        return loads(data) if data else {}

    def _save(self, data):
        serialized = dumps(data)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.file_path.parent, prefix=f".{self.file_path.name}.", delete=False) as handle:
            temporary = Path(handle.name)
            try:
                handle.write(serialized)
                handle.close()
                temporary.replace(self.file_path)
            finally:
                temporary.unlink(missing_ok=True)
        super().update(data)

    def write_to_file(self):
        with self._locked():
            data = dict(self)
            data["TO_FLASH"] = self._read().get("TO_FLASH", [])
            self._save(data)

    def load_from_file(self):
        if self.file_path.is_file():
            with self._locked():
                super().update(self._read())

    def __setitem__(self, key, value):
        self.update({key: value})

    def __delitem__(self, key):
        with self._locked():
            data = self._read()
            if key not in data and key not in self:
                raise KeyError(key)
            data.pop(key, None)
            self._save(data)
            super().pop(key, None)

    def update(self, *args, **kwargs):
        with self._locked():
            data = self._read()
            data.update(*args, **kwargs)
            self._save(data)

    def enqueue_flash(self, entry):
        with self._locked():
            data = self._read()
            data.setdefault("TO_FLASH", []).append(entry)
            self._save(data)

    def drain_flashes(self):
        with self._locked():
            data = self._read()
            flashes = data.get("TO_FLASH", [])
            if flashes:
                data["TO_FLASH"] = []
                self._save(data)
            else:
                super().__setitem__("TO_FLASH", [])
            return flashes
