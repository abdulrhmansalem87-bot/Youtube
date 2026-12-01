import unittest
from datetime import datetime, timezone

from newsflow.arabic_dates import parse_arabic_date


class ArabicDateTests(unittest.TestCase):
    def test_youm7_format_cairo_time(self):
        ts = parse_arabic_date("الثلاثاء، 01 ديسمبر 2026 09:30 م")
        self.assertEqual(datetime.fromtimestamp(ts, timezone.utc), datetime(2026, 12, 1, 19, 30, tzinfo=timezone.utc))

    def test_morning_noon_and_arabic_digits(self):
        self.assertEqual(datetime.fromtimestamp(parse_arabic_date("1 مارس 2026 12:05 ص"), timezone.utc).hour, 22)
        self.assertEqual(datetime.fromtimestamp(parse_arabic_date("٠٢ ديسمبر ٢٠٢٦ ١٢:٠٠ م"), timezone.utc).hour, 10)

    def test_garbage_returns_zero(self):
        for bad in ("", "yesterday", "الثلاثاء 40 شهر 2026"):
            self.assertEqual(parse_arabic_date(bad), 0)


if __name__ == "__main__":
    unittest.main()
