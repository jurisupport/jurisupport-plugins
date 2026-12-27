"""Clause-level amendment tests use only synthetic provisions."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "plugins/jurisupport/tools/advisory"
sys.path.insert(0, str(TOOLS))
from clauses import check_amendment  # noqa: E402


ORIGINAL = """## 제8조(접수)
① 주문 내역
② 판매자 및 운영자가 심사한다. 다만 사유를 표시한다.
1. 유상 시연권의 등록
2. 개별 생산 상품의 주문
3. 전자문서 교부
③ 판매자와 운영자는 이의를 접수한다.
④ 전자우편으로 통지한다.
제9조(기타)
① 별도 고지"""

PARTIAL = """### 제8조(접수) 제2항 제2·3호 및 제3항 부분 교체 문안
*(기존 제1호를 유지한다.)*
> 2. 개별 생산 상품의 처리
> 3. 전자문서 교부와 저장
>
> ③ 판매자와 운영자는 이의를 직접 접수한다."""


class AmendmentTest(unittest.TestCase):
    def test_cli(self):
        with tempfile.TemporaryDirectory(prefix="계약 대조 ") as tmp:
            source, opinion = (Path(tmp) / f for f in ("original.txt", "proposal.md"))
            source.write_text(ORIGINAL, encoding="utf-8")
            opinion.write_text(PARTIAL, encoding="utf-8")

            def run(*args, expected=1):
                proc = subprocess.run([sys.executable, "-I", "-B", TOOLS / "lint_advisory.py",
                                       opinion, "--clause", "제8조", *args], cwd=tmp,
                                      capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(proc.returncode, expected, proc.stderr + proc.stdout)
                return json.loads(proc.stdout) if expected != 2 else None

            run(expected=2)
            args = ["--original", source, "--term", "운영자"]
            good = run(*args, expected=0)
            self.assertFalse(good["clauseCheck"]["issues"])
            self.assertIn("제8조 ② 1.", good["clauseCheck"]["preserved"])
            self.assertNotEqual(good["verdict"], "SEND")
            opinion.write_text("### 제8조 제2항·제3항 교체 문안\n> 대리인이 확인한다.", encoding="utf-8")
            bad = run(*args)
            self.assertIsNone(bad["clauseCheck"]["after"])
            self.assertEqual(bad["gates"]["G3"]["status"], "FAIL")
            self.assertEqual({i["file"] for i in bad["issues"]}, {opinion.name, source.name})
            opinion.write_text(PARTIAL.replace("제8조", "제9조"), encoding="utf-8")
            self.assertEqual(run(*args)["gates"]["G3"]["status"], "UNKNOWN")

    def test_preserve_unaffected(self):
        r = check_amendment(ORIGINAL, PARTIAL, "제8조", ["운영자"])
        self.assertEqual(r["issues"], [])
        self.assertIn("1. 유상 시연권의 등록", r["after"])
        self.assertIn("2. 개별 생산 상품의 처리", r["after"])
        self.assertIn("④ 전자우편으로", r["after"])
        self.assertNotIn("제9조", r["after"])
        self.assertIn("제8조 ② 1.", r["preserved"])

    def test_mixed_loss_and_role(self):
        opinion = """판매자·운영자 정산을 검토한다.
### 제8조 제2항·제3항 교체 문안
> 판매자는 개별 생산 상품을 확인한다.
>
> 전자문서 교부를 안내한다.
>
> 삭제 이유를 고지한다.
### 제9조(판매자 정산) 교체 문안
> 판매자는 직접 정산을 한다."""
        r = check_amendment(ORIGINAL, opinion, "제8조", ["운영자"])
        self.assertIsNone(r["after"])
        rules = [i["rule"] for i in r["issues"]]
        self.assertIn("ambiguous", rules)
        self.assertIn("role-mismatch", rules)
        self.assertIn("lost-exception", rules)
        self.assertIn("lost-term", rules)
        self.assertEqual(rules.count("missing-clause"), 1)
        self.assertEqual(rules.count("lost-number"), 2)

    def test_grid_per_page_offset(self):
        first, second = 12, 15
        grid = "\n".join([
            "현행".ljust(first) + "개정안",
            "제8조(이전)".ljust(first) + "제8조(접수)",
            "① 이전".ljust(first) + "① 주문 내역",
            "② 잘못된 열".ljust(first) + "** ② 운영자가 고지한다.",
            "1. 삭제".ljust(first) + "  1. 유상 시연권의 등록**",
            "<PARSED TEXT FOR PAGE: 2 / 2>",
            "현행".ljust(second) + "개정안",
            "3. 이전".ljust(second) + " 2. 개별 생산 상품의 주문",
            "4. 이전".ljust(second) + " 3. 전자문서 교부",
            "5. 이전".ljust(second) + "③ 운영자는 이의를 접수한다.",
            "".ljust(second) + "④ 전자우편으로 통지한다.",
            "".ljust(second) + "제9조(기타)",
        ])
        r = check_amendment(grid, PARTIAL, "제8조", ["운영자"])
        self.assertEqual(r["issues"], [])
        self.assertNotIn("이전", r["before"])
        self.assertNotIn("잘못된", r["before"])
        self.assertIn("1. 유상 시연권의 등록", r["after"])
        self.assertIn("④ 전자우편으로", r["after"])

    def test_unknown_boundaries(self):
        for src, patch in [
            (ORIGINAL, PARTIAL + "\n" + PARTIAL),
            (ORIGINAL, PARTIAL.replace("제2·3호", "제6호")),
            (ORIGINAL, PARTIAL.replace("2. 개별", "1. 개별")),
            (ORIGINAL, PARTIAL.replace("3. 전자", "2. 전자")),
            (ORIGINAL.replace("3. 전자", "2. 전자"), PARTIAL),
            (ORIGINAL, PARTIAL.replace("제8조", "제8조의2")),
            (ORIGINAL, PARTIAL.replace("제8조", "제8조 및 제9조")),
            (ORIGINAL, PARTIAL.replace("제8조", "제8조 일부")),
            (ORIGINAL, PARTIAL.split(">")[0]),
        ]:
            with self.subTest(src=src, patch=patch), self.assertRaises(ValueError):
                check_amendment(src, patch, "제8조", [])

    def test_compound_article_range(self):
        source = ORIGINAL.replace("제8조", "제8조의2")
        patch = PARTIAL.replace("제8조", "제8조의2").replace("2·3호", "2~3호")
        result = check_amendment(source, patch, "제8조의2", [])
        self.assertIn("개별 생산 상품의 처리", result["after"])

    def test_whole_article(self):
        src = "제8조(자료)\n① 작성\n② 검토"
        patch = "### 제8조(자료) 전면 교체 문안\n> ① 작성\n> ② 검토·확인"
        result = check_amendment(src, patch, "제8조")
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["after"], src + "·확인")
        patch = patch.replace("> ①", "> 제8조(새 표제)\n> ①")
        self.assertTrue(check_amendment(src, patch, "제8조")["after"].startswith("제8조(새 표제)"))
        with self.assertRaises(ValueError):
            check_amendment(src, patch.replace("제8조(새 표제)", "제9조"), "제8조")

    def test_clause_integrity(self):
        for src, patch in [
            (ORIGINAL, PARTIAL.replace("> 3. 전자문서 교부와 저장", "> 3.")),
            (ORIGINAL, PARTIAL.replace("> 3. 전자문서 교부와 저장", "3. 누락된 인용 표시")),
            (ORIGINAL, PARTIAL + "\n> 제11조(추가)"),
            (ORIGINAL, PARTIAL + "\n> ⑤ 범위 밖"),
            (ORIGINAL, "### 제8조 제3항 교체 문안\n> ③"),
            (ORIGINAL, "### 제8조 제3항 교체 문안\n> ③ 수정한다.\n> ③ 중복이다."),
            (ORIGINAL, "### 제8조 제3항 교체 문안\n> ③ 현행 유지"),
            ("제8조(표제만)", "### 제8조 교체 문안\n> 신규 조문"),
        ]:
            with self.subTest(src=src, patch=patch), self.assertRaises(ValueError):
                check_amendment(src, patch, "제8조")

    def test_single_plain_paragraph(self):
        result = check_amendment(ORIGINAL, "### 제8조 제3항 교체 문안\n> 운영자는 이의를 살핀다.", "제8조")
        self.assertEqual(result["issues"], [])
        self.assertIn("③ 운영자는 이의를 살핀다.", result["after"])

    def test_same_number_content_replaced(self):
        patch = PARTIAL.replace("개별 생산 상품의 처리", "거래내역을 삭제한다.")
        r = check_amendment(ORIGINAL, patch, "제8조", [])
        self.assertIn("changed-content", [i["rule"] for i in r["issues"]])


if __name__ == "__main__":
    unittest.main()
