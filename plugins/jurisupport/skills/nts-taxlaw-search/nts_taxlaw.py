#!/usr/bin/env python3
"""국세법령정보시스템(taxlaw.nts.go.kr) 세법해석례·심판례·판례 검색과 본문 조회.

Python 3 표준 라이브러리만 쓴다. 로그인·인증키가 필요 없다.
국세청이 공개한 정식 API가 아니라 사이트 화면이 쓰는 요청을 그대로 쓴다. 사이트가 바뀌면 고쳐야 한다.
한 번에 한 요청만 보내고, 목록은 최대 30건, 본문은 1건씩만 받는다(대량 수집 기능 없음).
"""
from __future__ import annotations

import argparse
import datetime
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://taxlaw.nts.go.kr"
QUESTION = ("01", "02", "03", "04")
TYPES = {
    "사전답변": "01", "질의회신": "02", "과세기준자문": "03", "고시서면질의": "04",
    "과세적부": "05", "이의신청": "06", "심사청구": "07", "심판청구": "08", "판례": "09", "헌재": "10",
}
TYPE_NAMES = {v: k for k, v in TYPES.items()}
TAXES = {
    "국세기본": "301", "국세징수": "302", "법인세": "303", "종합소득세": "305", "부가가치세": "306",
    "양도소득세": "307", "상속증여세": "308", "조세특례": "309", "국제조세": "310", "종합부동산세": "311",
    "원천세": "312", "소비세": "313", "주세": "314", "교육세": "315",
}
RESULTS = {
    "01": "각하", "02": "채택", "03": "불채택", "04": "일부채택", "05": "기각", "06": "경정", "07": "인용",
    "08": "일부인용", "09": "재조사", "10": "국승", "11": "국패", "12": "일부국패", "13": "일부국승",
    "14": "합헌", "15": "위헌", "16": "헌법불합치", "22": "유죄", "23": "일부유죄", "24": "무죄",
}
SORTS = {"정확도": "SCORE/DESC", "최신": "DCM_RGT_DTM/DESC"}


class TaxlawError(Exception):
    pass


def action(action_id: str, param: dict) -> dict:
    body = urllib.parse.urlencode(
        {"actionId": action_id, "paramData": json.dumps(param, ensure_ascii=False)}
    ).encode("utf-8")
    req = urllib.request.Request(BASE + "/action.do", body, {
        "User-Agent": "Mozilla/5.0 (compatible; nts-taxlaw-search)",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            raw = res.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise TaxlawError(f"국세법령정보시스템에 접속하지 못했다: {e}") from e
    try:
        data = json.loads(raw)
        result = data["data"][action_id]
    except (ValueError, KeyError, TypeError) as e:
        raise TaxlawError("응답 형식이 예상과 다르다. 사이트가 개편됐을 수 있다.") from e
    if data.get("status") != "SUCCESS" or not isinstance(result, dict):
        raise TaxlawError(f"사이트가 오류를 돌려줬다: {data.get('message') or data.get('status')}")
    return result


def clean(value) -> str:
    """목록의 강조 표시(<!HS>)를 지우고 한 줄로 만든다."""
    text = re.sub(r"<!H[SE]>", "", str(value or ""))
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"</?[a-zA-Z][^>]*>", " ", text))).strip()


def html_to_text(value: str) -> str:
    text = re.sub(r"(?is)<(script|style|head)\b.*?</\1>|<!--.*?-->", "", value or "")
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(?i)</t[dh]>\s*", " | ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table)>", "\n", text)
    text = html.unescape(re.sub(r"</?[a-zA-Z!][^>]*>", "", text)).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", x).strip() for x in text.split("\n")]
    return re.sub(r"\n{2,}", "\n", "\n".join(x for x in lines if x.strip(" |")))


def fmt_date(value) -> str:
    v = re.sub(r"\D", "", str(value or ""))[:8]
    return f"{int(v[:4])}. {int(v[4:6])}. {int(v[6:])}." if len(v) == 8 else "[미확인]"


def norm(number: str) -> str:
    """조심2016서4361, 조심-2016-서-4361을 같은 번호로 본다."""
    return re.sub(r"[\s\-‐–_]", "", number or "")


def doc_url(doc_id: str, type_code: str) -> str:
    path = "/qt/USEQTA002P.do" if type_code in QUESTION else "/pd/USEPDA002P.do"
    return f"{BASE}{path}?ntstDcmId={doc_id}"


def search(words, type_code, taxes=(), sort="정확도", date_from="", date_to="", exclude=(), n=10, page=1):
    kind = "question,question_gr" if type_code in QUESTION else "precedent,precedent_gr"
    r = action("ASIPDI002PR01", {
        "startCount": page, "viewCount": n, "schDtBase": "DCM_RGT_DTM",
        "bltnStrtDt": date_from, "bltnEndDt": date_to, "collectionName": kind,
        "dcmClCdCtl": ["001_" + type_code], "exclVcbCtl": list(exclude), "icldVcbCtl": list(words),
        "ntstTlawClCdList": list(taxes), "sortField": SORTS[sort],
        "dcsThanRsltClCtl": [], "qstnPrdcOrgnClCtl": [],
    })
    counts = {}
    for top in r.get("top") or []:
        for c in (top.get("categoryMap") or {}).get("SUB_ID_CATEGORY") or []:
            code = c["name"][4:]
            if c["name"].startswith("001_") and code in TYPE_NAMES:
                counts[TYPE_NAMES[code]] = int(c["count"])
    items = []
    for row in r.get("body") or []:
        d = row.get("dcm") or {}
        if not d.get("DOC_ID"):
            continue
        items.append({
            "id": d["DOC_ID"], "종류": TYPE_NAMES[type_code], "문서번호": clean(d.get("NTST_DCM_DSCM_CNTN")),
            "생산일자": fmt_date(d.get("NTST_DCM_RGT_DT")), "세목": clean(d.get("NTST_TLAW_CL_NM")),
            "결과": RESULTS.get(d.get("NTST_DCM_DCS_CL_CD"), ""), "제목": clean(d.get("TTL")),
            "요지": clean(d.get("GIST_CNTN")), "링크": doc_url(d["DOC_ID"], type_code),
        })
    return {"총건수": counts.get(TYPE_NAMES[type_code], 0), "종류별": counts, "목록": items}


def get_doc(doc_id: str) -> dict:
    r = action("ASIQTB002PR01", {"dcmDVO": {"ntstDcmId": doc_id}})
    d = r.get("dcmDVO")
    if not d:
        raise TaxlawError(f"문서를 찾지 못했다: {doc_id}")
    code = d.get("ntstDcmClCd") or ""
    body = "\n".join(filter(None, (html_to_text(h.get("dcmFleByte") or "") for h in r.get("dcmHwpEditorDVOList") or [])))
    out = {
        "id": doc_id, "종류": TYPE_NAMES.get(code, code), "문서번호": clean(d.get("ntstDcmDscmCntn")),
        "생산일자": fmt_date(d.get("ntstDcmRgtDt")), "결과": RESULTS.get(d.get("ntstDcmDcsClCd"), ""),
        "제목": clean(d.get("ntstDcmTtl")), "요지": clean(d.get("ntstDcmGistCntn")),
        "답변내용": html_to_text(d.get("ntstDcmCntn") or ""),
        "관련법령": [clean(x.get("ntstTextNm")) for x in r.get("dcmRltnStttList") or [] if x.get("ntstTextNm")],
        "상세내용": body, "링크": doc_url(doc_id, code),
    }
    if code not in QUESTION:  # 해석례의 심급 목록에는 무관한 문서가 섞여 나온다
        out["심급"] = [f"{clean(x.get('ntstDcmDscmCntn'))} ({fmt_date(x.get('ntstDcmRgtDt'))})"
                     for x in r.get("trilPsagList") or [] if x.get("ntstDcmDscmCntn")]
    if code == "09":
        out["확정"] = {"Y": "완료", "N": "진행중"}.get(d.get("ntstLwsDfntYn"), "[미확인]")
    return out


def find_number(number: str) -> list:
    """문서번호가 정확히 같은 문서만 돌려준다."""
    target, found = norm(number), []
    if target.startswith("조심") or target.startswith("국심"):
        order = ("08",)
    elif target.startswith("사전"):
        order = ("01",)
    elif re.search(r"법원|지원|대법|구합|구단|누|두", target):
        order = ("09",)
    else:
        order = ("02", "01", "03", "04", "07", "08", "09", "05", "06", "10")
    for code in order:
        for item in search([number], code, n=30)["목록"]:
            if norm(item["문서번호"]) == target:
                found.append(item)
        if found:
            break
    return found


def ymd(value: str) -> str:
    v = re.sub(r"\D", "", value)
    try:
        datetime.datetime.strptime(v, "%Y%m%d")
    except ValueError as e:
        raise argparse.ArgumentTypeError("날짜는 YYYY-MM-DD로 적는다") from e
    return v


def print_items(items):
    for i, x in enumerate(items, 1):
        head = " / ".join(filter(None, (x["종류"], x["문서번호"], x["생산일자"], x["세목"], x["결과"])))
        print(f"\n{i}. {x['제목']}\n   {head}\n   id: {x['id']}\n   요지: {x['요지'] or '(없음)'}\n   {x['링크']}")


def print_doc(d, limit):
    print(f"# {d['제목']}")
    for k in ("종류", "문서번호", "생산일자", "결과", "확정"):
        if d.get(k):
            print(f"{k}: {d[k]}")
    if d["관련법령"]:
        print("관련법령: " + ", ".join(dict.fromkeys(d["관련법령"])))
    if d.get("심급"):
        print("심급: " + " → ".join(d["심급"]))
    print("링크: " + d["링크"])
    for k in ("요지", "답변내용", "상세내용"):
        text = d[k]
        if not text:
            continue
        print(f"\n## {k}")
        if k == "상세내용" and limit and len(text) > limit:
            print(text[:limit])
            print(f"\n[주의] 상세내용 {len(text):,}자 중 {limit:,}자만 표시했다. 전부 보려면 --full을 붙인다.")
        else:
            print(text)
    if not d["상세내용"]:
        print("\n[주의] 상세내용이 비어 있다. 링크의 원문 파일을 확인한다.")


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):  # 윈도우 콘솔에서 한글이 깨지지 않게 한다
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="국세법령정보시스템 검색")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="검색어로 찾는다")
    s.add_argument("words", nargs="+", help="검색어(여러 개면 모두 포함)")
    s.add_argument("--type", default="질의회신,사전답변", help="쉼표로 구분: " + ", ".join(TYPES))
    s.add_argument("--tax", default="", help="세목, 쉼표로 구분: " + ", ".join(TAXES))
    s.add_argument("--exclude", action="append", default=[], help="제외할 단어")
    s.add_argument("--sort", choices=SORTS, default="정확도")
    s.add_argument("--from", dest="date_from", type=ymd, help="생산일자 시작 YYYY-MM-DD")
    s.add_argument("--to", dest="date_to", type=ymd, help="생산일자 끝 YYYY-MM-DD")
    s.add_argument("-n", type=int, default=5, help="종류마다 표시할 건수(1~30)")
    s.add_argument("--page", type=int, default=1)
    s.add_argument("--json", action="store_true")
    g = sub.add_parser("get", help="본문을 읽는다")
    g.add_argument("target", help="검색 결과의 id 또는 문서번호")
    g.add_argument("--full", action="store_true", help="상세내용을 자르지 않는다")
    g.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "search":
            types = [t.strip() for t in a.type.split(",") if t.strip()]
            taxes = [t.strip() for t in a.tax.split(",") if t.strip()]
            for name, table in ((types, TYPES), (taxes, TAXES)):
                bad = [x for x in name if x not in table]
                if bad:
                    ap.error(f"모르는 값: {', '.join(bad)}. 쓸 수 있는 값: {', '.join(table)}")
            if not types or not 1 <= a.n <= 30 or a.page < 1:
                ap.error("--type은 1개 이상, -n은 1~30, --page는 1 이상으로 적는다")
            results = {t: search(a.words, TYPES[t], [TAXES[x] for x in taxes], a.sort, a.date_from or "", a.date_to or "",
                                 a.exclude, a.n, a.page) for t in types}
            if a.json:
                print(json.dumps(results, ensure_ascii=False, indent=2))
                return 0
            for t, r in results.items():
                print(f"\n=== {t}: 총 {r['총건수']:,}건 중 {len(r['목록'])}건 표시({a.page}쪽) ===")
                print_items(r["목록"])
            return 0
        doc_id = a.target
        if not re.fullmatch(r"\d{18}", doc_id):
            found = find_number(doc_id)
            if not found:
                print(f"[미확인] 문서번호가 정확히 같은 문서를 찾지 못했다: {doc_id}\n"
                      "없는 번호라는 뜻은 아니다. 표기를 바꾸거나 search로 다시 찾는다.")
                return 1
            if len(found) > 1:
                print("문서번호가 같은 문서가 여러 건이다. id로 다시 조회한다.")
                print_items(found)
                return 1
            doc_id = found[0]["id"]
        d = get_doc(doc_id)
        if a.json:
            print(json.dumps(d, ensure_ascii=False, indent=2))
        else:
            print_doc(d, 0 if a.full else 6000)
        return 0
    except TaxlawError as e:
        print(f"[오류] {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
