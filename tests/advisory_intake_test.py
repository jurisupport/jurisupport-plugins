"""Exercise the versioned prep contract without a server or optional libraries."""
import copy
import itertools
import json
from pathlib import Path
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / "plugins/jurisupport"
sys.path.insert(0, str(PLUGIN / "tools/advisory"))
import intake  # noqa: E402

PRESETS = [intake.read(path) for path in sorted(intake.PRESETS.glob("*.json"))]


def packet(selected):
    return dict(schemaVersion="1.0", source="local", createdAt="2026-12-27T08:00:00+09:00",
                packetId="demo-001", revision=1, publicUrls=["https://example.org/shop"],
                attachmentRefs=[], presets=[{"id": p["id"], "version": 1} for p in selected],
                answers=[{"questionId": q["id"], "value": "unknown"}
                         for p in selected for q in p["questions"]])


class IntakeTest(unittest.TestCase):
    def test_all_combinations(self):
        self.assertEqual(len(PRESETS), 6)
        self.assertEqual(len(intake.validate(packet(PRESETS))), 43)
        for count in range(1, 7):
            for chosen in itertools.combinations(PRESETS, count):
                data = packet(chosen)
                data["answers"][0]["value"] = "unanswered"
                data.update(source="web", attachmentRefs=["file_01"])
                result = intake.validate(data)
                self.assertEqual(len(result), len(data["answers"]))
                self.assertEqual(result[0]["value"], "unanswered")
                self.assertEqual(result[1]["value"], "unknown")

    def test_malformed(self):
        sample = packet(PRESETS[:1])
        for patch in [dict(schemaVersion="2"), dict(caseId="not-allowed"), dict(revision=True),
                      dict(publicUrls=["file:///tmp/file"]), dict(publicUrls=["https://example.org/?secret"]),
                      dict(publicUrls=["http://127.1/"]), dict(publicUrls=["http://dev.internal/"]),
                      dict(attachmentRefs=["../file"]), dict(presets=sample["presets"] * 2),
                      dict(answers=sample["answers"][:-1]), dict(answers=sample["answers"][:1] * 6),
                      dict(createdAt="2026-02-30T01:00:00Z")]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                intake.validate({**sample, **patch})

    def test_revisions(self):
        with tempfile.TemporaryDirectory(prefix="자문 자료 ") as base:
            path = Path(base) / "A-001"
            first = packet(PRESETS[:1])
            self.assertEqual(intake.accept(path, first)["result"], "accepted")
            self.assertEqual(intake.accept(path, first)["result"], "unchanged")
            second = copy.deepcopy(first)
            second["answers"][0]["value"] = "yes"
            with self.assertRaises(ValueError):
                intake.accept(path, second)
            second["revision"] += 1
            self.assertEqual(intake.accept(path, second)["result"], "pending")
            self.assertEqual(intake.read(path / "advisory-matter.json")["imports"], [first])
            self.assertEqual(intake.accept(path, second, True)["result"], "accepted")
            self.assertEqual(intake.read(path / "advisory-matter.json")["imports"], [first, second])
            self.assertEqual(intake.index(path.parent)["indexed"], 1)
            self.assertIn("A-001", (path.parent / "_advisory_index.csv").read_text(encoding="utf-8-sig"))

    def test_contracts(self):
        versions = [json.loads((PLUGIN / f".{host}-plugin/plugin.json").read_text())["version"]
                    for host in ("claude", "codex", "antigravity")]
        self.assertEqual(len(set(versions)), 1)
        self.assertIn(versions[0] + " - ", (PLUGIN / "README.md").read_text())
        for name in ("audit", "protocol"):
            path = PLUGIN / "skills" / ("advisory-" + name) / "SKILL.md"
            self.assertIn("name: advisory-" + name, path.read_text())
        for name in ("audit", "matter", "intake"):
            self.assertEqual(intake.read(PLUGIN / "schemas" / f"advisory-{name}.schema.json")["type"], "object")


if __name__ == "__main__":
    unittest.main()
