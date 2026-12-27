"""Synthetic documents only. Never fetch a live site or call a model."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / "plugins/jurisupport"
SCRIPT = ROOT / "tools/advisory/lint_advisory.py"


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="자문 시험 ")
        self.addCleanup(self.tmp.cleanup)
        self.doc = self.file("draft.md", "제1조(목적)\n예시 문안")

    def file(self, name, data):
        path = Path(self.tmp.name) / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def check(self, *args, status=0):
        p = subprocess.run([sys.executable, "-I", "-B", SCRIPT, self.doc, *args],
                           cwd=self.tmp.name, text=True, capture_output=True)
        self.assertEqual(p.returncode, status, p.stderr + p.stdout)
        return json.loads(p.stdout) if status != 2 else None

    def test_ac1(self):
        for text in ["일괄 동의 + 항의 고객만 환불", "일괄 거절 후 항의한 고객에 한해 환불"]:
            self.file("draft.md", "권고\n" + text)
            result = self.check(status=1)
            self.assertEqual(result["verdict"], "REDESIGN")
            self.assertEqual(result["issues"][0]["line"], 2)
            self.assertEqual(result["gates"]["G1"]["status"], "FAIL")
            self.file("draft.md", "“" + text + "” 문구를 삭제한다.")
            self.assertFalse(self.check()["issues"])

    def test_ac2(self):
        for topic in ("escrow", "minor", "p2p", "copyright", "tax-id", "voucher",
                      "before-shipping", "sanction", "decision"):
            self.assertEqual(self.check("--topic", topic, status=1)["issues"][0]["rule"],
                             "missing-" + topic)
        self.file("draft.md", "제재 표\n1차 기준 1,000만 원")
        row = dict(line=2, source="모의 별표", effectiveFrom="2026-07-21",
                   appliesOn="2026-07-20", state="verified", expected="1,000만 원")
        path = self.file("proof.json", [row])
        self.assertEqual(self.check("--evidence", path, status=1)["issues"][0]["rule"], "invalid-source")
        row["appliesOn"] = "2026-07-21"
        self.file("proof.json", [row])
        self.check("--evidence", path)
        self.file("proof.json", [dict(row, source="예시 의결서", expected="1,600만 원")])
        self.assertEqual(self.check("--evidence", path, status=1)["issues"][0]["rule"], "source-mismatch")
        self.file("draft.md", "금액\n1,500만 원")
        self.file("proof.json", [dict(row, expected="500만 원")])
        self.assertEqual(self.check("--evidence", path, status=1)["issues"][0]["rule"], "source-mismatch")

    def test_refund_options_in_tables(self):
        self.file("draft.md", "운영안\n"
                  "| 기존 절차 삭제 | 이의제기·민원 건에 한해 즉시 예외 환불 |\n"
                  "| 예비안 | 일괄 제한 후 민원 건 선제 환불 |\n"
                  "| 처리 절차 | 민원 건은 담당자가 검토한 뒤 예외 환불 |")
        result = self.check(status=1)
        self.assertEqual(result["verdict"], "REDESIGN")
        self.assertEqual([(i["line"], i["rule"]) for i in result["issues"]],
                         [(n, "selective-refund") for n in (2, 3, 4)])

    def test_retired_policy_is_not_a_recommendation(self):
        self.doc = self.file("review.html",
                             "<p>기존 안인 <b>항의 고객만 예외 환불</b> 방식의 폐기를 권고합니다.</p>\n"
                             "<p>민원 건 선제 환불 절차를 폐기합니다.</p>\n"
                             "<p>항의 고객만 환불 방식을 폐기한다.</p>")
        self.assertFalse(self.check()["issues"])
        self.file("review.html", "<p>항의 고객만 환불 방침 폐기 권고</p>"
                  "<p>이의제기 고객은 선제 환불</p>")
        self.assertEqual(self.check(status=1)["verdict"], "REDESIGN")

    def test_surface_notices_span_lines_and_preserve_evidence(self):
        notices = ("판매 기간 종료 이후에는 변심에 의한 취소·교환이 불가합니다.\n"
                   "모집 마감 이후는 주문 취소가 불가능합니다.")
        a = self.file("first.txt", notices)
        b = self.file("second.html", "<p>전자상거래법 및 관련 규정이\n\n적용되지 않습니다.</p>\n"
                      + notices + "\n제2026-예시구-0001")
        result = self.check("--surface", a, "--surface", b, status=1)
        self.assertEqual([x["code"] for x in result["alerts"]], ["URGENT_ACTION"] * 2)
        self.assertEqual([[e["line"] for e in a["evidence"]] for a in result["alerts"]],
                         [[1, 2], [1, 4, 5]])
        self.assertEqual(result["surfaces"][1]["numbers"], ["제2026-예시구-0001"])
        self.assertIn("적용되지 않습니다", result["alerts"][1]["evidence"][0]["quote"])
        self.file("first.txt", "전자상거래법 안내입니다. 이 할인은 적용되지 않습니다.\n"
                  "판매 기간 종료 이후 취소 신청 가능. 포인트 사용 불가")
        self.assertFalse(self.check("--surface", a)["alerts"])

    def test_ac3(self):
        files = [self.file(f"item{i}.html", f"<p>{x}</p>") for i, x in
                 enumerate(["전상법 미적용", "마감 후 취소 불가"])]
        args = ["--surface", files[0], "--surface", files[1],
                "--surface", self.file("footer.txt", "제2026-예시구-0001")]
        result = self.check(*args, status=1)
        self.assertEqual(len(result["alerts"]), 2)
        self.assertEqual(result["surfaces"][2]["numbers"], ["제2026-예시구-0001"])
        self.file(files[0].name, "<div>공지</div>\n<p>마감 후\n<span>취소 불가</span></p>")
        self.assertEqual(self.check(*args, status=1)["surfaces"][0]["matches"][0]["line"], 2)
        for f in files:
            self.file(f.name, "<p>수정 후</p>")
        self.assertFalse(self.check(*args)["alerts"])
        self.file(files[0].name, "<script>동적 내용</script>")
        self.assertEqual(self.check(*args, status=1)["gates"]["G5"]["status"], "UNKNOWN")

    def test_ac4(self):
        for idx in (3, 17):
            old = f"제{idx}조(취소)\n③ 주최자. 다만 예외가 있다.\n1. 가\n2. 나\n3. 다\n4. 라"
            args = ["--mode", "TERMS", "--original", self.file("orig", old), "--term", "주최자"]
            self.file("draft.md", f"제{idx}조(취소)\n③ 크리에이터.")
            issues = self.check(*args, status=1)["issues"]
            self.assertEqual(len(issues), 6)
            self.file("draft.md", old.replace("3. 다", "3. 수정"))
            self.check(*args)
            self.file("draft.md", old + "\n1. 다시")
            self.assertEqual(self.check(*args, status=1)["gates"]["G3"]["status"], "UNKNOWN")

    def test_internal_and_tone(self):
        self.doc = self.file("out.html", '<p style="font-size:10pt">폭탄&#8212;</p><!--INTERNAL_REVIEW_ONLY-->')
        self.assertEqual({x["rule"] for x in self.check(status=1)["issues"]},
                         {"tone", "internal", "active-content", "small-type"})

    def test_review_binding(self):
        for mode in ("OPINION", "TERMS", "CONTRACT", "COMPLIANCE"):
            args = ["--mode", mode, "--original", self.doc]
            scan = self.check(*args)
            self.assertEqual(scan["verdict"], "REVISE")
            self.assertEqual(len(scan["gates"]), 7)
            review = dict(fingerprint=scan["fingerprint"], reviewer="검토자", asOf="2026-12-27",
                          gates={k: dict(status="PASS", reason="시험 근거") for k in scan["gates"]})
            args.extend(["--review", self.file("review.json", review)])
            self.assertEqual(self.check(*args)["verdict"], "SEND")
            review["gates"]["G7"]["status"] = "UNKNOWN"
            self.file("review.json", review)
            self.assertEqual(self.check(*args, status=1)["verdict"], "REVISE")
            self.file("review.json", dict(review, urgent="운영 시정 검토"))
            self.assertTrue(self.check(*args, status=1)["alerts"])
            self.file("draft.md", f"제1조\n{mode} 변경")
            self.check(*args, status=2)


if __name__ == "__main__":
    unittest.main()
