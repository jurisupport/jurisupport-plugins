"""Build four isolated, local files from reviewed plain text. No publishing."""
import argparse
import datetime
import hashlib
import json
import re
import unicodedata
from html import escape, unescape
from pathlib import Path
from string import Template

ASSETS = Path(__file__).resolve().parents[2] / "skills" / "advisory-protocol" / "assets"
KINDS = ("risk", "decision", "timeline", "settlement", "privacy", "roadmap")
PRIVATE = re.compile(r"INTERNAL_(REVIEW_)?ONLY|data-internal|검토\s*의견\s*상충|변호사\s*확인\s*필요|"
                     r"내부\s*(메모|검토|전용)|변호사\s*검토\s*모드|file://|/(Users|home|private|tmp)/|"
                     r"\b[A-Z]:[\\/]|(?<!\d)\d{6}\s*[- ]?\s*\d{7}(?!\d)", re.I)

REVIEW_STYLE = """
.review-tools { margin: 18px auto; width: 210mm; max-width: 100%; padding: 0 16px; }
.review-tools label { cursor: pointer; }
.review-tools input { width: 18px; height: 18px; }
.internal { background: #fff4e2; color: #723e1b; padding: 14px 18px; margin-top: 12px; }
#preview:checked ~ .internal { display: none; }
@media print { .review-tools { display: none; } }
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    """Normalize the public projection for comparisons without editing displayed text."""
    decoded = unicodedata.normalize("NFC", unescape(value))
    return " ".join(re.sub(r"[\u200b-\u200d\ufeff]", "", decoded).split())


def check_public(value, name):
    normalized = canonical(value)
    require(not PRIVATE.search(normalized) and "—" not in normalized,
            name + " 내부 표식·경로·식별번호 또는 긴 대시 발견")


def strings(value):
    if isinstance(value, str):
        yield canonical(value)
    elif isinstance(value, (dict, list)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from strings(item)


def text(value, field):
    require(isinstance(value, str) and value.strip(), field + "에 비어 있지 않은 문자열이 필요합니다.")
    return value


def label_lines(s):
    """Bound SVG labels before Chrome checks actual glyphs at the A4 scale."""
    lines = [""]
    width = 0
    for c in s.strip():
        units = 2 if unicodedata.east_asian_width(c) in "FWA" else 1
        if c == "\n" or width + units > 20:
            lines.append("")
            width = 0
        if c != "\n":
            lines[-1] += c
            width += units
    require(len(lines) <= 2 and all(line.strip() for line in lines), "도식 문구를 두 줄 이내로 줄이세요.")
    return lines


def validate(data):
    objects = {"sections": ("heading", "body"), "actions": ("owner", "task", "due"),
               "terms": ("term", "meaning"), "diagrams": ("kind", "title", "labels")}
    fields = ("title", "version", "asOf", "summary")
    require(isinstance(data, dict) and set(data) - {"comparison"} == {*fields, *objects, "sources", "conflicts"},
            "opinion-example.json과 같은 필드만 사용하세요.")
    for key in fields:
        text(data[key], key)
    datetime.date.fromisoformat(data["asOf"])
    require(len(data["title"]) <= 200, "문서 제목을 200자 이내로 줄이세요.")
    for key in (*objects, "sources", "conflicts"):
        require(isinstance(data[key], list), key + " 배열이 필요합니다.")
        for item in data[key]:
            if key in objects:
                require(isinstance(item, dict) and set(item) == set(objects[key]), key + " 필드를 확인하세요.")
                for field in objects[key]:
                    if field != "labels":
                        text(item[field], key + "." + field)
            else:
                text(item, key)
    require(data["sections"] and data["actions"], "검토 항목과 실행 사항을 각각 하나 이상 작성하세요.")
    used = set()
    for item in data["diagrams"]:
        kind = item["kind"]
        require(kind in KINDS and kind not in used, "도식 종류가 잘못되었거나 중복되었습니다.")
        used.add(kind)
        require(len(item["title"]) <= 100, "도식 제목을 100자 이내로 줄이세요.")
        require(isinstance(item["labels"], list) and len(item["labels"]) == 3, "도식마다 문구 세 개가 필요합니다.")
        for label in item["labels"]:
            label_lines(text(label, "도식 문구"))
            require(len(label) <= 20 and not re.search(r"[\r\n]", label), "도식 문구는 줄바꿈 없이 20자 이내로 작성하세요.")
    # Construct the client projection before formatting, including the auxiliary web packet.
    public = {key: data[key] for key in (*fields, *objects, "sources")}
    if "comparison" in data:
        values = data["comparison"]
        require("risk" in used and isinstance(values, dict) and set(values) == {"fine", "surcharge", "source"},
                "제재 비교는 risk 도식과 각 금액·출처가 필요합니다.")
        text(values["source"], "제재 근거")
        require(all(type(values[k]) is int and 0 <= values[k] < 10**10 for k in ("fine", "surcharge")),
                "제재 비교 금액은 만 원 단위의 음이 아닌 정수로 기재하세요.")
        public["comparison"] = values
    # Inspect actual strings, not JSON escapes. This also catches multiline markers.
    raw = "\n".join(strings(public))
    check_public(raw, "전달 필드")
    require(not re.search(r"<!--|</?[a-z][^>]*>", raw, re.I), "전달 필드의 HTML 태그를 제거하세요.")
    for note in data["conflicts"]:
        require(canonical(note) not in raw, "상충 메모가 전달 필드에 있습니다.")
    return public


def diagram(item, comparison=None):
    """Draw editable, local SVG. Boxes supply bounds for the browser's font-aware check."""
    shapes = []

    def box(x, y, w, h, label, fill="#e9f3ef", ink="#114e4c"):
        lines = label_lines(label)
        shapes.append(f'<g><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}"/>')
        for i, line in enumerate(lines):
            baseline = y + h / 2 + 7 + (i - (len(lines) - 1) / 2) * 27
            shapes.append(f'<text x="{x + w / 2}" y="{baseline}" fill="{ink}">{escape(line)}</text>')
        shapes.append("</g>")

    def path(d):
        shapes.append(f'<path d="{d}" fill="none" stroke="#397e79" stroke-width="3" stroke-linejoin="round"/>')

    kind, labels = item["kind"], item["labels"]
    if kind == "risk":
        height = 128
        for i, (rank, fill, ink) in enumerate((("우선", "#fbe9e4", "#913d32"), ("확인", "#fff2d4", "#795112"),
                                               ("유지", "#e9f3ef", "#145951"))):
            box(i * 287, 0, 266, 48, rank, ink, "#fff")
            box(i * 287, 52, 266, 76, labels[i], fill, ink)
        if comparison:
            height = 260
            high = max(comparison["fine"], comparison["surcharge"], 1)
            for i, key in enumerate(("fine", "surcharge")):
                y = 146 + i * 58
                amount = comparison[key]
                box(0, y, 180, 50, ("과태료", "과징금")[i])
                shapes.append(f'<rect x="196" y="{y+10}" width="{360*amount/high:.1f}" height="30" fill="#176257"/>')
                box(570, y, 270, 50, f"{amount:,}만 원", "#fff")
    elif kind == "decision":
        height = 190
        path("M420 68V96 M186 121V96H654V121")
        box(246, 0, 348, 72, labels[0], "#194450", "#fff")
        for i in range(2):
            box(468 * i, 118, 372, 72, labels[i + 1])
    elif kind == "privacy":
        height = 212
        for i, name in enumerate(("수집", "전달", "추가 확인")):
            box(0, 74 * i, 220, 64, name, "#194450", "#fff")
            box(230, 74 * i, 610, 64, labels[i])
    else:
        height = {"timeline": 128, "settlement": 174, "roadmap": 160}[kind]
        if kind == "timeline":
            path("M125 20H715")
        elif kind == "settlement":
            path("M125 74V123H236 M604 123H715V74 M115 86L125 74L135 86")
            box(236, 96, 368, 56, "반환 경로", "#fff2d4", "#795112")
        for i in range(3):
            x = 295 * i
            if kind == "timeline":
                shapes.append(f'<circle cx="{x + 125}" cy="20" r="12" fill="#19766a"/>')
                box(x, 52, 250, 76, labels[i])
            elif kind == "settlement":
                box(x, 0, 250, 76, labels[i])
                if i < 2:
                    path(f"M{x+250} 38h42l-11 -10m11 10l-11 10")
            else:
                box(x, 32 * (2 - i), 250, 96, labels[i], ("#e9f3ef", "#cde4dc", "#194450")[i],
                    "#fff" if i == 2 else "#114e4c")
    title = escape(item["title"])
    return (f'<figure><figcaption>{title}</figcaption><div class="scroller">'
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 {height}" role="img" aria-label="{title}">'
            + "".join(shapes) + "</svg></div></figure>")


def fingerprint(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def build(data):
    p = validate(data)
    template = Template((ASSETS / "opinion-template.html").read_text(encoding="utf-8"))

    def page(label, content, review=""):
        return template.substitute(label=label, title=escape(p["title"]), version=escape(p["version"]),
                                   as_of=escape(p["asOf"]), content=content, review=review,
                                   review_style=REVIEW_STYLE if review else "")

    body = [p["asOf"] + " · " + p["version"], p["summary"]]
    parts = [f'<p class="lead">{escape(p["summary"])}</p>']
    for section in p["sections"]:
        body.append(section["heading"] + "\n" + section["body"])
        parts.append(f'<h2>{escape(section["heading"])}</h2><p>{escape(section["body"])}</p>')
    for item in p["diagrams"]:
        parts.append(diagram(item, p.get("comparison")))
        if item["kind"] == "risk" and "comparison" in p:
            values = p["comparison"]
            parts.append(f'<p class="note">비교 근거　{escape(values["source"])}</p>')
            body.append(f'과태료 {values["fine"]:,}만 원 · 과징금 {values["surcharge"]:,}만 원\n{values["source"]}')
    parts.append("<h2>실행 사항</h2>")
    checklist = ['<p class="lead">완료한 항목에 표시하고, 인쇄본의 빈칸에 확인 결과와 자료 위치를 적어 주세요. 화면의 체크 상태는 저장되지 않습니다.</p>']
    for i, action in enumerate(p["actions"], 1):
        who = action["owner"] + " · " + action["due"]
        task = action["task"]
        body.append(f"{i}. {task}\n{who}")
        note = f'<p class="note">{escape(who)}</p>'
        parts.append(f'<div class="action"><p>{i}. {escape(task)}</p>{note}</div>')
        checklist.append(f'<div class="action"><label><input type="checkbox"><span>{escape(task)}</span></label>'
                         f'{note}<div class="blank"></div></div>')
    if p["terms"]:
        parts.append("<h2>용어 한눈에 보기</h2>")
        for item in p["terms"]:
            body.append(item["term"] + "\n" + item["meaning"])
            parts.append(f'<div class="term"><h3>{escape(item["term"])}</h3><p>{escape(item["meaning"])}</p></div>')
    if p["sources"]:
        body.append("검토 자료\n" + "\n".join(p["sources"]))
        parts.append('<h2>검토 자료</h2><ol class="note">' +
                     "".join(f"<li>{escape(source)}</li>" for source in p["sources"]) + "</ol>")

    notes = "".join(f"<li>{escape(item)}</li>" for item in data["conflicts"]) or "<li>별도 상충 기록 없음</li>"
    review = ('<div class="review-tools" data-internal="INTERNAL_REVIEW_ONLY">'
              '<input type="checkbox" id="preview"><label for="preview">의뢰인 전달 모드 미리보기</label>'
              ' · 이 파일은 변호사 검토 전용입니다.'
              '<aside class="internal"><strong>검토 의견 상충 · 변호사 확인 필요</strong>'
              f'<ol>{notes}</ol></aside></div>')
    web = {"title": p["title"], "body": "\n\n".join(body), "diagrams": p["diagrams"]}
    require(len(web["body"]) <= 50000, "웹 전달 본문을 50,000자 이내로 줄이세요.")
    files = {"review.html": page("법률검토의견서", "".join(parts), review),
             "client.html": page("법률검토의견서", "".join(parts)),
             "client.json": json.dumps(web, ensure_ascii=False, indent=2) + "\n",
             "checklist.html": page("의뢰인 자가점검표", "".join(checklist))}
    # Detect accidental edits and mixed versions, never treat this as sign-off.
    meta = f'<meta name="bundle" content="{fingerprint(files)}">'
    files["review.html"] = files["review.html"].replace("</head>", meta + "</head>", 1)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opinion", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        files = build(json.loads(args.opinion.read_text(encoding="utf-8-sig")))
        args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
        for name, content in files.items():
            (args.out / name).write_text(content, encoding="utf-8")
        print(json.dumps({"status": "candidate", "files": list(files)}))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
