import copy
import json
import unittest

from deployment.relay_runtime import build_prompt, lookup_knowledge, validate_metadata


class RelayRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            "version": 1, "mode": "cascade", "maxDurationSeconds": 180,
            "agent": {
                "name": "Mira", "businessName": "Maple Bicycle Repairs",
                "instructions": "Be concise.", "greeting": "Welcome!",
                "knowledge": "Repairs start at $40.\nOpen Tuesday to Saturday.\nBike tune-ups available.",
                "voice": "alloy", "language": "en",
            },
        }

    def parse(self, data):
        return validate_metadata(json.dumps(data))

    def test_modes_and_voices(self):
        self.assertEqual(self.parse(self.data), self.data)
        self.data["mode"] = "realtime"
        for voice in ("alloy", "coral", "sage"):
            self.data["agent"]["voice"] = voice
            self.assertEqual(self.parse(self.data)["agent"]["voice"], voice)
        self.data["mode"] = "cascade"
        with self.assertRaises(ValueError):
            self.parse(self.data)

    def test_duration_is_rejected_not_clipped(self):
        for duration in (30, 180):
            self.data["maxDurationSeconds"] = duration
            self.assertEqual(self.parse(self.data)["maxDurationSeconds"], duration)
        for duration in (29, 181, True, 30.0, "180"):
            self.data["maxDurationSeconds"] = duration
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                self.parse(self.data)

    def test_bad_metadata(self):
        for raw in ("", "{}", "[]", '{"version":1,"version":1}', 'null', '"' + 'x' * 32768 + '"'):
            with self.subTest(raw=raw[:30]), self.assertRaises(ValueError):
                validate_metadata(raw)
        cases = []
        for path, value in (("version", True), ("version", 2), ("mode", "solar"),
                            ("agent", None), ("extra", "x")):
            item = copy.deepcopy(self.data)
            item[path] = value
            cases.append(item)
        for field, value in (("extra", 1), ("name", " "), ("knowledge", "x" * 20001),
                             ("language", "fr"), ("voice", "nova"), ("greeting", None)):
            item = copy.deepcopy(self.data)
            item["agent"][field] = value
            cases.append(item)
        for item in cases:
            with self.subTest(item=str(item)[:100]), self.assertRaises(ValueError):
                self.parse(item)

    def test_prompt_is_sector_neutral_and_grounded(self):
        prompt = build_prompt(self.parse(self.data))
        for text in ("Maple Bicycle Repairs", "Repairs start at $40", "AI voice assistant",
                     "do not know", "CRM", "consent", "transient"):
            self.assertIn(text, prompt)
        self.assertNotIn("solar", prompt.lower())

    def test_lexical_lookup(self):
        knowledge = self.data["agent"]["knowledge"]
        self.assertEqual(lookup_knowledge(knowledge, "BIKE tune-ups"), "Bike tune-ups available.")
        self.assertEqual(lookup_knowledge(knowledge, "repairs open").splitlines(),
                         ["Repairs start at $40.", "Open Tuesday to Saturday."])
        self.assertEqual(lookup_knowledge(knowledge, "dentist"), "No matching knowledge found.")
        self.assertEqual(lookup_knowledge(knowledge, "!!!"), "No matching knowledge found.")


if __name__ == "__main__":
    unittest.main()
