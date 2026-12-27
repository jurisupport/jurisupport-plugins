"""Small synthetic examples exercise source parsing. No network or private fixtures."""
from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

TOOLS = Path(__file__).resolve().parents[1] / "plugins/jurisupport/tools/advisory"
sys.path.insert(0, str(TOOLS))
import authority_check as ac  # noqa: E402

DAY = date(2025, 3, 1)
ROW = "|청약철회 방해|제21조 제1항 제1호, 제45조 제3항 제2호|50만 원|80만 원|120만 원|"
ANNEX = f"""기준일 2025.03.01
「{ac.EC} 시행령」 [시행 2025.02.20]
[별표 3] <개정 2025. 2. 15.> (단위: 만원)
<tr><td>1차</td><td>2차</td><td>3차</td></tr>
<tr><td>자. 법 제21조제1항제1호부터</td><td>법 제45조제3항제2호</td><td>50</td><td>80</td><td>120</td></tr>"""
DECISION = """사건번호: 2023전자0000
결정일자: 2024.1.2.
주문: 위약금, 구매후기, 청약철회. 과태료 금액 : 2,000,000원
결정요지: 2. 가. 금지명령. 위 2. 나. 1)항 및 2. 다. 1)항은 각각 1백만 원씩, 총 200만 원"""
TERMS = """신유형 상품권 표준약관 제10073호(2024. 1. 1. 개정)
도래하기 20일 전 통지를 포함하여 2회 이상
3만원 이하의 상품권의 경우 80%, 3만원 초과의 상품권의 경우 90%
적립금 환불의 경우 95%. 적립금 반환은 고객이 요구하는 경우에 한함"""


class Authorities(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.issues = []
        self.flag = lambda rule, message, n: self.issues.append((rule, n))

    def cli(self, body, topic):
        doc = self.root / "draft.md"
        doc.write_text(body, encoding="utf-8")
        r = subprocess.run([sys.executable, "-I", "-B", TOOLS / "lint_advisory.py", doc, "--topic", topic,
                            "--authorities", self.root, "--as-of", DAY.isoformat()], capture_output=True, text=True)
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return json.loads(r.stdout)

    def test_date_and_units(self):
        for broken in (ANNEX.replace("03.01", "02.28"), ANNEX.replace("만원", "원"),
                       ANNEX.replace("2025.02.20", "2025.03.02"), ANNEX.replace("2025. 2", "2025. 4")):
            with self.assertRaises(ValueError):
                ac.parse_annex(broken, DAY)

    def test_three_levels_and_changed_reference(self):
        values = ac.compare_rates(ANNEX, DAY, {
            4: ROW.replace("50만 원", "500,000원"), 9: ROW.replace("80만 원", "8만 원"),
            11: ROW.replace("제21조", "제20조"), 12: ROW.replace("50만 원", "500만 원"),
            13: ROW.replace("120만 원", "120원")}, self.flag)
        self.assertEqual(values["rows"][0]["won"], [500000, 800000, 1200000])
        self.assertEqual(self.issues, [("annex-amount", 9), ("annex-reference", 11),
                                       ("annex-amount", 12), ("annex-amount", 13)])

    def test_order_is_distinct_from_legal_schedule(self):
        good = "2023전자0000 과태료 총 200만 원, 구매후기 100만 원, 철회 방해 100만 원. 위약금은 금지명령"
        bad = "2023전자0000 위약금 징수 및 청약철회 방해 과태료 200만 원"
        result = ac.compare_decision(DECISION, DAY, {2: bad, 5: good}, self.flag)
        self.assertEqual(result["amountEach"], 1000000)
        self.assertEqual(self.issues, [("decision-allocation", 2)])
        with self.assertRaises(ValueError):
            ac.compare_decision(DECISION.replace("2,000,000", "1,000,000"), DAY, {5: good}, self.flag)

    def test_original_terms_and_unsupported_hwpx(self):
        path = self.root / "voucher-10073.hwpx"
        with ZipFile(path, "w") as archive:
            archive.writestr("Contents/section0.xml", f"<body>{TERMS}</body>")
        line = "신유형 상품권 표준약관(2024.1.1. 개정)"
        result = self.cli(line + "\n상품권 만료 20일 전부터 2회, 3만원 초과 80%, 적립금 95%", "voucher")
        self.assertEqual({f["rule"] for f in result["issues"]},
                         {"voucher-notice", "voucher-rate", "voucher-points"})
        brief = self.cli(line + "\n만료 20일 전 2회↑ 통지\n적립금 요구 시 95%", "voucher")
        self.assertEqual([(i["rule"], i["line"]) for i in brief["issues"]],
                         [("voucher-notice", 2), ("voucher-points", 3)])
        self.assertFalse(self.cli(line + " 만료 20일 전 통지를 포함해 2회, 3만원 초과 90%", "voucher")["issues"])
        path.write_bytes(b"broken")
        self.assertEqual(self.cli(line, "voucher")["gates"]["G2"]["status"], "UNKNOWN")

    def test_require_applicable_article_and_citation(self):
        path = self.root / "law-20250301-000798-제102조.txt"
        sample = "저작권법 제102조 제1항 제3호 나목"
        self.assertEqual(self.cli(sample, "copyright")["gates"]["G2"]["status"], "UNKNOWN")
        content = ("efYd=20250301\n법령명: 저작권법\n시행일: 20240101\n제102조 시험\n"
                   "나. 온라인서비스제공자가 침해행위를 통제할 권한과 능력, 직접적인 금전적 이익")
        path.write_text(content, encoding="utf-8")
        self.assertTrue(self.cli("복제·전송 제103조", "copyright")["issues"])
        self.assertFalse(self.cli(sample, "copyright")["issues"])
        path.write_text(content.replace("20250301", "20240301"), encoding="utf-8")
        self.assertEqual(self.cli(sample, "copyright")["gates"]["G2"]["status"], "UNKNOWN")

    def test_fingerprint_binds_original(self):
        path = self.root / "decision-1.txt"
        path.write_text(DECISION, encoding="utf-8")
        first = self.cli("의결 2023전자0000", "decision")
        path.write_text(DECISION + "\n추가 사유", encoding="utf-8")
        second = self.cli("의결 2023전자0000", "decision")
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])


if __name__ == "__main__":
    unittest.main()
