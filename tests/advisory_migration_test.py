"""Legacy migration tests use invented data only. No browser fetch or external service."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "plugins/jurisupport/tools/advisory"
sys.path.insert(0, str(TOOLS))
import migrate_opinion as migrate
import render_check

SOURCE = """<!doctype html><html><head><title>DO_NOT_COPY</title>
<style>body.client-mode .conflict-block {display:none}</style></head><body>
<div class="toolbar"><button onclick="nothing()">DO_NOT_COPY</button></div>
<div class="page"><div class="doc-header"><h1>가상의 업무 절차 시험</h1></div>
<!-- DO_NOT_COPY --><p>공개 문단 <b>본문</b></p>
<div class="conflict-block"><b>검토 의견 상충</b> RESTRICTED_ONE</div>
<section data-internal>RESTRICTED_TWO</section>
<p hidden>DO_NOT_COPY</p><p aria-hidden="true">DO_NOT_COPY</p>
<template>DO_NOT_COPY</template><script>DO_NOT_COPY</script>
<p style="display: none !important">DO_NOT_COPY</p>
<div class="diagram-card"><svg><rect x="45" /><text>요약 1</text><text>세부 설명</text>
<text>요약 2</text><text>최종 확인 사항</text></svg></div>
<h2>자료 확인</h2><table><tr><th>담당</th><th>자료</th></tr>
<tr><td>정산팀</td><td onclick="DO_NOT_COPY">조정 내역 &amp; 근거</td></tr>
<tr><td>실무팀</td><td>실행 일자</td></tr></table></div></body></html>""".encode()


def plan(raw=SOURCE):
    return {"sha256": migrate.inspect(raw)["sha256"], "asOf": "2026-01-01", "checklistTable": 1,
            "diagrams": [{"title": "검토 일정", "kind": "roadmap", "groups": [2, 2],
                          "labels": ["첫 점검", "보완", "재확인"]}]}


class LegacyMigration(unittest.TestCase):
    def test_projection_and_bundle(self):
        inventory = migrate.inspect(SOURCE)
        self.assertEqual(inventory["internalBlocks"], 2)
        self.assertEqual(inventory["tables"], [["담당", "자료"]])
        files = migrate.build(SOURCE, plan())
        review = files["review.html"]
        for name, body in files.items():
            self.assertNotIn("DO_NOT_COPY", body)
            self.assertNotIn("onclick", body)
            self.assertNotIn("<script", body)
            for marker in ("RESTRICTED_ONE", "RESTRICTED_TWO"):
                self.assertEqual(marker in body, name == "review.html")
        for fragment in inventory["diagrams"][0] + ["공개 문단", "실행 일자", "본문"]:
            self.assertIn(fragment, files["client.html"])
            self.assertIn(fragment, json.loads(files["client.json"])["body"])
        self.assertIn("조정 내역 &amp; 근거", files["checklist.html"])
        self.assertEqual(files["checklist.html"].count('type="checkbox"'), 2)
        self.assertEqual(review.partition("<main>")[2], files["client.html"].partition("<main>")[2])
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            for name, body in files.items():
                (folder / name).write_text(body, encoding="utf-8")
            render_check.read_bundle(folder)

    def test_layout_fails_closed(self):
        data = plan()
        for k, v in [("checklistTable", 0), ("checklistTable", 2), ("diagrams", []), ("sha256", "old")]:
            with self.subTest(key=k, value=v), self.assertRaises(ValueError):
                migrate.build(SOURCE, dict(data, **{k: v}))
        for k, v in [("groups", [1, 1]), ("groups", [0, 4]), ("labels", ["검토"] * 4),
                     ("title", "내부 검토"), ("labels", ["일정", "<img>", "재확인"])]:
            changed = deepcopy(data)
            changed["diagrams"][0][k] = v
            with self.subTest(key=k, value=v), self.assertRaises(ValueError):
                migrate.build(SOURCE, changed)

    def test_reject_unknown_private_scope(self):
        for replacement in ['<div class="undocumented">x</div>', '<p style="opacity:0">x</p>',
                            '<style>p{display:none}</style>', '<iframe>secret</iframe>',
                            '<p>검토 <b>의견</b> 상충</p>', '<div>:</section>']:
            raw = SOURCE.replace(b"<!-- DO_NOT_COPY -->", replacement.encode())
            with self.subTest(fragment=replacement), self.assertRaises(ValueError):
                migrate.build(raw, plan(raw))

    def test_isolated_cli_and_no_overwrite(self):
        with tempfile.TemporaryDirectory(prefix="검토 자료 ") as d:
            source = Path(d) / "input.html"
            source.write_bytes(SOURCE)
            cfg = Path(d) / "layout.json"
            cfg.write_text(json.dumps(plan()), encoding="utf-8")
            out = Path(d) / "result"
            command = [sys.executable, "-I", "-B", TOOLS / "migrate_opinion.py", source]
            report = subprocess.check_output([*command, "--inspect"], cwd=d)
            self.assertEqual(json.loads(report)["sha256"], plan()["sha256"])
            command.extend(["--layout", cfg, "--out", out])
            subprocess.run(command, cwd=d, capture_output=True, check=True)
            self.assertTrue((out / "client.json").exists())
            self.assertNotEqual(subprocess.run(command, cwd=d, capture_output=True).returncode, 0)
            self.assertEqual(source.read_bytes(), SOURCE)


if __name__ == "__main__":
    unittest.main()
