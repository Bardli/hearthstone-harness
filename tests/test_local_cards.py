# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Only synthetic examples. No game, network or personal catalog required."""
import gzip
import json
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

import local_cards as cards


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "cards.json"
        self.target = Path(tmp.name) / "local" / "rules.json.gz"
        patcher = patch.object(cards, "CATALOG", self.target)
        patcher.start()
        self.addCleanup(patcher.stop)
        cards.rules.cache_clear()
        self.addCleanup(cards.rules.cache_clear)

    def test_missing_allows_replay_only(self):
        self.assertEqual(cards.rules(), {})
        with self.assertRaisesRegex(ValueError, "import-cards"):
            cards.require_rules()

    def test_array_and_missing_text(self):
        data = [dict(id="sample", name="示例", text="[x]<b>测试</b>\n $8", other=1),
                dict(id="empty", name="Example")]
        self.source.write_text(json.dumps(data))
        self.assertEqual(cards.import_cards(self.source), 2)
        cards.require_rules()
        self.assertEqual(cards.rules(), {"sample": ["示例", "测试 $8"], "empty": ["Example", ""]})

    def test_placeholder_name(self):
        self.source.write_text('[{"id":"slot","name":"[x]"}]')
        cards.import_cards(self.source)
        self.assertEqual(cards.rules()["slot"], ["slot", ""])

    def test_archive_and_replace(self):
        src = self.source.with_suffix(".json.gz")
        with gzip.open(src, "wt") as f:
            json.dump({"sample": ["A", "B"]}, f)
        self.assertEqual(cards.import_cards(src), 1)
        self.assertEqual(cards.rules()["sample"], ["A", "B"])
        self.source.write_text('{"sample":["C",""]}')
        cards.import_cards(self.source)
        self.assertEqual(cards.rules()["sample"], ["C", ""])

    def test_bad_input_preserves_previous_file(self):
        self.source.write_text('{"sample":["A","B"]}')
        cards.import_cards(self.source)
        before = self.target.read_bytes()
        item = {"name": "Test", "id": "id"}
        for bad in ([], {}, [item, item], [dict(id="missing")], [1], {"test": ["a", None]}):
            self.source.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                cards.import_cards(self.source)
            self.assertEqual(self.target.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
