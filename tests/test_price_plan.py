import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from newsflow import price_plan as pp

TODAY = date(2026, 12, 2)


def page(day="02/12/2026", usd=("53.8517", "53.9914"), kwd=("174.0521", "174.5601")):
    def row(name, buy, sell):
        return f'<tr class="content-height"><td class="column-width table-cell">\n {name}\n </td><td class="c">\n {buy}\n </td><td class="c">\n {sell}\n </td></tr>'
    return (f'<p class="table-desc">أسعار الصرف الرسمية.<br />\nالأسعار لتاريخ: {day}</p><table><thead><tr><th>العملة</th><th>شراء</th><th>بيع</th></tr></thead><tbody>'
            + row("دولار أمريكى", *usd) + row("يورو", "58.5153", "58.6779") + row("جنيــه إسترليـنى", "70.1688", "70.3670")
            + row("ريـــال ســـعودى", "14.3478", "14.3866") + row("دينــار كويتى", *kwd) + row("درهم اماراتى", "14.6611", "14.6995")
            + "</tbody></table>")


class ParseTests(unittest.TestCase):
    def test_parse_date_and_rows_with_tatweel_names(self):
        parsed = pp.parse_cbe_rates(page())
        self.assertEqual(parsed["date"], TODAY)
        self.assertEqual(parsed["rates"]["USD"], (53.8517, 53.9914))
        self.assertEqual(parsed["rates"]["KWD"], (174.0521, 174.5601))
        self.assertEqual(set(parsed["rates"]), {"USD", "EUR", "GBP", "SAR", "KWD", "AED"})

    def test_missing_date_fails_closed(self):
        with self.assertRaises(pp.PriceDataError):
            pp.parse_cbe_rates("<table></table>")


class CheckTests(unittest.TestCase):
    def rates(self, **kw):
        return pp.parse_cbe_rates(page(**kw))

    def test_stale_page_rejected(self):
        p = self.rates(day="01/12/2026")
        with self.assertRaises(pp.PriceDataError):
            pp.build_price_story("USD", p["rates"], p["date"], TODAY)

    def test_out_of_range_buy_above_sell_and_jump_rejected(self):
        for kw in ({"usd": ("5.38", "5.39")}, {"usd": ("54.5", "53.9")}):
            p = self.rates(**kw)
            with self.assertRaises(pp.PriceDataError):
                pp.build_price_story("USD", p["rates"], p["date"], TODAY)
        p = self.rates()
        with self.assertRaises(pp.PriceDataError):
            pp.build_price_story("USD", p["rates"], p["date"], TODAY, prior={"date": "2026-12-01", "buy": 40.0, "sell": 40.1})

    def test_currency_missing_from_rates_rejected(self):
        p = self.rates()
        trimmed = {k: v for k, v in p["rates"].items() if k != "GBP"}
        with self.assertRaises(pp.PriceDataError):
            pp.build_price_story("GBP", trimmed, p["date"], TODAY)


class PlanTests(unittest.TestCase):
    def story(self, style="A", prior=None, code="USD"):
        p = pp.parse_cbe_rates(page())
        return pp.build_price_story(code, p["rates"], p["date"], TODAY, prior, style)

    def test_headline_number_last_and_source(self):
        s = self.story()
        self.assertEqual(s["plan"]["headline_ar"], "سعر الدولار اليوم في البنك المركزي 53.99 جنيه")
        self.assertLessEqual(len(s["plan"]["headline_ar"]), 50)
        self.assertEqual(s["plan"]["key_number_ar"], "53.99 جنيه")
        self.assertEqual(s["attribution_source"]["name"], "البنك المركزي المصري")
        self.assertEqual(s["fact_check_status"], "supported_live_data")
        self.assertTrue(s["plan"]["short_hook_ar"].startswith("53.99"))

    def test_only_sourced_numbers_and_no_latin(self):
        s = self.story(prior={"date": "2026-12-01", "buy": 53.7, "sell": 53.8})
        text = " ".join(str(s["plan"][k]) for k in ("headline_ar", "narration_ar", "short_hook_ar", "short_body_ar"))
        allowed = {"53.99", "53.85", "53.80", "58.68", "14.39", "14.70", "58.52", "14.66", "14.35"}
        self.assertTrue(set(re.findall(r"\d+\.\d+", text)) <= allowed, set(re.findall(r"\d+\.\d+", text)) - allowed)
        self.assertFalse(re.search(r"[A-Za-z]", text))
        self.assertIn("أعلى من آخر سعر بيع سجلناه، وكان 53.80", text)

    def test_style_sets_the_length(self):
        words = {st: len(self.story(st)["plan"]["short_body_ar"].split()) for st in "ABC"}
        self.assertGreaterEqual(words["A"], words["B"])
        self.assertGreaterEqual(words["B"], words["C"])

    def test_body_fits_the_render_gate_on_the_measured_voice(self):
        # The render gate rejects a Short outside 35-45 s. Budgeting by the old prose style targets
        # (2.3 wps) produced a 72 s script on the real Edge voice; sizing against the slowest and the
        # fastest measured voice keeps the estimated total inside the gate for every style, with and
        # without a prior rate.
        prefix_words = 2 + len(pp.SOURCE_NAME.split())
        for st in "ABC":
            for prior in (None, {"date": "2026-12-01", "buy": 53.7, "sell": 53.8}):
                s = self.story(st, prior)
                plan = s["plan"]
                total = (len(plan["short_hook_ar"].split()) + prefix_words
                         + len(plan["short_body_ar"].split()) + pp._closing_words())
                self.assertGreaterEqual(total / pp.PRICE_SPOKEN_WPS_FAST, pp.MIN_SECONDS, (st, prior, total))
                self.assertLessEqual(total / pp.PRICE_SPOKEN_WPS_SLOW, pp.MAX_SECONDS, (st, prior, total))

    def test_no_investment_wording(self):
        text = self.story()["plan"]["narration_ar"]
        for bad in ("اشتر", "فرصة", "انصح", "ينصح", "توقع"):
            self.assertNotIn(bad, text)


class OrchestrationTests(unittest.TestCase):
    def test_history_roundtrip_and_prior(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "h.json"
            first = pp.build_price_stories(("USD", "KWD"), today=TODAY, history_path=path, fetch=lambda: page())
            self.assertEqual(len(first), 2)
            next_day = date(2026, 12, 3)
            second = pp.build_price_stories(("USD",), today=next_day, history_path=path,
                                            fetch=lambda: page(day="03/12/2026", usd=("54.0", "54.2")))
            self.assertIn("أعلى من آخر سعر بيع سجلناه، وكان 53.99", second[0]["plan"]["short_body_ar"])

    def test_fetch_failure_and_stale_return_nothing(self):
        def boom():
            raise OSError("down")
        self.assertEqual(pp.build_price_stories(today=TODAY, fetch=boom), [])
        self.assertEqual(pp.build_price_stories(today=TODAY, fetch=lambda: page(day="30/11/2026")), [])


if __name__ == "__main__":
    unittest.main()
