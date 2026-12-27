"""Offline advisory preflight. A clean scan is not an approval or a legal opinion."""
import argparse
import hashlib
import html
import json
import re
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_opinion import PRIVATE  # noqa: E402
from authority_check import check_sources  # noqa: E402
from clauses import check_amendment  # noqa: E402

MODES = ("OPINION", "TERMS", "CONTRACT", "COMPLIANCE")
TOPICS = {
    "sanction": (2, r"별표\s*3|과태료"),
    "decision": (2, r"의결|처분서"),
    "before-shipping": (4, r"(?:배송|발송|출고)\s*전.{0,40}(취소|철회)"),
    "escrow": (4, r"에스크로|결제대금\s*예치"),
    "minor": (4, "미성년"),
    "p2p": (4, r"개인\s*간|제?20조의4"),
    "copyright": (4, r"저작권법\s*제?102조|복제.{0,10}전송"),
    "tax-id": (4, r"국세기본법\s*시행령.{0,10}68조"),
    "voucher": (4, r"상품권.{0,15}표준약관"),
}
TONE = r"—|폭탄|폭발물|100\s*%\s*(차단|보장|안전)|행정처분\s*직행|지난\s*초안.{0,15}(오류|실수)"
DANGER = (
    r"(?:이의\s*제기|민원|항의)(?:·민원)?\s*(?:건|고객|소비자).{0,24}?(?:예외|선제)\s*환불"
    r"|(?:항의|이의|민원|불만).{0,15}(?:만|한해|한하여).{0,12}(?:환불|취소)"
    r"|(?:환불|취소).{0,15}항의.{0,10}만"
)
PROHIBIT = (
    r"폐기(?:를)?\s*권고|폐기(?:한다|합니다)"
    r"|금지|삭제|배제|권고하지|하지\s*(?:말|않)|채택하지|위법.{0,8}(?:사례|예시)"
)
# Public notices often wrap across lines. Never join unrelated sentences.
SURFACE = (
    r"전자상거래법[^.!?。]{0,54}?적용되지\s*않습니다"
    r"|(?:판매\s*기간\s*종료|모집\s*마감)\s*(?:이후|후)(?:에는|는)?"
    r"[^.!?。]{0,25}?취소[^.!?。]{0,15}?불가(?:능)?"
    r"|전(?:자)?상(?:거래)?법\s*(?:미적용|적용\s*제외)"
    r"|마감\s*(?:이후|후)\s*(?:취소|환불)\s*불가(?:능)?"
)
NUMBER = r"제\s*\d{4}[-\s][가-힣]+[-\s]\d+\s*호?"


class Lines(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = {}
        self.ignore = False

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "li", "div", "td", "br", "section", "h1", "h2", "h3"):
            n = self.getpos()[0]
            self.lines[n] = self.lines.get(n, "") + "\n"
        if tag in ("script", "style"):
            self.ignore = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.ignore = False

    def handle_data(self, data):
        if not self.ignore:
            for n, line in enumerate(data.splitlines(), self.getpos()[0]):
                self.lines[n] = self.lines.get(n, "") + line


def visible(path, raw):
    if path.suffix.lower() in (".htm", ".html"):
        parser = Lines()
        parser.feed(raw)
        parser.close()
        return parser.lines
    return dict(enumerate(raw.splitlines(), 1))


def clauses(text):
    """Index numbered nodes with parent context. Reject ambiguous plain text."""
    key, nodes = ["", "", "", ""], {}
    for n, line in enumerate(text.splitlines(), 1):
        line = re.sub(r"^\s*(?:#+|\*+|[-+])?\s*", "", line)
        if not line:
            continue
        match = re.match(r"(제\s*\d+\s*조(?:의\d+)?)|([①-⑳]|제\s*\d+\s*항)|(\d+[.)]|제\s*\d+\s*호)|([가-하]\.)", line)
        if match:
            level = match.lastindex - 1
            key[level:] = [re.sub(r"\s", "", match.group())] + [""] * (3-level)
            node = " ".join(filter(None, key))
            if node in nodes:
                raise ValueError(f"{n}행 번호 중복 {node}")
            nodes[node] = (n, line)
        elif nodes:
            pos, prev = nodes[node]
            nodes[node] = (pos, prev + "\n" + line)
    if not nodes:
        raise ValueError("조문 번호 인식 불가")
    return nodes


def audit(args):
    issues, alerts, surfaces = [], [], []
    doc = args.document
    digest = hashlib.sha256()

    def read_bytes(path):
        data = path.read_bytes()
        digest.update(len(data).to_bytes(8, "big") + data)
        return data

    def read(path):
        return read_bytes(path).decode("utf-8-sig")

    def flag(gate, rule, message, n=1, path=doc, severity="REVISE"):
        issues.append(dict(gate=f"G{gate}", rule=rule, file=path.name, line=n,
                           severity=severity, action=message))

    raw = read(doc)
    lines = visible(doc, raw)
    body = "\n".join(lines.values())
    if not body.strip():
        raise ValueError("본문 없음")
    for n, line in lines.items():
        # A rejection in one option must not suppress another table cell.
        for sentence in re.split(r"[\n|。!?]|(?<=다)\.", line):
            if re.search(DANGER, sentence) and not re.search(PROHIBIT, sentence):
                if sentence.strip().startswith(">") or re.search("인용|현행 문구", sentence):
                    flag(1, "quoted-practice", "인용 경위와 실제 권고를 구분해 확인", n)
                else:
                    flag(1, "selective-refund", "선별 환불 권고 삭제 후 거래별 기준 재설계", n, severity="REDESIGN")
        if re.search(TONE, line):
            flag(6, "tone", "단정·비유·긴 대시를 근거와 실행 문장으로 교체", n)
    for n, line in enumerate(raw.splitlines(), 1):
        decoded = html.unescape(line)
        if PRIVATE.search(decoded):
            flag(6, "internal", "내부 자료를 뺀 정적 전달본을 다시 생성", n)
        if doc.suffix.lower() in (".html", ".htm"):
            if re.search(r"<\s*(?:script|iframe|object|embed|template)\b|\son\w+\s*=|javascript:|<!--|\shidden\b", decoded, re.I):
                flag(6, "active-content", "스크립트·숨김 데이터·주석 제거", n)
            for value, unit in re.findall(r"font-size\s*[:=]\s*['\"]?([\d.]+)(pt|px)", line, re.I):
                if float(value) * (0.75 if unit.lower() == "px" else 1) < 12:
                    flag(6, "small-type", "보조 글자도 인쇄 12pt 이상 유지", n)
    for topic in args.topic:
        gate, pattern = TOPICS[topic]
        if not re.search(pattern, body):
            flag(gate, "missing-" + topic, "관련 근거·운영 사실 확인 또는 비해당 사유 기록")
    if args.evidence:
        # Use a reviewer-selected proof and date. Do not infer legal applicability.
        evidence = json.loads(read(args.evidence))
        if not isinstance(evidence, list) or not evidence:
            raise ValueError("근거 배열 누락")
        for item in evidence:
            start = date.fromisoformat(item["effectiveFrom"])
            when = date.fromisoformat(item["appliesOn"])
            end = date.fromisoformat(item["effectiveUntil"]) if item.get("effectiveUntil") else None
            n = item["line"]
            if type(n) is not int or n not in lines or not item["source"].strip():
                raise ValueError("근거 출처·본문 행 확인 필요")
            if item["state"] != "verified" or when < start or (end and when >= end):
                flag(2, "invalid-source", "원문 또는 적용 시점 재검증", n)
            expected = item["expected"]
            # A quoted 500만 원 must not match the tail of 1,500만 원.
            boundary = r"(?<![\d,])" if expected[:1].isdigit() else ""
            if not expected.strip() or not re.search(boundary + re.escape(expected), lines[n]):
                flag(2, "source-mismatch", "인용값과 원문 확인값 대조: " + item["source"], n)
    details = {}
    if args.authorities:
        day = date.fromisoformat(args.as_of)
        details["authorityCheck"] = check_sources(
            args.authorities, day, args.topic, lines, read_bytes,
            lambda rule, action, line: flag(2, rule, action, line))
    if args.clause and args.original:
        amendment = args.replacement or doc
        try:
            result = check_amendment(read(args.original), read(amendment) if args.replacement else raw,
                                     args.clause, args.term)
        except ValueError as error:
            flag(3, "ambiguous", str(error) + " 원문 대조 필요", path=amendment)
        else:
            details["clauseCheck"] = result
            for finding in result["issues"]:
                path = args.original if finding["source"] == "original" else amendment
                flag(3, finding["rule"], finding["action"], finding["line"], path)
    elif args.original:
        replacement = args.replacement or doc
        revised = read(replacement) if args.replacement else raw
        try:
            before, after = clauses(read(args.original)), clauses(revised)
        except ValueError as error:
            flag(3, "ambiguous", str(error) + " 원문 대조 필요", path=args.original)
        else:
            for key, (n, text) in before.items():
                if key not in after:
                    flag(3, "missing-clause", key + " 복원 또는 명시적 삭제 근거 확인", n, args.original)
                else:
                    for marker in ("다만", "예외로", "제외한다", *args.term):
                        if marker in text and marker not in after[key][1]:
                            flag(3, "lost-text", f"{key}의 '{marker}' 보존 확인", after[key][0], replacement)
    elif args.mode == "TERMS" or args.replacement or args.term:
        flag(3, "no-original", "원문과 변경 후 전체 조문을 대조할 수 없음")
    for path in args.surface:
        content = visible(path, read(path))
        item = {"file": path.name, "numbers": [], "matches": []}
        observed = "\n".join(content.get(i, "").replace("\n", " ")
                             for i in range(1, max(content, default=0) + 1))
        item["numbers"] = [x.strip() for x in re.findall(NUMBER, observed)]
        for match in re.finditer(SURFACE, observed):
            n = observed.count("\n", 0, match.start()) + 1
            item["matches"].append({"line": n, "quote": match.group()})
        if not "".join(content.values()).strip():
            flag(5, "surface-empty", "실사 미확인, 렌더링된 화면 필요", path=path)
        if item["matches"]:
            alerts.append({"code": "URGENT_ACTION", "file": path.name, "evidence": item["matches"],
                           "action": "공개 여부와 적용 범위를 즉시 확인하고 시정안 검토"})
        surfaces.append(item)
    digest.update(json.dumps([args.mode, args.topic, args.term, bool(args.original),
                              bool(args.replacement), len(args.surface), bool(args.evidence),
                              args.clause, args.as_of, details.get("authorityCheck", {}).get("sources")],
                             sort_keys=True).encode())
    fingerprint = digest.hexdigest()
    gates = {f"G{i}": {"status": "UNKNOWN", "reason": ""} for i in range(1, 8)}
    reviewer = as_of = None
    if args.review:
        review = json.loads(args.review.read_text(encoding="utf-8-sig"))
        if review.get("fingerprint") != fingerprint or set(review["gates"]) != set(gates):
            raise ValueError("검토 대상 변경 또는 게이트 누락, 재검토 필요")
        date.fromisoformat(review["asOf"])
        if args.as_of and args.as_of != review["asOf"]:
            raise ValueError("원문 조회 기준일과 검토 기록 기준일 불일치")
        reviewer, as_of = review["reviewer"], review["asOf"]
        if not reviewer.strip():
            raise ValueError("검토자 누락")
        gates = review["gates"]
        for name, row in gates.items():
            if (set(row) - {"status", "reason", "action", "structural"} or
                    type(row.get("structural", False)) is not bool or
                    ("action" in row and not row["action"].strip())):
                raise ValueError(name + " 검토 항목 형식 확인 필요")
            if row["status"] not in ("PASS", "FAIL", "UNKNOWN", "NA") or not row["reason"].strip():
                raise ValueError(name + " 상태·근거 확인 필요")
            if row["status"] == "NA" and name in ("G1", "G2", "G6", "G7"):
                raise ValueError(name + " 필수 검토")
            if row["status"] == "FAIL" and not row.get("action", "").strip():
                raise ValueError(name + " 보완 과제 필요")
        if review.get("urgent"):
            if not isinstance(review["urgent"], str) or not review["urgent"].strip():
                raise ValueError("긴급조치의 근거와 대응 필요")
            alerts.append({"code": "URGENT_ACTION", "action": review["urgent"]})
    # Preserve one coherent summary per gate. The complete trace stays in issues.
    flagged = set()
    for issue in issues:
        row = gates[issue["gate"]]
        unknown = issue["rule"] in ("no-original", "ambiguous", "surface-empty", "invalid-source", "unparsed-authority")
        if row["status"] == "FAIL" or (issue["gate"] in flagged and unknown):
            continue
        row["status"] = "UNKNOWN" if unknown else "FAIL"
        row["reason"] = issue["rule"]
        row["action"] = issue["action"]
        flagged.add(issue["gate"])
    redesign = any(i["severity"] == "REDESIGN" for i in issues) or any(
        r["status"] == "FAIL" and r.get("structural") is True for r in gates.values())
    incomplete = issues or any(r["status"] in ("UNKNOWN", "FAIL") for r in gates.values())
    return dict(alerts=alerts, verdict="REDESIGN" if redesign else "REVISE" if incomplete else "SEND",
                mode=args.mode, fingerprint=fingerprint, reviewer=reviewer, asOf=as_of,
                issues=issues, surfaces=surfaces, gates=gates, **details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", type=Path)
    parser.add_argument("--mode", choices=MODES, default="OPINION")
    parser.add_argument("--original", type=Path)
    parser.add_argument("--replacement", type=Path)
    parser.add_argument("--term", action="append", default=[])
    parser.add_argument("--topic", action="append", choices=TOPICS, default=[])
    parser.add_argument("--surface", type=Path, action="append", default=[])
    parser.add_argument("--review", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--authorities", type=Path, help="기준일별 공식 원문 보관 폴더")
    parser.add_argument("--as-of", help="적용 기준일 YYYY-MM-DD")
    parser.add_argument("--clause", help="의견서의 교체 범위와 대조할 조문 (예: 제3조)")
    args = parser.parse_args()
    if bool(args.authorities) != bool(args.as_of):
        parser.error("--authorities와 --as-of를 함께 지정하세요.")
    if args.clause and not args.original:
        parser.error("--clause에 대조할 --original이 필요합니다.")
    try:
        report = audit(args)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["issues"] or report["alerts"] or (args.review and report["verdict"] != "SEND") else 0


if __name__ == "__main__":
    sys.exit(main())
