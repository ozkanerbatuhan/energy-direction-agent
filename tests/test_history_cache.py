import json
import os
import tempfile
import time
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from app import config, storage

def test_history_dir_is_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)

    other_dir = tmp_path / "other"
    other_dir.mkdir()

    monkeypatch.chdir(tmp_path)
    first_path = storage._history_dir().resolve()

    monkeypatch.chdir(other_dir)
    second_path = storage._history_dir().resolve()

    assert first_path == second_path == tmp_path / "data" / "history"

class HistoryCacheTests(IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = patch.object(storage, "_history_dir", return_value=Path(temp.name))
        directory.start()
        self.addCleanup(directory.stop)
        self.day = "2025-04-10"
        self.path = storage._history_path(self.day)

    async def test_read_refreshes_expiry_without_rewriting_legacy_file(self):
        old = time.time() - 7 * 86400
        payload = {"name": "İstanbul"}
        wrapper = {"schema": storage.HISTORY_SCHEMA, "last_accessed": old, "payload": payload}
        original = json.dumps(wrapper, indent=2, ensure_ascii=False).encode("utf-8")
        self.path.write_bytes(original)
        os.utime(self.path, (old, old))

        self.assertEqual(await storage.read_history_cache(self.day), payload)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertGreater(self.path.stat().st_mtime, old)
        storage.cleanup_old_history()
        self.assertTrue(self.path.exists())

    async def test_cleanup_expires_by_file_time_even_with_recent_last_accessed(self):
        self.path.write_text(json.dumps({"last_accessed": time.time()}), encoding="utf-8")
        old = time.time() - 7 * 86400
        os.utime(self.path, (old, old))
        storage.cleanup_old_history()
        self.assertFalse(self.path.exists())

    async def test_wrong_schema_does_not_extend_expiry(self):
        self.path.write_text('{"schema": -1, "payload": {}}', encoding="utf-8")
        old = time.time() - 7 * 86400
        os.utime(self.path, (old, old))
        self.assertIsNone(await storage.read_history_cache(self.day))
        storage.cleanup_old_history()
        self.assertFalse(self.path.exists())

    async def test_failed_touch_still_returns_cached_data(self):
        wrapper = {"schema": storage.HISTORY_SCHEMA, "payload": {"value": 42}}
        self.path.write_text(json.dumps(wrapper), encoding="utf-8")
        with patch("os.utime", side_effect=PermissionError):
            self.assertEqual(await storage.read_history_cache(self.day), {"value": 42})

    def _complete_payload(self):
        directions = [
            {"date": f"{self.day}T{hour:02}:00:00", "systemDirection": "DENGE"}
            for hour in range(24)
        ]
        return {
            "realtime_generation": [1],
            "realtime_consumption": [1],
            "load_estimation": {"items": [1]},
            "dpp": {"items": [1]},
            "finance": {
                "system_direction": {"items": directions},
                "yal": {"items": [1]},
                "k_ptf": {"items": [1]},
                "smf": {"items": [1]},
            },
        }

    async def test_newly_written_day_survives_cleanup_and_round_trips(self):
        payload = self._complete_payload()
        await storage.write_history_cache(self.day, payload)
        storage.cleanup_old_history()
        self.assertEqual(await storage.read_history_cache(self.day), payload)

    async def test_day_with_missing_dataset_is_not_cached(self):
        for name in ("load_estimation", "dpp", "finance.yal", "finance.k_ptf", "finance.smf"):
            with self.subTest(missing=name):
                payload = self._complete_payload()
                holder, _, key = name.rpartition(".")
                (payload[holder] if holder else payload)[key] = None
                with self.assertLogs(storage.logger, level="INFO") as logs:
                    await storage.write_history_cache(self.day, payload)
                self.assertFalse(self.path.exists())
                self.assertIn(name, "\n".join(logs.output))

    async def test_day_with_empty_item_list_is_not_cached(self):
        for name in ("realtime_generation", "realtime_consumption", "load_estimation", "dpp",
                     "finance.yal", "finance.k_ptf", "finance.smf"):
            with self.subTest(empty=name):
                payload = self._complete_payload()
                holder, _, key = name.rpartition(".")
                (payload[holder] if holder else payload)[key] = {"items": [], "page": None}
                with self.assertLogs(storage.logger, level="WARNING") as logs:
                    await storage.write_history_cache(self.day, payload)
                self.assertFalse(self.path.exists())
                self.assertIn(name, "\n".join(logs.output))

    async def test_cache_written_by_older_schema_is_ignored(self):
        wrapper = {"schema": storage.HISTORY_SCHEMA - 1, "payload": self._complete_payload()}
        self.path.write_text(json.dumps(wrapper), encoding="utf-8")
        self.assertIsNone(await storage.read_history_cache(self.day))
