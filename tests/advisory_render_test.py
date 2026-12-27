"""Offline output isolation, browser QA, PDF and failure cases for advisory opinions."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "plugins" / "jurisupport" / "tools" / "advisory"
sys.path.insert(0, str(TOOLS))
import render_check
import render_opinion


class AdvisoryRender(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((render_opinion.ASSETS / "opinion-example.json").read_text(encoding="utf-8"))
        tmp = tempfile.TemporaryDirectory(prefix="opinion test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "가상 검토 1"

    def cli(self, script, *args):
        return subprocess.run([sys.executable, "-I", "-B", str(TOOLS / script), *args],
                              cwd=self.root, capture_output=True, text=True)

    def generate(self):
        source = self.root / "input.json"
        source.write_text(json.dumps(self.data), encoding="utf-8")
        result = self.cli("render_opinion.py", source, "--out", self.folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        return source

    def test_candidate_projection(self):
        self.data["title"] = '제품 A & B < C "확인"'
        self.data["conflicts"] = ["검토자만 볼 문장 <script>alert(1)</script>"]
        files = render_opinion.build(self.data)
        self.assertIn("검토자만 볼 문장", files["review.html"])
        self.assertIn("&lt;script&gt;", files["review.html"])
        self.assertIn("제품 A &amp; B &lt; C", files["client.html"])
        self.assertEqual(files["client.html"].count("<svg "), 6)
        self.assertEqual(set(json.loads(files["client.json"])), {"title", "body", "diagrams"})
        for name, raw in files.items():
            self.assertNotIn("<script", raw)
            if name != "review.html":
                self.assertNotIn("검토자만 볼 문장", raw)
                self.assertNotIn("data-internal", raw)
                self.assertNotIn("preview", raw)

    def test_invalid_inputs(self):
        note = self.data["conflicts"][0]
        for changes in ({"comment": "비공개"}, {"summary": "INTERNAL_REVIEW_ONLY"},
                        {"summary": "내부\u200b메모"}, {"summary": "내부&#32;메모"},
                        {"summary": note.replace(" ", "\n")}, {"summary": "검토 의견\n상충"},
                        {"summary": "메모<!-- 숨김 -->"},
                        {"summary": "내부 메모"}, {"title": self.data["conflicts"][0]},
                        {"title": "A—B"}, {"summary": "/Users/example/file"},
                        {"summary": "123456-1234567"}, {"summary": "<script>alert(1)</script>"},
                        {"diagrams": self.data["diagrams"] * 2},
                        {"actions": [{"owner": "담당", "task": "확인", "due": "오늘", "private": "hidden"}]},
                        {"comparison": {"fine": 1, "surcharge": 2}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                render_opinion.build({**self.data, **changes})
        self.data["diagrams"][0]["labels"][1] = "한" * 21
        with self.assertRaises(ValueError):
            render_opinion.build(self.data)

    def test_tampered_bundle_and_overwrite(self):
        self.data["summary"] = "Enable online refunds only after approval."
        source = self.generate()
        render_check.read_bundle(self.folder)
        self.assertNotEqual(self.cli("render_opinion.py", source, "--out", self.folder).returncode, 0)
        for name in ("client.html", "checklist.html", "review.html", "client.json"):
            path = self.folder / name
            original = path.read_text(encoding="utf-8")
            path.write_text(original + " ", encoding="utf-8")
            with self.assertRaises(ValueError):
                render_check.read_bundle(self.folder)
            path.write_text(original, encoding="utf-8")
        path = self.folder / "client.html"
        path.write_text(path.read_text(encoding="utf-8") + "<!-- INTERNAL_REVIEW_ONLY -->", encoding="utf-8")
        with self.assertRaises(ValueError):
            render_check.read_bundle(self.folder)

    def test_missing_browser(self):
        result = self.cli("render_check.py", self.folder, "--chrome", self.root / "missing")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "unverified")

    def test_rejects_coherent_but_private_or_active_exports(self):
        files = render_opinion.build(self.data)
        for name, replace_text in (
            ("client.json", lambda s: s.replace(
                '"body": "', '"body": "\\uB0B4\\uBD80 \\uBA54\\uBAA8')),
            ("client.json", lambda s: s.replace('"labels":', '"private":1,"labels":')),
            ("client.html", lambda s: s.replace("<h1>", "<h1>내부<b>메모</b>")),
            ("client.html", lambda s: s.replace("<h1>", "<h1 data-secret='memo'>")),
            ("client.html", lambda s: s.replace("<h1>", "<h1><noscript>메시지</noscript>")),
            ("checklist.html", lambda s: s.replace("<h1>", "<h1 onclick='ok()'>")),
            ("review.html", lambda s: s.replace("<main>", "<main>추가 의견")),
        ):
            with self.subTest(name=name):
                folder = self.root / "검사"
                folder.mkdir(exist_ok=True)
                changed = {**files, name: replace_text(files[name])}
                tag = '<meta name="bundle" content="'
                review, rest = changed["review.html"].split(tag)
                changed["review.html"] = review + rest.split('">', 1)[1]
                digest = render_opinion.fingerprint(changed)
                changed["review.html"] = changed["review.html"].replace(
                    "</head>", tag + digest + '"></head>', 1)
                for file, value in changed.items():
                    (folder / file).write_text(value, encoding="utf-8")
                with self.assertRaises(ValueError):
                    render_check.read_bundle(folder)

    def test_strict_pdf_tools_required(self):
        from unittest.mock import patch
        with patch.object(shutil, "which", return_value=None):
            with self.assertRaises(ValueError):
                render_check.pdf_report(Path("result.pdf"), strict=True)

    def test_refuses_private_pdf_text_metadata_and_non_a4(self):
        from unittest.mock import patch
        info = b"JavaScript: no\nForm: none\nPages: 1\n"
        xml = (b'<doc><page width="595" height="842"><word xMin="42" yMin="32" '
               b'xMax="92" yMax="45">public</word></page></doc>')
        for metadata, words in (
            (info, xml.replace(b"public", b"INTERNAL_REVIEW_ONLY")),
            (info + b"Title: file:///private/demo\n", xml),
            (info, xml.replace(b"595", b"608")),
            (info, xml.replace(b'="42"', b'="0"')),
            (info, b'<doc><page width="595" height="842"></page></doc>'),
        ):
            with patch.object(shutil, "which", return_value="poppler"), \
                 patch.object(subprocess, "check_output", side_effect=(metadata, words)), \
                 self.assertRaises(ValueError):
                render_check.pdf_report(Path("result.pdf"), strict=True)

    @unittest.skipUnless(render_check.browser_path(), "Chrome not installed")
    def test_browser_print(self):
        self.data["comparison"] = {"fine": 12, "surcharge": 25, "source": "도식 시험용 가상 수치"}
        self.data["diagrams"][0]["labels"][0] = "가" * 20
        self.generate()
        result = self.cli("render_check.py", self.folder, "--pdf", "--capture")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)["files"]
        self.assertTrue(report["review.html"]["toggle"])
        self.assertFalse(report["client.html"]["toggle"])
        self.assertEqual(report["client.html"]["diagrams"], 6)
        for medium in ("screen", "print"):
            metrics = report["client.html"][medium]
            self.assertGreaterEqual(metrics["minBodyPt"], 13.99)
            self.assertGreaterEqual(metrics["minAuxPt"], 11.99)
            self.assertGreaterEqual(metrics["minSvgPt"], 11.99)
        if shutil.which("pdfinfo") and shutil.which("pdftotext"):
            pdf = report["client.html"]["pdf"]
            self.assertEqual(pdf["status"], "passed")
            self.assertGreater(pdf["pages"], 1)
        for base in ("client", "checklist"):
            path = self.folder / (base + ".pdf")
            self.assertTrue(path.read_bytes().startswith(b"%PDF-"))
            self.assertTrue((self.folder / (base + ".png")).read_bytes().startswith(b"\x89PNG"))
            if shutil.which("pdftotext"):
                raw = subprocess.check_output(["pdftotext", str(path), "-"]).decode()
                self.assertNotIn("다른 설명", raw)
                self.assertNotIn("file://", raw)
                self.assertIn("운영팀", raw)
        self.assertFalse((self.folder / "review.pdf").exists())

    @unittest.skipUnless(render_check.browser_path(), "Chrome not installed")
    def test_browser_rejects_clipping_and_small_fonts(self):
        files = render_opinion.build(self.data)
        for name in ("review.html", "client.html"):
            files[name] = files[name].replace('x="133.0"', 'x="830"').replace("font: 14pt", "font: 11pt")
        from unittest.mock import patch
        with patch.object(render_check, "read_bundle", return_value={"client.html": files["client.html"]}):
            result = render_check.inspect(render_check.browser_path(), self.folder)
        self.assertEqual(result["status"], "failed")
        self.assertIn("svg-bounds:0", result["files"]["client.html"]["errors"])
        self.assertIn("font-size:P", result["files"]["client.html"]["errors"])

    @unittest.skipUnless(render_check.browser_path(), "Chrome not installed")
    def test_checks_later_print_rules_and_oversize_rows(self):
        from unittest.mock import patch
        raw = render_opinion.build(self.data)["client.html"].replace(
            "</style>", "@media print { .lead {font-size:10pt} tr {height:300mm} }</style>"
        ).replace("</main>", "<table><tr><td>검사</td></tr></table></main>")
        with patch.object(render_check, "read_bundle", return_value={"client.html": raw}):
            result = render_check.inspect(render_check.browser_path(), self.folder)
        self.assertEqual(result["status"], "failed")
        report = result["files"]["client.html"]
        self.assertFalse(report["screen"]["errors"])
        self.assertIn("font-size:P", report["print"]["errors"])
        self.assertIn("oversize:TR", report["print"]["errors"])


if __name__ == "__main__":
    unittest.main()
