class MemoryUIData(dict):
    """UIData interface for tests that do not exercise persistence."""

    def load_from_file(self):
        pass

    def enqueue_flash(self, entry):
        self.setdefault("TO_FLASH", []).append(entry)

    def drain_flashes(self):
        entries = self.get("TO_FLASH", [])
        self["TO_FLASH"] = []
        return entries
