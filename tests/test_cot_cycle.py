from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from app.cot_cycle import GRAPH_BASE, MM, history, message, regime, write_chart
from app.config import COT_PARSED_DIR


class TestCotCycle(unittest.TestCase):
    def setUp(self):
        self.snapshot = COT_PARSED_DIR / "2026-12-01.json"
        self.current = json.loads(self.snapshot.read_text(encoding="utf-8"))["summary"]

    def test_actual_archive_and_svg(self):
        rows = history(COT_PARSED_DIR, self.current)
        self.assertEqual(len(rows), 15)
        self.assertEqual(rows[0]["report_date"], "2026-08-25")
        self.assertEqual(rows[-1]["open_interest"], 511186)
        result = message(rows)
        for label in ("511,186", "+92,562", "121,284", "28,722", GRAPH_BASE + "/cycle-15-2026-12-01.svg"):
            self.assertIn(label, result)
        for invalid in ("2026-12-08", "2026-12-15", "RALLY CONFIRMED"):
            self.assertNotIn(invalid, result)
        with TemporaryDirectory() as d:
            target = Path(d) / "chart.svg"
            write_chart(target, rows)
            root = ET.parse(target).getroot()
            self.assertEqual(len(root.findall(".//{http://www.w3.org/2000/svg}polyline")), 4)

    def test_two_weeks_require_distinct_consecutive_weeks_and_both_metrics(self):
        def row(day, net, oi):
            copy = deepcopy(self.current)
            copy["report_date"] = day
            copy["categories"][MM]["net"] = net
            copy["open_interest"] = oi
            return copy

        sample = [row("2026-11-17", 100, 1000),
                  row("2026-11-24", 110, 1100), row("2026-12-01", 120, 1200)]
        self.assertIn("ฟื้นต่อเนื่อง", regime(sample))
        sample[1]["open_interest"] = 1250
        self.assertNotIn("ฟื้นต่อเนื่อง", regime(sample))
        sample[1]["open_interest"] = 1100
        sample[0]["report_date"] = "2026-11-10"
        self.assertNotIn("ฟื้นต่อเนื่อง", regime(sample))

    def test_partial_archive(self):
        with TemporaryDirectory() as d:
            rows = history(Path(d), self.current)
            self.assertEqual(len(rows), 1)
            self.assertIn("ย้อนหลัง 1 ฉบับ", message(rows))
            write_chart(Path(d) / "single.svg", rows)


if __name__ == "__main__":
    unittest.main()
