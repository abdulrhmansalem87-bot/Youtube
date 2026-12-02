import os
import unittest
from unittest import mock

from newsflow import pipeline


class RequirePlanTests(unittest.TestCase):
    def test_default_on_and_env_off(self):
        os.environ.pop("NEWSFLOW_REQUIRE_PLAN", None)
        self.assertTrue(pipeline.short_requires_plan())
        with mock.patch.dict(os.environ, {"NEWSFLOW_REQUIRE_PLAN": "0"}):
            self.assertFalse(pipeline.short_requires_plan())

    def test_plan_required_not_thin(self):
        self.assertTrue(pipeline.short_has_plan({"plan": {"headline_ar": "x"}}))
        self.assertFalse(pipeline.short_has_plan({"title": "no plan"}))
        self.assertFalse(pipeline.short_has_plan({"plan": {"headline_ar": "x", "thin": True}}))
        self.assertFalse(pipeline.short_has_plan(None))

    def test_both_short_paths_use_the_rule(self):
        import inspect
        source = inspect.getsource(pipeline)
        self.assertEqual(source.count("short_requires_plan()"), 3)  # def check + pool + shorts-only
        self.assertIn("[SHORT_BLOCKED]", source)


if __name__ == "__main__":
    unittest.main()
