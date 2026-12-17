import json
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from moroz_telegram_local_relay import TelegramRelay


def private(update_id, peer):
    return json.dumps({"update_id": update_id, "message": {"chat": {"type": "private", "id": peer}}})


class TelegramReplay(unittest.TestCase):
    def test_scoped_replay_preserves_per_chat_order(self):
        with TemporaryDirectory() as directory:
            queue = Path(directory) / "updates.sqlite3"
            relay = TelegramRelay({"token": "fake", "relay_key": "fake", "webhook": "fake",
                                   "admins": [11, 12]}, queue)
            with closing(sqlite3.connect(queue)) as db:
                with db:
                    db.executemany("INSERT INTO updates VALUES (?, ?, ?)", [
                        (1, private(1, 11), "held"),
                        (2, private(2, 11), "pending"),
                        (3, private(3, 12), "pending"),
                        (4, private(4, 99), "held"),
                    ])
                with self.assertRaises(ValueError):
                    relay.requeue("99")
                calls = []

                def forward(_, data, headers):
                    update_id = json.loads(data)["update_id"]
                    calls.append(update_id)
                    if update_id == 1 and calls.count(1) == 1:
                        return 502, "text/plain", b"failure"
                    return 200, "application/json", b'{"ok":true}'

                with patch("moroz_telegram_local_relay.upstream", side_effect=forward):
                    relay.forward_pending(db)
                    self.assertEqual(calls, [3])
                    self.assertEqual(relay.requeue("11"), 1)
                    self.assertEqual(relay.requeue("11"), 0)
                    relay.forward_pending(db)
                    self.assertEqual(calls, [3, 1])
                    relay.forward_pending(db)
                    self.assertEqual(calls, [3, 1, 1, 2])
                self.assertEqual(db.execute("SELECT id,state FROM updates ORDER BY id").fetchall(),
                                 [(1, "forwarded"), (2, "forwarded"), (3, "forwarded"), (4, "held")])


if __name__ == "__main__":
    unittest.main()
