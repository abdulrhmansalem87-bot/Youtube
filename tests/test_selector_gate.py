import unittest
from newsflow import selector_gate as g


class SelectorGateTests(unittest.TestCase):
    def test_asset_cap(self):
        s = {"title": "الدولار يتراجع 24 قرشاً إلى 53.88 جنيه", "summary": ""}
        self.assertEqual(g.asset_key(s), "dollar")
        self.assertFalse(g.check(s, {"dollar"})[0])
        self.assertTrue(g.check(s, set())[0])

    def test_global_needs_sourced_effect(self):
        rugby = {"title": "خسارة الاتحاد الإنجليزي للرجبي 12.8 مليون", "summary": "الاتحاد خسر إيرادات"}
        self.assertFalse(g.check(rugby, set())[0])
        brazil = {"title": "انكماش الاقتصاد البرازيلي 0.4 في المئة", "summary": "الاقتصاد انكمش في الربع الثالث"}
        self.assertFalse(g.check(brazil, set())[0])
        ok = {"title": "الفيدرالي يثبت الفائدة", "summary": "القرار قد يؤثر على الجنيه المصري وأسعار الواردات في مصر"}
        self.assertTrue(g.check(ok, set())[0])
        
    def test_egypt_story_not_counted_global(self):
        s = {"title": "الذهب يرتفع في مصر", "summary": "سعر جرام عيار 21"}
        self.assertTrue(g.check(s, set())[0])

    def test_aggregator_source_rejected(self):
        s = {"title": "الدولار يتراجع في مصر", "summary": "سعر الدولار في البنوك", "source": "مباشر بنوك مصر"}
        self.assertFalse(g.check(s, set())[0])
        self.assertTrue(g.check(dict(s, source="البنك المركزي المصري"), set())[0])

    def test_denied_sources(self):
        for v in ("مباشر بنوك مصر", "Google News", "https://news.google.com/rss/articles/x", "https://egyptbanks.info/1", "جوجل نيوز مصر"):
            self.assertTrue(g.is_denied_source(v), v)
        for v in ("البنك المركزي المصري", "https://www.cbe.org.eg/ar/x", "اليوم السابع"):
            self.assertFalse(g.is_denied_source(v), v)


if __name__ == "__main__":
    unittest.main()
