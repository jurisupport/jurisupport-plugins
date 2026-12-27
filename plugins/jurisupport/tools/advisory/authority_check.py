"""Read dated Korean-law exports and original FTC terms locally, never send the draft."""
from datetime import date, datetime
import io
import re
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

EC = "전자상거래 등에서의 소비자보호에 관한 법률"
DATE = r"(\d{4})[./-]\s*(\d{1,2})[./-]\s*(\d{1,2})"
MONEY = re.compile(r"(?<![\d,.])(\d{1,3}(?:,\d{3})+|\d+)\s*(천만|백만|십만|만|천|억)?\s*원")
UNITS = {None: 1, "천": 1000, "만": 10000, "십만": 100000, "백만": 1000000,
         "천만": 10000000, "억": 100000000}
# Topic, statutory text heading, identifying provision in the original, citation in the opinion.
PROVISIONS = {
    "before-shipping": ("009318", EC, "제17조", r"공급.*?7일", r"(?:제|§)17조?제?1항"),
    "escrow": ("009318", EC, "제24조", r"②통신판매업자는.*?결제대금예치", r"(?:제|§)24조?(?:제2항|②)"),
    "minor": ("009318", EC, "제13조", r"③통신판매업자는미성년자", r"(?:제|§)13조?(?:제(?:2·)?3항|③)"),
    "p2p": ("009318", EC, "제20조의4", r"개인판매자.*?신원정보", r"(?:제|§)20조?의4(?!\d)"),
    "copyright": ("000798", "저작권법", "제102조", r"나\.온라인서비스제공자가침해행위를통제할권한과능력.*?직접적인금전적이익",
                  r"저작권법(?:제|§)?102조?(?:제1항|①)(?:제3호|3)나(?:목)?"),
    "tax-id": ("002884", "국세기본법 시행령", "제68조", r"③세법에따른원천징수의무자.*?불가피한경우",
               r"국세기본법시행령(?:제|§)?68조?(?:제3항|③)"),
}


def compact(text):
    return re.sub(r"[\s*]", "", text)


def amount(match):
    return int(match[1].replace(",", "")) * UNITS[match[2]]


def dated(match):
    return date(*map(int, match.groups()))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse_annex(raw, day):
    target = re.search("기준일 " + DATE, raw)
    effective = re.search(r"\[시행 " + DATE, raw)
    revision = re.search(r"\[별표\s*3\]\s*<개정\s*" + DATE, raw)
    require(target and dated(target) == day and effective and dated(effective) <= day
            and revision and dated(revision) <= day and EC + " 시행령" in raw,
            "별표 3의 법령명·조회 기준일·시행일·개정일 불일치")
    require(re.search(r"단위\s*:\s*만\s*원", raw) and
            re.search(r"1차.*?2차.*?3차", raw, re.S), "별표 단위 또는 차수 확인 필요")
    rows = {}
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", raw, re.I | re.S):
        cells = [compact(re.sub("<[^>]*>", "", c)) for c in
                 re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.I | re.S)]
        if len(cells) < 5:
            continue
        ref = cells[-4].removeprefix("법")
        if not ref.startswith("제45조"):
            continue
        if ref in rows:  # some rows have different rates per party type
            rows[ref] = None
            continue
        require(all(re.fullmatch(r"\d+|\d{1,3}(?:,\d{3})+", c) for c in cells[-3:]),
                "별표 금액 형식 확인 필요")
        rows[ref] = (cells[0], [int(c.replace(",", "")) * 10000 for c in cells[-3:]])
    require(rows, "별표 행 없음")
    return rows, dated(revision)


def compare_rates(raw, day, lines, issue):
    rows, revision = parse_annex(raw, day)
    matched, listed = [], set()
    target = next((key for key, row in rows.items() if row and
                   "제21조제1항제1호" in row[0]), None)
    require(target, "청약철회 방해 근거 행 미확인")
    for n, text in lines.items():
        line = compact(text)
        rev = re.search(r"별표3[,()]?" + DATE + r"\.?개정", line)
        if rev and dated(rev) != revision:
            issue("annex-revision", "별표 3 개정일 대조 " + revision.isoformat(), n)
        # Ignore other statutes and never conflate a previous disposition with a rate schedule.
        if "|" not in line or "제45조" not in line:
            continue
        cells = line.strip("|").split("|")
        if len(cells) < 5 or "제45조" not in cells[-4]:
            issue("unparsed-authority", "제45조 표의 법조문·3개 차수 열을 구분해 확인", n)
            continue
        ref = re.search(r"제45조제\d+항(?:제\d+호(?:의\d+)?)?", cells[-4])
        key = ref[0] if ref else ""
        row = rows.get(key)
        if row is None and key and key.endswith("항"):
            # A grouped paragraph is usable only if *all* its entries carry identical amounts.
            group = [v for k, v in rows.items() if k.startswith(key + "제")]
            if group and all(v and v[1] == group[0][1] for v in group):
                row = ("같은 항의 동일 금액 묶음", group[0][1])
        if not row:
            issue("unparsed-authority", "별표의 적용 행과 행위자 구분을 확인", n)
            continue
        listed.add(key)
        provisions = re.findall(r"제\d+조(?:의\d+)?제\d+항", cells[-4].split("제45조")[0])
        if (("청약철회방해" in line and key != target) or
                (key == target and "제21조제1항" not in provisions) or
                (provisions and not any(p in row[0] for p in provisions))):
            issue("annex-reference", f"{key}의 대상 행위와 근거 조문 대조", n)
        for level, (cell, expected) in enumerate(zip(cells[-3:], row[1]), 1):
            value = MONEY.fullmatch(cell)
            if not value or amount(value) != expected:
                issue("annex-amount", f"별표 3 {key} {level}차 기준 {expected:,}원과 대조", n)
        matched.append(dict(line=n, basis=key, won=row[1]))
    if target not in listed:
        values = " / ".join(f"{v:,}원" for v in rows[target][1])
        issue("missing-rate-schedule", f"청약철회 방해 {target}의 차수별 기준표 확인 필요 ({values})", 1)
    return dict(revision=revision.isoformat(), rows=matched)


def compare_decision(raw, day, lines, issue):
    case = re.search(r"사건번호:\s*(\d{4}[가-힣]+\d+)", raw)
    decision = re.search(r"결정일자:\s*" + DATE, raw)
    require(case and decision and dated(decision) <= day, "의결 사건번호·결정일 확인 필요")
    # Only support orders whose operative part and reasons establish this attribution.
    order, sep, reasons = raw.partition("결정요지:")
    total = re.search(r"과태료\s*금액\s*:\s*" + MONEY.pattern, order)
    split = re.search(MONEY.pattern + r"씩,\s*총\s*" + MONEY.pattern, reasons)
    require(sep and total and split and "위약금" in order and "구매후기" in order and
            "청약철회" in order and re.search(r"위\s*2\.\s*나\..{0,12}및\s*2\.\s*다\..{0,60}각각", reasons)
            and re.search(r"2\.\s*가\..{0,120}금지명령", reasons),
            "의결서의 행위별 제재 근거를 분리할 수 없음")
    each, combined = [amount(m) for m in MONEY.finditer(split[0])]
    require(each * 2 == combined == amount(total), "주문 총액과 이유의 행위별 과태료 불일치")
    mentions = []
    name = re.search(r"㈜([가-힣A-Za-z0-9]+)의\s", raw[:180])
    for n, text in lines.items():
        s = compact(text)
        if case[1] not in s and not (name and name[1] in s):
            continue
        # Historical and current amounts sometimes occur on the same line.
        passage = re.split(r"(?:당시1차|현행별표|현재기준)", s)[0]
        if "과태료" not in passage or not MONEY.search(passage):
            continue
        mentions.append(n)
        values = list(MONEY.finditer(passage))
        def matches_value(label, expected):
            return any(amount(m) == expected and re.search(label, passage[max(0, m.start()-28):m.start()])
                       for m in values)

        if (not matches_value("총|합계", combined) or sum(amount(m) == each for m in values) < 2
                or not matches_value("후기", each) or not matches_value("철회|취소", each)
                or not re.search(r"위약금.{0,24}금지명령", passage)):
            issue("decision-allocation",
                  f"{case[1]} 후기 처리와 철회 방해 각 {each:,}원, 합계 {combined:,}원. 위약금 청구 금지명령과 구분", n)
    if not mentions:
        issue("missing-decision-amount", f"{case[1]} 처분액과 부과 대상 확인 필요", 1)
    return dict(caseNumber=case[1], date=dated(decision).isoformat(), amountEach=each,
                total=combined, lines=mentions)


def voucher_text(data):
    # Read only the content XML, never extract attachments or execute embedded code.
    with ZipFile(io.BytesIO(data)) as z:
        sections = [x for x in z.infolist() if re.fullmatch(r"Contents/section\d+\.xml", x.filename)]
        require(sections and sum(x.file_size for x in sections) <= 8_000_000, "상품권 HWPX 본문 확인 필요")
        return "\n".join("".join(ET.fromstring(z.read(x)).itertext()) for x in sections)


def compare_voucher(raw, day, lines, issue):
    s = compact(raw)
    rev = re.search(r"표준약관제10073호\(" + DATE + r"\.?개정", s)
    notice = re.search(r"도래하기(\d+)일전통지를포함하여(\d+)회이상", s)
    rates = re.search(r"(\d+)만원이하의상품권의경우(\d+)%.*?만원초과의상품권의경우(\d+)%.*?적립금환불의경우(\d+)%", s)
    require(rev and dated(rev) <= day and notice and rates and "신유형상품권" in s
            and "적립금반환은고객이요구하는경우" in s, "표준약관 판본·제5조·제7조 확인 필요")
    version = dated(rev)
    citations = []
    for n, text in lines.items():
        line = compact(text)
        if re.search(r"신유형상품권[」]?표준약관|상품권표준약관", line):
            mention = re.search(r"표준약관.{0,16}?" + DATE + r"\.?개정", line)
            if mention:
                citations.append(n)
                if dated(mention) != version:
                    issue("voucher-version", f"공정위 제10073호 개정일 {version}과 대조", n)
        if not re.search("상품권|기프티콘|만료|유효기간|적립금", line):
            continue
        timing = re.search(r"(?:만료|도래하기)(\d+)일전(.{0,10}?)(\d+)회", line)
        if timing and ("포함" not in timing[2] or timing[1] != notice[1] or timing[3] != notice[2]):
            issue("voucher-notice", f"제5조⑤ 만료 {notice[1]}일 전 통지를 포함해 {notice[2]}회 이상. 전자형 예외 확인", n)
        for idx, op in ((2, "이하"), (3, "초과")):
            rate = re.search(r"(\d+)만원" + op + r"(?:잔액의)?(\d+)%", line)
            if rate and (rate[1] != rates[1] or rate[2] != rates[idx]):
                issue("voucher-rate", f"제5조⑤ {rates[1]}만 원 {op} {rates[idx]}% 기준 대조", n)
        point = re.search(r"적립금(?:으로)?(?:요구시|요청시)?(\d+)%", line)
        if point and (point[1] != rates[4] or "요구" not in line or not re.search("제도|운영", line)):
            issue("voucher-points", f"제7조⑤ 적립금 {rates[4]}%의 제도 운영 및 고객 요구 조건 확인", n)
    if not citations:
        issue("missing-voucher-version", f"공정위 표준약관 제10073호 개정판({version})과 적용 범위를 명시", 1)
    return dict(revision=version.isoformat(), lines=citations, noticeDays=int(notice[1]),
                notices=int(notice[2]), percentages=list(map(int, rates.groups()[1:])))



def verify_article(raw, day, title, article, pattern):
    # An efYd history request may report today's retrieval date on a different line.
    requested = re.search(r"efYd=(\d{8})", raw) or re.search(r"조회기준일\s*(\d{8})", raw)
    effective = re.search(r"^시행일:\s*(\d{8})", raw, re.M)
    require(requested and requested[1] == day.strftime("%Y%m%d") and effective and
            datetime.strptime(effective[1], "%Y%m%d").date() <= day, "조회 기준일·시행일 불일치")
    require(re.search("^법령명: *" + re.escape(title) + " *$", raw, re.M)
            and re.search("^" + article + r"(?:\s|\()", raw, re.M)
            and re.search(pattern, compact(raw)), f"{title} {article} 내용 확인 필요")
    return effective[1]


def check_sources(folder, day, topics, lines, read_bytes, issue):
    stamp = day.strftime("%Y%m%d")
    result = {"asOf": day.isoformat(), "sources": [], "provisions": []}
    selected = set(topics)
    require(selected, "--authorities에는 적용할 --topic이 필요합니다")

    def load(file, parse):
        try:
            path = folder / file
            require(not path.is_symlink() and path.is_file(), "원문 파일 없음 또는 링크")
            data = read_bytes(path)
            source = voucher_text(data) if file.endswith(".hwpx") else data.decode("utf-8-sig")
            value = parse(source)
            result["sources"].append({"file": file, "status": "parsed"})
            return value
        except (OSError, ValueError, ET.ParseError, BadZipFile, RuntimeError, NotImplementedError) as e:
            result["sources"].append({"file": file, "status": "unverified"})
            issue("unparsed-authority", f"{file} 원문 재조회 필요 ({e})", 1)
            return None

    def article(law_id, title, jo, pattern):
        return load(f"law-{stamp}-{law_id}-{jo}.txt",
                    lambda raw: verify_article(raw, day, title, jo, pattern))

    for topic, (law_id, title, jo, pattern, cite) in PROVISIONS.items():
        if topic not in selected:
            continue
        effect = article(law_id, title, jo, pattern)
        if not effect:
            continue
        hits = [n for n, text in lines.items() if re.search(cite, compact(text))]
        result["provisions"].append(dict(topic=topic, law=title, article=jo, effective=effect, lines=hits))
        if not hits:
            detail = {"copyright": "제1항 제3호 나목", "tax-id": "제3항", "escrow": "제2항",
                      "minor": "제3항", "before-shipping": "제1항"}.get(topic, "")
            issue("missing-citation-" + topic, f"{title} {jo} {detail} 근거 및 적용 여부 확인", 1)
    if "before-shipping" in selected:
        if article("009318", EC, "제18조", "반환에필요한비용"):
            for n, text in lines.items():
                if re.search(r"왕복(?:반환)?배송비", compact(text)) and not re.search(
                        "중복|구분|오류|철회권을제한하지|단정하지|단정할수없|일률청구하면.{0,12}위반", compact(text)):
                    issue("return-cost", "제18조 제9항의 반환 비용과 최초 배송비 약정·기지급액을 구분", n)
    if "sanction" in selected:
        article("009318", EC, "제21조", r"청약철회.*?방해")
        article("009318", EC, "제45조", r"과태료.*?제21조제1항제1호")
        article("009338", EC + " 시행령", "부칙", "시행한다")
        result["schedule"] = load(f"annex-{stamp}.txt", lambda raw: compare_rates(raw, day, lines, issue))
    if "decision" in selected:
        files = sorted(p.name for p in folder.glob("decision-*.txt"))
        if not files:
            issue("unparsed-authority", "대조할 공정위 의결서 전문을 확보하세요.", 1)
        result["decisions"] = [load(f, lambda raw: compare_decision(raw, day, lines, issue)) for f in files]
    if "voucher" in selected:
        result["standardTerms"] = load("voucher-10073.hwpx", lambda raw: compare_voucher(raw, day, lines, issue))
    return result
