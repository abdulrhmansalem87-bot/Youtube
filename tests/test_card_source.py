import unittest

from newsflow import number_card

PRICE = "سعر الدولار اليوم في البنك الأهلي"


class CardSourceTests(unittest.TestCase):
    def test_price_card_never_defaults_to_a_news_agency(self):
        story = {"source": "Reuters", "plan": {}}
        self.assertEqual(number_card.card_source_line(story, PRICE), "المصدر في وصف الفيديو")

    def test_price_card_uses_the_verified_price_source(self):
        story = {"source": "Reuters", "fact_check_status": "supported_live_data",
                 "attribution_source": {"name": "البنك الأهلي المصري", "url": "https://x.example"}}
        self.assertEqual(number_card.card_source_line(story, PRICE), "المصدر: البنك الأهلي المصري")

    def test_unverified_attribution_is_ignored(self):
        story = {"source": "Reuters", "fact_check_status": "unverified", "attribution_source": {"name": "البنك الأهلي المصري"}}
        self.assertEqual(number_card.card_source_line(story, PRICE), "المصدر في وصف الفيديو")

    def test_latin_source_name_falls_back(self):
        story = {"fact_check_status": "supported_live_data", "attribution_source": {"name": "CBE"}}
        self.assertEqual(number_card.card_source_line(story, PRICE), "المصدر في وصف الفيديو")


if __name__ == "__main__":
    unittest.main()
