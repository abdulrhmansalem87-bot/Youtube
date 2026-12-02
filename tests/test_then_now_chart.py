import tempfile
import unittest
from datetime import date
from pathlib import Path

from PIL import Image

from newsflow import then_now_chart as tn


def fake_getter(url):
    day = url.split("@")[1].split("/")[0] if "@" in url else url.split("//")[1].split(".")[0]
    if day.startswith("2026-03"):
        raise RuntimeError("snapshot missing")
    return {"usd": {"egp": 40.0 + int(day[5:7]) * 0.5, "xau": 1 / 2000.0}}


class ThenNowTests(unittest.TestCase):
    def test_month_dates_clamp_and_order(self):
        ds = tn.month_dates(date(2026, 12, 31), 12)
        self.assertEqual((ds[0], ds[-1]), (date(2026, 1, 31), date(2026, 12, 31)))
        self.assertEqual(tn.month_dates(date(2026, 3, 31), 2)[0], date(2026, 2, 28))

    def test_missing_snapshot_is_skipped_not_filled(self):
        pts = tn.monthly_points("usd_egp", date(2026, 12, 2), 12, getter=fake_getter)
        self.assertEqual(len(pts), 11)
        self.assertNotIn(date(2026, 3, 2), [p[0] for p in pts])

    def test_pct_change(self):
        self.assertAlmostEqual(tn.pct_change(40, 50), 25.0)
        with self.assertRaises(ValueError):
            tn.pct_change(0, 1)

    def test_render_size_and_gold_headline(self):
        pts = tn.monthly_points("usd_egp", date(2026, 12, 2), 12, getter=fake_getter)
        with tempfile.TemporaryDirectory() as d:
            out = tn.make_then_now_chart(pts, "الدولار مقابل الجنيه", "جنيه", "المصدر: بيانات أسعار صرف مفتوحة، غير رسمية", "2 ديسمبر 2026", Path(d) / "c.png")
            img = Image.open(out)
            self.assertEqual(img.size, (1080, 1920))
            band = img.crop((0, 250, 1080, 600))
            gold = sum(1 for p in band.getdata() if abs(p[0] - 212) < 25 and abs(p[1] - 175) < 25 and abs(p[2] - 98) < 25)
            self.assertGreater(gold, 15000)

    def test_latin_text_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                tn.make_then_now_chart([(date(2026, 1, 1), 5.0), (date(2026, 12, 1), 6.0)], "س", "ج", "Source: currency-api", "د", Path(d) / "l.png")

    def test_flat_series_and_two_points(self):
        with tempfile.TemporaryDirectory() as d:
            tn.make_then_now_chart([(date(2026, 1, 1), 5.0), (date(2026, 12, 1), 5.0)], "س", "ج", "م", "د", Path(d) / "f.png")


if __name__ == "__main__":
    unittest.main()
