"""Rebuild a legacy JuriSupport .page report from a reviewed, source-bound layout."""
import argparse
from datetime import date
import hashlib
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from string import Template
import sys
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_opinion import ASSETS, KINDS, PRIVATE, REVIEW_STYLE, diagram, fingerprint, require  # noqa: E402

VOID = set("area base br col embed hr img input link meta param source track wbr".split())
TAGS = set("div span b strong em code p h1 h2 h3 h4 ol ul li br table tr th td svg text".split())
CLASSES = set("""page doc-header doc-kicker meta-grid meta-full note warn warn-title compact
    badge b-red b-yel b-grn diagram-card diagram-title diagram-tag diagram-cap clause-box
    clause-title clause-note sign-box sign-firm""".split())
OMIT = {"script", "template", "style", "noscript", "metadata", "defs"}
# Only these harmless legacy styles are recognized. None are sent to the output.
STYLE = re.compile(r"(?:width:\s*[0-9.]+%|white-space:\s*nowrap|margin(?:-top)?:\s*\d+(?:px)?|text-align:\s*left)", re.I)


class Reader(HTMLParser):
    """Parse offline. Never execute browser code, fetch resources or reuse source markup."""

    def __init__(self):
        super().__init__()
        self.builder = ET.TreeBuilder()
        self.builder.start("root", {})
        self.stack = []

    def handle_starttag(self, tag, attrs):
        require(len(attrs) == len(dict(attrs)), "중복 HTML 속성")
        require(len(self.stack) < 80, "과도한 HTML 중첩")
        self.builder.start(tag, {k: v or "" for k, v in attrs})
        if tag in VOID:
            self.builder.end(tag)
        else:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag not in VOID:
            require(self.stack and self.stack.pop() == tag, "HTML 닫는 태그 불일치")
            self.builder.end(tag)

    def handle_data(self, data):
        self.builder.data(data)

    def load(self, raw):
        self.feed(raw.decode("utf-8-sig"))
        self.close()
        require(not self.stack, "닫지 않은 HTML 요소")
        self.builder.end("root")
        root = self.builder.close()
        for style in root.iter("style"):
            # Only the known private controls may be hidden by the source stylesheet.
            css = re.sub(r"/\*.*?\*/", "", style.text or "", flags=re.S)
            for selector, rules in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
                if re.search(r"display\s*:\s*none|visibility\s*:|opacity\s*:|clip-path\s*:|font-size\s*:\s*0\b", rules, re.I):
                    require(selector.strip() in {"body.client-mode .conflict-block", ".toolbar"},
                            "출처 CSS의 숨김 표시를 확인하세요.")
        pages = [e for e in root.iter("div") if e.get("class") == "page"]
        require(len(pages) == 1 and pages[0] in root.findall(".//body/div"), "본문 .page가 필요합니다.")
        return pages[0]


def plain(node):
    """Keep text order and table boundaries when projecting to plain text."""
    if node.tag == "tr":
        return "  |  ".join(" ".join(plain(cell).split()) for cell in node if classify(cell) != "drop")
    output = [node.text or ""]
    for i, child in enumerate(node, 1):
        if classify(child) != "drop":
            if node.tag == "ol":
                output.append(f"{i}. ")
            output.append(plain(child))
        if child.tag not in {"span", "b", "strong", "em", "code"}:
            output.append("\n")
        output.append(child.tail or "")
    return "".join(output)


def classify(node):
    attrs = node.attrib
    names = set(attrs.get("class", "").split())
    if node.tag in OMIT or "hidden" in attrs or attrs.get("aria-hidden", "").lower() == "true":
        return "drop"
    if "toolbar" in names or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", attrs.get("style", ""), re.I):
        return "drop"
    if names & {"conflict-block", "internal"} or {"data-internal", "data-private"} & attrs.keys():
        return "private"
    return "public"


def project(element, notes, svg=False):
    """Explicitly project client nodes. Preserve internal blocks only as escaped review text."""
    tag = element.tag
    svg = svg or tag == "svg"
    if svg and tag in {"rect", "circle", "line", "path", "polygon", "polyline"}:
        require(not len(element) and not (element.text or "").strip(), "도형 안의 내용을 확인하세요.")
        return None
    require(tag in TAGS and ((tag in {"svg", "text"}) == svg), "지원하지 않는 요소: " + tag)
    attrs = element.attrib
    names = attrs.get("class", "").split()
    require(set(names) <= CLASSES, "표시 범위가 불명확한 class")
    require(all(STYLE.fullmatch(s.strip()) for s in attrs.get("style", "").split(";") if s.strip()),
            "알 수 없는 인라인 표시 규칙")
    require(not {"rowspan", "colspan", "inert", "popover"} & attrs.keys(), "개별 검토가 필요한 표 또는 숨김 요소")
    if svg and tag == "text":
        require(not len(element) and "opacity" not in attrs and "display" not in attrs and
                "visibility" not in attrs and attrs.get("fill") not in {"none", "transparent"},
                "SVG 표시 여부 확인 필요")
    out = ET.Element(tag, {"class": " ".join(names)} if names else {})
    out.text = element.text or ""
    for child in element:
        visibility = classify(child)
        if visibility == "private":
            notes.append(plain(child).strip())
        elif visibility == "public":
            projected = project(child, notes, svg)
            if projected is not None:
                out.append(projected)
        if len(out):
            out[-1].tail = (out[-1].tail or "") + (child.tail or "")
        else:
            out.text += child.tail or ""
    return out


def parse(raw):
    source = Reader().load(raw)
    require(classify(source) == "public", "본문 숨김 여부를 확인하세요.")
    notes = []
    article = project(source, notes)
    headings = list(article.iter("h1"))
    require(len(headings) == 1, "의견서 제목이 하나여야 합니다.")
    title = plain(headings[0]).strip()
    require(0 < len(title) <= 200, "제목을 확인하세요.")
    for node in article.iter():
        if headings[0] in node:
            require(not (headings[0].tail or "").strip(), "제목 직후 문장은 문단으로 구분하세요.")
            node.remove(headings[0])
            break
    return title, article, notes


def tables(article):
    for table in article.iter("table"):
        rows = list(table)
        require(len(rows) > 1 and all(r.tag == "tr" and len(r) == len(rows[0]) for r in rows)
                and 1 <= len(rows[0]) <= 6, "표 구조를 확인하세요.")
        for i, row in enumerate(rows):
            require(all(cell.tag == ("td" if i else "th") for cell in row), "표 머리글·본문 구분 필요")
        yield rows


def inspect(raw):
    title, article, notes = parse(raw)
    return {"sha256": hashlib.sha256(raw).hexdigest(), "title": title, "internalBlocks": len(notes),
            "tables": [[plain(th).strip() for th in rows[0]] for rows in tables(article)],
            "diagrams": [[plain(t).strip() for t in svg] for svg in article.iter("svg")]}


def reflow(svg, item):
    """Group every old diagram label exactly once, in source order, below its new overview."""
    labels = [plain(t).strip() for t in svg]
    groups = item["groups"]
    require(labels and all(labels) and isinstance(groups, list)
            and all(type(n) is int and n > 0 for n in groups) and sum(groups) == len(labels),
            "도식 묶음 수와 원본 문구 수가 다릅니다.")
    summary = {k: item[k] for k in ("kind", "title", "labels")}
    require(summary["kind"] in KINDS and isinstance(summary["title"], str) and 0 < len(summary["title"]) <= 100,
            "도식 제목 또는 유형 오류")
    require(isinstance(summary["labels"], list) and len(summary["labels"]) == 3
            and all(isinstance(t, str) and t.strip() and len(t) <= 20 and not re.search(r"[<>\r\n]", t)
                    for t in summary["labels"]), "도식 요약은 20자 이하 3개 문구가 필요합니다.")
    require(not re.search(r"[<>\r\n]", summary["title"]), "도식 제목 형식 오류")
    blocks = [diagram(summary)]
    start = 0
    for count in groups:
        chunk = labels[start:start + count]
        style = 'term' if count > 1 or start + count == len(labels) else 'clause-title'
        blocks.append(f'<div class="{style}"><b>' + escape(chunk[0]) + '</b>')
        if count > 1:
            blocks.append('<p>' + '<br>'.join(map(escape, chunk[1:])) + '</p>')
        blocks.append('</div>')
        start += count
    return summary, "".join(blocks)


def markup(node, charts):
    if node.tag == "svg":
        return charts[node]
    if node.tag == "br":
        return "<br>"
    attrs = ' class="' + node.get("class") + '"' if node.get("class") else ""
    parts = [f"<{node.tag}{attrs}>", escape(node.text or "")]
    for idx, child in enumerate(node):
        if node.tag == "table" and idx == 0:
            parts.append("<thead>")
        parts.append(markup(child, charts))
        if node.tag == "table" and idx == 0:
            parts.append("</thead><tbody>")
        parts.append(escape(child.tail or ""))
    if node.tag == "table":
        parts.append("</tbody>")
    parts.append(f"</{node.tag}>")
    return "".join(parts)


def build(raw, layout):
    require(set(layout) == {"sha256", "asOf", "checklistTable", "diagrams"}
            and layout["sha256"] == hashlib.sha256(raw).hexdigest(), "원본 또는 배치 설정이 바뀌었습니다.")
    date.fromisoformat(layout["asOf"])
    title, article, notes = parse(raw)
    groups = list(tables(article))
    index = layout["checklistTable"]
    require(type(index) is int and 1 <= index <= len(groups), "점검표로 사용할 표 번호를 확인하세요.")
    todo = groups[index - 1]
    checklist = []
    for row in todo[1:]:
        text = " · ".join(" ".join(plain(cell).split()) for cell in row)
        checklist.append('<div class="action"><label><input type="checkbox"><span>' + escape(text)
                         + '</span></label><div class="blank"></div></div>')
    diagrams = list(article.iter("svg"))
    require(len(diagrams) == len(layout["diagrams"]) <= 6, "도식 수 불일치")
    charts, summaries = {}, []
    for svg, item in zip(diagrams, layout["diagrams"]):
        require(set(item) == {"kind", "title", "labels", "groups"}, "도식 배치 필드 오류")
        summary, charts[svg] = reflow(svg, item)
        summaries.append(summary)
    require(len({s["kind"] for s in summaries}) == len(summaries), "도식 유형 중복")
    body = "\n".join(" ".join(x.split()) for x in plain(article).splitlines() if x.strip())
    require(0 < len(body) <= 50000, "웹 본문은 50,000자 이내여야 합니다.")
    web = {"title": title, "body": body, "diagrams": summaries}
    client = json.dumps(web, ensure_ascii=False, indent=2) + "\n"
    require(not PRIVATE.search(client) and not re.search(r"—|<!--|</?[a-z][^>]*>|\b(?:Claude|Codex|Antigravity)\b", client, re.I),
            "공개 본문에 내부 표시·경로·식별번호·HTML 또는 긴 대시가 있습니다.")
    template = Template((ASSETS / "opinion-template.html").read_text(encoding="utf-8"))
    css = (ASSETS / "migration-print.txt").read_text(encoding="utf-8")

    def page(label, content, review=""):
        return template.substitute(title=escape(title), label=label, version="승인 전 전달 후보",
                                   as_of=layout["asOf"], review=review, content=content,
                                   review_style=css + (REVIEW_STYLE if review else ""))

    review = ('<div class="review-tools" data-internal="INTERNAL_REVIEW_ONLY"><input id="preview" type="checkbox">'
              '<label for="preview">의뢰인 전달 모드 미리보기</label> · 변호사 검토 전용'
              '<aside class="internal"><strong>검토 의견 상충 · 변호사 확인 필요</strong>'
              + ''.join('<p>' + escape(note) + '</p>' for note in notes) + '</aside></div>')
    content = markup(article, charts)
    files = {"client.html": page("법률검토의견서", content),
             "review.html": page("법률검토의견서", content, review),
             "client.json": client, "checklist.html": page("의뢰인 확인 사항", ''.join(checklist))}
    meta = f'<meta name="bundle" content="{fingerprint(files)}">'
    files["review.html"] = files["review.html"].replace("</head>", meta + "</head>", 1)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--layout", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        raw = args.source.read_bytes()
        if args.inspect:
            print(json.dumps(inspect(raw), ensure_ascii=False, indent=2))
            return
        require(args.layout and args.out, "--layout과 --out이 필요합니다.")
        files = build(raw, json.loads(args.layout.read_text(encoding="utf-8-sig")))
        args.out.mkdir(parents=True, mode=0o700, exist_ok=False)
        for name, text in files.items():
            (args.out / name).write_text(text, encoding="utf-8")
        print(json.dumps({"status": "candidate", "files": list(files)}))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, AssertionError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
