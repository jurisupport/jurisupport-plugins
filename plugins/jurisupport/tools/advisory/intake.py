"""Validate local or web packets and prepare an isolated, lawyer-selected matter."""
import argparse
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
PRESETS = ROOT / "skills/advisory-protocol/presets"
SCHEMA = json.loads((ROOT / "schemas/advisory-intake.schema.json").read_text(encoding="utf-8"))
FIELDS = SCHEMA["properties"]
ID = FIELDS["packetId"]["pattern"]


def require(ok, path):
    if not ok:
        raise ValueError(path + " 확인 필요")


def distinct_pairs(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "중복 필드")
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=distinct_pairs)


def public_url(url):
    require(isinstance(url, str) and len(url) <= 2048 and "\\" not in url and
            re.fullmatch(FIELDS["publicUrls"]["items"]["pattern"], url), "publicUrls")
    parts = urlsplit(url)
    host = (parts.hostname or "").removesuffix(".").encode("idna").decode("ascii")
    labels = host.split(".")
    require(parts.port != 0 and len(labels) >= 2 and len(host) <= 253 and
            all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in labels)
            and not re.fullmatch(r"localhost|local|internal|lan|home|test|invalid|onion|arpa|\d+|0x[\da-f]+", labels[-1]),
            "공개 도메인")


def validate(packet):
    require(isinstance(packet, dict) and set(packet) == set(SCHEMA["required"]), "패킷 필드")
    require(packet["schemaVersion"] == "1.0", "schemaVersion")
    require(packet["source"] in ("local", "web"), "source")
    require(re.fullmatch(ID, packet["packetId"]), "packetId")
    require(type(packet["revision"]) is int and 1 <= packet["revision"] <= 2147483647, "revision")
    stamp = packet["createdAt"]
    require(re.fullmatch(FIELDS["createdAt"]["pattern"], stamp), "createdAt")
    datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    for key in ("attachmentRefs", "publicUrls", "presets", "answers"):
        values = packet[key]
        require(isinstance(values, list) and FIELDS[key]["minItems"] <= len(values) <= FIELDS[key]["maxItems"], key)
    for key in ("attachmentRefs", "publicUrls"):
        require(len(set(packet[key])) == len(packet[key]), key + " 중복")
    for url in packet["publicUrls"]:
        public_url(url)
    for ref in packet["attachmentRefs"]:
        require(re.fullmatch(ID, ref), "attachmentRefs")

    chosen, questions, answers = set(), {}, {}
    allowed = FIELDS["presets"]["items"]["properties"]["id"]["enum"]
    for i, item in enumerate(packet["presets"]):
        field = f"presets[{i}]"
        require(isinstance(item, dict) and set(item) == {"id", "version"}, field)
        key = item["id"]
        require(key in allowed and key not in chosen, field + ".id")
        preset = read(PRESETS / (key + ".json"))
        require(type(item["version"]) is int and item["version"] == preset["version"], field + ".version")
        chosen.add(key)
        for q in preset["questions"]:
            require(q["id"] not in questions, "프리셋 문항 충돌")
            questions[q["id"]] = q
    for i, item in enumerate(packet["answers"]):
        field = f"answers[{i}]"
        require(isinstance(item, dict) and set(item) == {"questionId", "value"}, field)
        key = item["questionId"]
        require(key in questions and key not in answers, field + ".questionId")
        require(item["value"] in ("yes", "no", "unknown", "unanswered"), field + ".value")
        answers[key] = item["value"]
    require(answers.keys() == questions.keys(), "answers 문항 누락")
    return [dict(questionId=k, value=answers[k], title=q["title"], material=q["material"])
            for k, q in questions.items()]


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
    os.replace(tmp.name, path)


def accept(folder, packet, accept_revision=False):
    findings = validate(packet)
    require(re.fullmatch(ID, folder.name), "폴더명은 영문·숫자·밑줄·하이픈 자문 ID")
    path = folder / "advisory-matter.json"
    if path.exists():
        matter = read(path)
        require(matter["matterId"] == folder.name, "자문 ID 불일치")
    else:
        matter = dict(matterId=folder.name, caseId=None, title="", status="intake", reviewAt=None,
                      scopeItems=[], deliverables=[], evidence=[], requests=[], conflicts=[], imports=[])
    previous = None
    for old in matter["imports"]:
        if (old["source"], old["packetId"]) != (packet["source"], packet["packetId"]):
            continue
        if old["revision"] == packet["revision"]:
            require(old == packet, "같은 버전의 내용이 다름")
            return {"result": "unchanged"}
        previous = old
    if previous:
        require(packet["revision"] > previous["revision"], "구버전")
        if not accept_revision:
            return {"result": "pending", "changed": [k for k in packet if packet[k] != previous[k]]}
    matter["imports"].append(packet)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_json(path, matter)
    return {"result": "accepted", "questions": findings}


def index(root):
    rows = []
    for path in sorted(root.glob("*/advisory-matter.json")):
        if path.is_symlink() or path.parent.is_symlink():
            continue
        data = read(path)
        require(path.parent.name == data["matterId"], "자문 ID")
        cells = [data["matterId"], data["title"], data["status"], data["reviewAt"] or "",
                 str(path.relative_to(root))]
        rows.append(["'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s for s in cells])
    template = (ROOT / "templates/_advisory_index.csv").read_text(encoding="utf-8-sig")
    with tempfile.NamedTemporaryFile(mode="w", newline="", encoding="utf-8-sig", dir=root, delete=False) as f:
        f.write(template)
        csv.writer(f).writerows(rows)
    os.replace(f.name, root / "_advisory_index.csv")
    return {"indexed": len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--packet", type=Path)
    group.add_argument("--rebuild-index", type=Path)
    parser.add_argument("--matter", type=Path)
    parser.add_argument("--accept-revision", action="store_true")
    args = parser.parse_args()
    try:
        if args.rebuild_index:
            require(not args.matter and not args.accept_revision, "인덱스 전용 명령")
            result = index(args.rebuild_index)
        else:
            packet = read(args.packet)
            if args.matter:
                result = accept(args.matter, packet, args.accept_revision)
            else:
                result = {"result": "valid", "questions": validate(packet)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
