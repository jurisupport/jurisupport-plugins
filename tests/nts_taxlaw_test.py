#!/usr/bin/env python3
"""Offline regression tests for the nts-taxlaw-search helper (no network)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "jurisupport" / "skills" / "nts-taxlaw-search" / "nts_taxlaw.py"
spec = importlib.util.spec_from_file_location("nts_taxlaw", SCRIPT)
nts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nts)


def row(doc_id, number):
    return {"dcm": {"DOC_ID": doc_id, "NTST_DCM_DSCM_CNTN": number, "NTST_DCM_RGT_DT": "20180419000000",
                    "TTL": "<!HS>동거주택<!HE> 공제", "GIST_CNTN": "요지", "NTST_DCM_DCS_CL_CD": "05"}}


LIST = {"top": [{"categoryMap": {"SUB_ID_CATEGORY": [{"name": "001_08", "count": "1450"}]}}],
        "body": [row("1" * 18, "<!HS>조심<!HE>-2019-서-4361"), row("2" * 18, "<!HS>조심<!HE>-2016-서-4361")]}
DOC = {"dcmDVO": {"ntstDcmClCd": "09", "ntstDcmDscmCntn": "대법원-2020-두-1", "ntstDcmRgtDt": "20201231",
                  "ntstDcmTtl": "제목", "ntstLwsDfntYn": "N"},
       "dcmHwpEditorDVOList": [{"dcmFleByte": "<style>p{}</style><p>주&nbsp;문</p><table><tr><td>가</td><td>나</td></tr></table>"}]}


def run(argv, result):
    out = io.StringIO()
    with mock.patch.object(nts, "action", return_value=result) as act, \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = nts.main(argv)
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), act


class NtsTaxlawTest(unittest.TestCase):
    def test_search_without_dates(self):
        code, out, act = run(["search", "동거주택", "--type", "심판청구", "--tax", "상속증여세"], LIST)
        self.assertEqual(code, 0)
        self.assertIn("총 1,450건 중 2건", out)
        self.assertIn("조심-2016-서-4361 / 2018. 4. 19. / 기각", out)
        self.assertNotIn("<!H", out)
        param = act.call_args.args[1]
        self.assertEqual((param["bltnStrtDt"], param["bltnEndDt"]), ("", ""))
        self.assertEqual(param["ntstTlawClCdList"], ["308"])
        self.assertEqual(param["collectionName"], "precedent,precedent_gr")

    def test_date_and_type_validation(self):
        _, _, act = run(["search", "가", "--from", "2026-04-03"], LIST)
        self.assertEqual(act.call_args.args[1]["bltnStrtDt"], "20260403")
        self.assertEqual(run(["search", "가", "--from", "2026-13-01"], LIST)[0], 2)
        self.assertEqual(run(["search", "가", "--type", "예규"], LIST)[0], 2)

    def test_number_requires_exact_match(self):
        with mock.patch.object(nts, "action", return_value=LIST):
            self.assertEqual([x["id"] for x in nts.find_number("조심2016서4361")], ["2" * 18])
        code, out, _ = run(["get", "조심9999서1"], LIST)
        self.assertEqual(code, 1)
        self.assertIn("[미확인]", out)

    def test_document_text(self):
        code, out, _ = run(["get", "3" * 18], DOC)
        self.assertEqual(code, 0)
        self.assertIn("확정: 진행중", out)
        self.assertIn("주 문\n가 | 나", out)
        self.assertNotIn("p{}", out)

    def test_missing_document_is_error(self):
        self.assertEqual(run(["get", "9" * 18], {"dcmDVO": None})[0], 2)


if __name__ == "__main__":
    unittest.main()
