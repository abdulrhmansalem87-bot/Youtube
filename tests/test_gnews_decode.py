import base64
import unittest
from unittest import mock

from newsflow import gnews_decode as g


class GNewsDecodeTests(unittest.TestCase):
    def test_link_detection(self):
        self.assertTrue(g.is_google_news_link("https://news.google.com/rss/articles/CBMabc?oc=5"))
        self.assertFalse(g.is_google_news_link("https://www.reuters.com/business/x"))
        self.assertEqual(g.decode_google_news_url("https://www.reuters.com/x"), "")

    def test_embedded_url(self):
        raw = b"\x08\x13\x22\x1ehttps://example.com/news/story-1\xd2\x01\x00"
        art = base64.urlsafe_b64encode(raw).decode().rstrip("=")
        self.assertEqual(g._decode_embedded(art), "https://example.com/news/story-1")

    def test_remote_result_and_google_self_link_rejected(self):
        g._cache.clear()
        with mock.patch.object(g, "_decode_embedded", return_value=""), \
             mock.patch.object(g, "_decode_remote", return_value="https://pub.example/a"):
            self.assertEqual(g.decode_google_news_url("https://news.google.com/rss/articles/AAA1"), "https://pub.example/a")
        with mock.patch.object(g, "_decode_embedded", return_value=""), \
             mock.patch.object(g, "_decode_remote", return_value="https://news.google.com/x"):
            self.assertEqual(g.decode_google_news_url("https://news.google.com/rss/articles/BBB2"), "")

    def test_transient_failure_not_cached(self):
        g._cache.clear()
        with mock.patch.object(g.time, "sleep"), mock.patch.object(g, "_decode_embedded", return_value=""), \
             mock.patch.object(g, "_decode_remote", side_effect=OSError("429")):
            self.assertEqual(g.decode_google_news_url("https://news.google.com/rss/articles/CCC3"), "")
        self.assertNotIn("CCC3", g._cache)


if __name__ == "__main__":
    unittest.main()
