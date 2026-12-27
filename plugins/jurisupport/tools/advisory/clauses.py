"""Read-only comparison of a numbered article with a scoped Markdown amendment."""
import re

ARTICLE = r"제\s*\d+\s*조(?:\s*의\s*\d+)?"
TITLE = re.compile(r"^(" + ARTICLE + r")(?=[(（\s]|$)")
GRID = re.compile(r"^\s*현행\s{2,}(개정안|변경안|수정안)\s*$")
MARKER = re.compile(r"^([①-⑳]|제\s*\d+\s*항(?=\s|$))"
                    r"|^(\d+[.)](?!\d)|제\s*\d+\s*호(?=\s|$))"
                    r"|^([가나다라마바사아자차카타파하]\.)")
HEADING = re.compile(r"^\s*#{1,6}\s+")
PAIR = re.compile(r"([가-힣]{2,12})\s*·\s*([가-힣]{2,12})\s+(정산|상환|구상|유보|지급|환급|배송|발송|보증|배상|통지)")
NUMBER_LIST = r"제?\d+(?:(?:·|~|∼|,|～)제?\d+)*"
TARGET = re.compile(r"(" + NUMBER_LIST + r")항(?:(" + NUMBER_LIST + r")호)?")


def _compact(s):
    return re.sub(r"\s", "", s)


def _numbers(value):
    nums = [int(v) for v in re.findall(r"\d+", value)]
    if min(nums) < 1 or max(nums) > 999:
        raise ValueError("조문 번호 범위 확인 필요")
    if re.search("[~∼～]", value):
        if len(nums) != 2 or nums[0] >= nums[1]:
            raise ValueError("조문 범위 확인 필요")
        return range(nums[0], nums[1] + 1)
    return nums


def _scope(title, article):
    matches = list(re.finditer(ARTICLE, title))
    if len(matches) != 1:
        raise ValueError(f"{article} 교체 문안의 대상 조문을 하나씩 분리하세요")
    suffix = _compact(title[matches[0].end():])
    suffix = re.sub(r"^\([^()]*\)", "", suffix)
    suffix = re.sub(r"(?:부분|전체|전부|전면)?(?:교체|대체|개정)(?:문안|안)?$", "", suffix)
    if not suffix:
        if re.search(r"부분\s*(?:교체|대체|개정)", title):
            raise ValueError("부분 교체에는 대상 항·호가 필요합니다")
        return [()]
    scope = []
    while suffix:
        match = TARGET.match(suffix)
        if not match:
            raise ValueError(f"{article} 교체 범위 형식 확인 필요")
        parents, children = match.groups()
        for p in _numbers(parents):
            if p > 20:
                raise ValueError("제20항 이내의 번호만 지원합니다")
            base = (chr(ord("①") + p - 1),)
            scope.extend([base + (str(i) + ".",) for i in _numbers(children)] if children else [base])
        suffix = suffix[match.end():]
        if suffix and not re.match(r"(?:및|·|,)(?=제?\d)", suffix):
            raise ValueError("교체 범위가 불명확합니다")
        suffix = re.sub(r"^(?:및|·|,)", "", suffix)
    if any(b[:len(a)] == a for i, a in enumerate(scope) for j, b in enumerate(scope) if i != j):
        raise ValueError("교체 범위가 겹칩니다")
    return scope


def _article_lines(original, article):
    """Use each page's header for fixed-width PDF text. Keep the original line numbers."""
    rows = original.splitlines()
    grid = any(GRID.fullmatch(s) for s in rows)
    column = None
    found = active = False
    for n, raw in enumerate(rows, 1):
        if grid:
            if raw.startswith("<PARSED TEXT FOR PAGE:"):
                column = None
                continue
            if raw.startswith("<IMAGE FOR PAGE:") or not raw.strip():
                continue
            header = GRID.fullmatch(raw)
            if header:
                column = header.start(1)
                continue
            if column is None:
                if active:
                    raise ValueError(f"{n}행 개정안 열 머리글 누락")
                continue
            if len(raw) > column and not raw[column-1].isspace():
                raise ValueError(f"{n}행 개정안 열 경계 불명확")
            raw = raw[column:]
        line = HEADING.sub("", raw).replace("**", "").strip()
        match = TITLE.match(line)
        if match:
            active = _compact(match[1]) == article
            if active and found:
                raise ValueError(f"{article} 원문 중복")
            found |= active
        if active and line:
            if line.startswith("|"):
                raise ValueError(f"{n}행 표는 원문 열만 분리해 입력하세요")
            yield n, line
    if not found:
        raise ValueError(f"{article} 원문 없음")


def _blocks(opinion):
    heading = None
    quoted = []
    for n, line in enumerate(opinion.splitlines(), 1):
        if HEADING.match(line):
            if heading:
                yield (*heading, quoted)
            clean = HEADING.sub("", line).replace("**", "")
            heading = (n, clean) if re.search(r"교체|대체|개정|공통 문안", clean) else None
            quoted = []
        elif heading and line.lstrip().startswith(">"):
            value = line.lstrip()[1:].replace("**", "").strip()
            if value:
                quoted.append((n, value))
    if heading:
        yield (*heading, quoted)


def _index(lines, parent=()):
    nodes = {}
    key = parent
    for n, line in lines:
        marker = MARKER.match(line)
        # The last syllable of a sentence can wrap onto a new PDF line as "다.".
        wrapped = marker and marker[3] == "다." and nodes and nodes[key][1].endswith(("니", "한", "된", "있"))
        if marker and not wrapped:
            level = marker.lastindex
            label = marker.group()
            if label.startswith("제"):
                number = int(re.search(r"\d+", label).group())
                if not number or (level == 1 and number > 20):
                    raise ValueError(f"{n}행 번호 확인 필요")
                label = chr(ord("①") + number - 1) if level == 1 else f"{number}."
            if level == 2:
                label = label.replace(")", ".")
            if len(key) < level-1:
                raise ValueError(f"{n}행 상위 항·호 누락")
            key = key[:level-1] + (label,)
            if key in nodes:
                raise ValueError(f"{n}행 조문 번호 중복")
            nodes[key] = (n, line[marker.end():].strip())
        elif not nodes:
            nodes[key] = (n, line)
        else:
            pos, previous = nodes[key]
            nodes[key] = (pos, previous + " " + line)
    if any(not value or re.fullmatch(r"\(?현행\s*유지\)?|…+|\.{3,}", value)
           for _, value in nodes.values()):
        raise ValueError("비어 있거나 생략된 조문을 확인하세요")
    return nodes


def _similar(old, new):
    # A shared four-character sequence is evidence of possible relocation, not equivalence.
    old, new = (re.sub("[^가-힣A-Za-z0-9]", "", s) for s in (old, new))
    if len(old) <= 4:
        return bool(old) and old in new
    return any(old[i:i+4] in new for i in range(len(old)-3))


def _role_checks(lines, blocks, issue):
    """Cross-check paired roles in the reasoning against related clauses in the same opinion."""
    for i, text in enumerate(lines, 1):
        if text.lstrip().startswith(">"):
            continue
        for left, right, topic in PAIR.findall(text.replace("**", "")):
            for n, title, quotes in blocks:
                if n <= i or topic not in title or not quotes:
                    continue
                body = " ".join(s for _, s in quotes)
                if (left in body) != (right in body):
                    missing = left if right in body else right
                    issue("role-mismatch", f"본문 {i}행 {left}·{right} {topic}과 대조해 ‘{missing}’ 적용 여부 확인", n)


def check_amendment(original, opinion, article, terms=()):
    """Assess one scope. No files are overwritten and ambiguous assemblies stay unset."""
    article = _compact(article)
    if not re.fullmatch(ARTICLE, article):
        raise ValueError("대상 조문은 제8조 또는 제8조의2 형식으로 입력하세요")
    blocks = list(_blocks(opinion))
    choices = [(n, title, q) for n, title, q in blocks
               if article in [_compact(x) for x in re.findall(ARTICLE, title)]]
    if len(choices) != 1 or not choices[0][2]:
        raise ValueError(f"{article}의 교체 제목 한 개와 인용문이 필요합니다")
    heading, title, quotes = choices[0]
    scope = _scope(title, article)
    source = list(_article_lines(original, article))
    if len(source) == 1 and re.fullmatch(ARTICLE + r"\s*(?:\([^()]*\))?", source[0][1]):
        raise ValueError("원문에 조문 제목만 있습니다")
    before = _index(source)
    if any(k not in before for k in scope):
        raise ValueError(f"{article} 원문과 교체 항·호의 번호가 다릅니다")
    for idx, (n, value) in enumerate(quotes):
        anchor = TITLE.match(value)
        if anchor and (idx or scope != [()] or _compact(anchor[1]) != article):
            raise ValueError(f"{n}행 교체 범위 밖의 조문 제목입니다")
    if scope == [()] and not TITLE.match(quotes[0][1]):
        # Retain only the label, never the original operative text on that line.
        label = re.match(ARTICLE + r"(?:\s*\([^()]*\))?", source[0][1]).group()
        quotes = [(heading, label), *quotes]
    if len(scope) > 1 and not MARKER.match(quotes[0][1]):
        replacement = {}
    else:
        starts = bool(MARKER.match(quotes[0][1]))
        parent = scope[0][:-1] if starts else scope[0]
        replacement = _index(quotes, parent)
        if scope != [()] and any(k not in replacement for k in scope):
            raise ValueError(f"{heading}행 교체할 항·호 번호가 누락됐습니다")
        if any(not any(k[:len(s)] == s for s in scope) for k in replacement):
            raise ValueError(f"{heading}행 지정 범위 밖의 문안이 있습니다")
    issues = []

    def issue(rule, action, line, source="amendment"):
        issues.append(dict(rule=rule, action=action, line=line, source=source))

    def name(key):
        return " ".join((article,) + key)

    def render(nodes):
        return "\n".join(((k[-1] + " ") if k else "") + text for k, (_, text) in nodes.items())

    if not replacement:
        issue("ambiguous", "여러 항의 교체 문단에 번호가 없어 항별 경계를 확정할 수 없습니다", heading)
    changed = " ".join(s for _, s in quotes)
    preserved, after = [], {}
    for k, (n, text) in before.items():
        target = next((s for s in scope if k[:len(s)] == s), None)
        if target is None:
            preserved.append(name(k))
            after[k] = before[k]
            continue
        if k == target:
            after.update((j, row) for j, row in replacement.items() if j[:len(k)] == k)
        if k in replacement:
            row, value = replacement[k]
            if len(k) >= 2 and not _similar(text, value):
                issue("changed-content", f"{name(k)} 번호는 같으나 대응 문구 미확인, 원문 {n}행 대조", row)
        else:
            row, value = heading, changed
            if replacement or k != target:
                if _similar(text, value):
                    issue("lost-number", f"{name(k)} 번호 소실, 관련 문구의 이전 여부 확인", n, "original")
                else:
                    issue("missing-clause", f"{name(k)} 번호와 대응 문구 미확인, 복원 또는 삭제 근거 확인", n, "original")
        for marker in ("다만", "예외로", "제외한다"):
            if text.count(marker) > value.count(marker):
                issue("lost-exception", f"{name(k)} ‘{marker}’ 단서 보존 확인 (원문 {n}행)", row)
        for term in sorted(set(terms)):
            if term in text and term not in value:
                issue("lost-term", f"{name(k)} ‘{term}’ 역할 보존 확인 (원문 {n}행)", row)
    _role_checks(opinion.splitlines(), blocks, issue)
    return dict(article=article, scope=[name(k) for k in scope], before=render(before),
                after=render(after) if replacement else None, preserved=preserved, issues=issues)
