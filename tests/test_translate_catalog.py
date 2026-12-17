from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import json

from tools.translate_catalog import ash_locales, prepare, translate, write


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.fields = {"summary": {"en": "Find papers."},
                       "description": {"en": "Find papers by DOI."},
                       "servers/public/label": {"en": "Search"}}
        self.release = "ash/search@1.0.0"
        self.source = {self.release: self.fields}

    def test_ash_core_and_optional_extensions(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            write(root / "localization/languages.json", [{"locale": "en"}])
            write(root / "extensions/theme/package.json", {"contributes": {"themes": []}})
            for tag in ["zh-CN", "fr"]:
                write(root / f"extensions/{tag}/package.json",
                      {"contributes": {"localizations": [{"languageId": tag}]}})
            self.assertEqual(ash_locales(root), ["fr", "zh-CN"])

    def test_cache_reuses_unchanged_fields_across_versions_and_locales_are_independent(self):
        cache = {}
        generate = Mock(side_effect=lambda tag, fields: {k: tag + v for k, v in fields.items()})
        prepare(self.source, ["fr", "ja"], cache, {}, generate)
        self.assertEqual(generate.call_count, 2)
        generate.reset_mock()
        self.fields["summary"]["en"] = "Find works."
        release = "ash/search@1.1.0"
        result = prepare({release: self.fields}, ["ja"], cache, {}, generate)
        generate.assert_called_once_with("ja", {"summary": "Find works."})
        self.assertEqual(result[release]["servers/public/label"], {"en": "Search", "ja": "jaSearch"})

    def test_reviewed_copy_and_overrides_follow_exact_source(self):
        self.source["ash/search@0.9.0"] = {
            k: {**v, "fr": "fr" + v["en"]} for k, v in self.fields.items()}
        generate = Mock()
        overrides = {"fr": {"ash/search": {
            "summary": {"en": "Find papers.", "text": "Recherche"},
            "description": {"en": "Old", "text": "Obsolete"}}}}
        result = prepare(self.source, ["fr"], {}, overrides, generate)
        generate.assert_not_called()
        self.assertEqual(result[self.release]["summary"]["fr"], "Recherche")
        self.assertEqual(result[self.release]["description"]["fr"], "frFind papers by DOI.")

    def test_failure_falls_back_as_a_pair_and_does_not_poison_cache(self):
        self.fields["summary"]["fr"] = "Recherche"
        for generate in [None, Mock(side_effect=TimeoutError()), Mock(return_value={}),
                         Mock(return_value={"description": "Recherche", "servers/public/label": "X"}),
                         Mock(return_value={"description": "OK", "servers/public/label": "X" * 129})]:
            cache = {}
            result = prepare(self.source, ["fr"], cache, {}, generate)
            self.assertTrue(all(set(v) == {"en"} for v in result[self.release].values()))
            self.assertFalse(cache)

    @patch.dict("os.environ", OPENAI_API_KEY="test")
    @patch("urllib.request.urlopen")
    def test_translation_request_only_sends_display_copy(self, urlopen):
        response = {"choices": [{"message": {"content": '{"summary":"Recherche"}'}}]}
        urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(response).encode()
        fields = {"summary": "Find papers."}
        self.assertEqual(translate("fr", fields), {"summary": "Recherche"})
        messages = json.loads(urlopen.call_args.args[0].data)["messages"]
        self.assertEqual(json.loads(messages[-1]["content"]), fields)
