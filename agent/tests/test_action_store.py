import tempfile
import unittest
from pathlib import Path

from sentinelx_agent.executor import ActionStore


class ActionStoreTests(unittest.TestCase):
    def test_action_reservation_is_unique_and_result_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ActionStore(Path(directory) / "agent.sqlite")
            try:
                self.assertTrue(store.put_if_absent("action-1", {"phase": "reserved"}))
                self.assertFalse(store.put_if_absent("action-1", {"phase": "reserved"}))
                final = {"result": {"status": "succeeded", "evidence": ["done"]}, "verification": {"passed": True, "checks": []}}
                store.update("action-1", final)
                self.assertEqual(store.get("action-1"), final)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
