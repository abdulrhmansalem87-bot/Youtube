import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from newsflow import scenario_card as sc


@dataclass
class R:
    name_ar: str
    end_value: float | None
    real_end_value: float | None = None
    status: str = "ok"
    verified: bool = True


GOOD = [R("كاش", 100000, 70000), R("دولار", 256925, 180000), R("ذهب", 490929, 350000), R("شهادة بنك", 206375, 150000)]


class ScenarioCardTests(unittest.TestCase):
    def test_amount_words(self):
        self.assertEqual(sc.amount_ar(100000), "100 ألف")
        self.assertEqual(sc.amount_ar(1500000), "1.5 مليون")
        self.assertEqual(sc.amount_ar(4500), "4,500")

    def test_renders_full_frame(self):
        with tempfile.TemporaryDirectory() as d:
            out = sc.make_scenario_card(GOOD, 100000, 2022, 2025, "المصدر: البنك الدولي", "حساب تقريبي على متوسط السنة", Path(d) / "s.png")
            self.assertEqual(Image.open(out).size, (1080, 1920))

    def test_latin_text_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                sc.make_scenario_card(GOOD, 100000, 2022, 2025, "Source: World Bank", "ك", Path(d) / "l.png")

    def test_refuses_blocked_or_unverified(self):
        for bad in (R("ذهب", None, None, "blocked", False), R("شهادة", 1.0, 1.0, "ok", False)):
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(ValueError):
                    sc.make_scenario_card(GOOD[:3] + [bad], 100000, 2022, 2025, "م", "ك", Path(d) / "x.png")


if __name__ == "__main__":
    unittest.main()
