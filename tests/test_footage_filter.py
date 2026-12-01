import unittest
from unittest import mock

from newsflow import broll


def _video(slug, vid):
    return {"id": vid, "duration": 30, "url": f"https://www.pexels.com/video/{slug}-{vid}/",
            "user": {"name": "x"}, "video_files": [{"width": 1920, "height": 1080, "link": f"https://v/{vid}.mp4"}]}


class FootageFilterTests(unittest.TestCase):
    def test_foreign_ui_slugs_flagged(self):
        for slug in ("tradingview-chart-on-laptop", "us-dollar-price-tags-in-store", "binance-app-on-phone",
                     "stock-ticker-board-wall-street", "forex-candlestick-chart"):
            self.assertTrue(broll.foreign_ui_slug(slug), slug)
        for slug in ("close-up-of-banknotes", "cargo-ship-at-port", "skyscrapers-at-dusk", "hands-counting-cash"):
            self.assertFalse(broll.foreign_ui_slug(slug), slug)

    def test_search_drops_them(self):
        videos = [_video("tradingview-chart-on-laptop", 1), _video("us-dollar-price-tags", 2),
                  _video("close-up-of-banknotes", 3), _video("cargo-ship-at-port", 4)]
        with mock.patch.object(broll, "_request_json", return_value={"videos": videos}):
            ids = [c["id"] for c in broll._search_videos("stock market trading", "k", False)]
        self.assertEqual(ids, [3, 4])


if __name__ == "__main__":
    unittest.main()
