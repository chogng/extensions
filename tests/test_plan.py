import unittest

from plan import plan


class PlanTests(unittest.TestCase):
    suites = {"first", "second", "other"}

    def test_selects_only_affected_suites_from_either_half_or_tests(self):
        result = plan([
            "src/plugins/first/1.2.3/server/tool",
            "catalog/plugins/first/1.2.3.json",
            "catalog/plugins/second/1.2.3.json",
            "catalog/plugins/without-tests/1.2.3.json",
        ], self.suites)
        self.assertEqual(result, {
            "full": False, "web": False, "registry": "changed", "plugins": ["first", "second"],
        })
        tests = plan(["tests/plugins/second/test.py"], self.suites)
        self.assertEqual(tests["plugins"], ["second"])
        self.assertEqual(tests["registry"], "none")

    def test_plugins_can_contribute_to_the_shared_language_index(self):
        self.assertEqual(plan(["src/plugins/demo/1.2.3/plugin.json"], self.suites)["registry"], "all")

    def test_web_and_registry_checks_are_independent(self):
        self.assertEqual(plan(["site/catalog.ts"], self.suites), {
            "full": False, "web": True, "registry": "none", "plugins": [],
        })
        mixed = plan(["site/index.html", "catalog/languages/a/1.0.0.json",
                      "src/plugins/first/1.0.0/LICENSE"], self.suites)
        self.assertTrue(mixed["web"])
        self.assertEqual(mixed["registry"], "all")
        self.assertEqual(mixed["plugins"], ["first"])

    def test_main_and_shared_inputs_run_all_checks(self):
        for paths in (None, ["policy/allowed-publishers.txt"], ["tools/validator.rs"],
                      ["revocations/revocations.json"], ["new-shared-input"]):
            self.assertEqual(plan(paths, self.suites), {
                "full": True, "web": True, "registry": "all", "plugins": sorted(self.suites),
            })
