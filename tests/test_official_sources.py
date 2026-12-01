import unittest
from newsflow import official_sources as o


class OfficialSourcesTests(unittest.TestCase):
    def test_cbe_list_keeps_market_items_only(self):
        html = (
            '<h3 class="post-title"><a href="/ar/news-publications/news/2026/11/05/09/18/net-reserves" target="_blank"> '
            'صافي الإحتياطيات الدولية يصل إلى 57,499.8 مليون دولار </a></h3>'
            '<h3 class="post-title"><a href="/ar/news-publications/news/2026/11/06/09/18/event" target="_blank"> '
            'ندوة تدريبية للموظفين </a></h3>')
        items = o.parse_cbe_list(html)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "البنك المركزي المصري")
        self.assertIn("57,499.8", items[0]["title"])
        self.assertTrue(items[0]["official"])

    def test_boe_allowlist(self):
        entries = [
            {"title": "Monetary Policy Summary, November 2026", "link": "https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2026/november-2026"},
            {"title": "Bank of England statement: Bank Sepah International Plc", "link": "https://www.bankofengland.co.uk/news/2026/november/boe-statement"},
        ]
        items = o.parse_boe_feed(entries)
        self.assertEqual([i["source"] for i in items], ["Bank of England"])

    def test_disabled_by_default(self):
        import os
        os.environ.pop("NEWSFLOW_OFFICIAL_SOURCES", None)
        os.environ["NEWSFLOW_PRIVATE_STAGING"] = "false"
        self.assertFalse(o.enabled())
        os.environ["NEWSFLOW_PRIVATE_STAGING"] = "true"
        self.assertTrue(o.enabled())
        os.environ["NEWSFLOW_OFFICIAL_SOURCES"] = "false"
        self.assertFalse(o.enabled())
        os.environ.pop("NEWSFLOW_OFFICIAL_SOURCES")
        os.environ["NEWSFLOW_PRIVATE_STAGING"] = "false"


if __name__ == "__main__":
    unittest.main()
