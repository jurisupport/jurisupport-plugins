#!/usr/bin/env python3
"""Local, versioned workspace. All payloads arrive on stdin or from a selected file."""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

HOME = Path(os.environ.get("JURISUPPORT_HOME", Path.home() / ".jurisupport")).expanduser()
DB = HOME / "shared.db"
HOSTS = ("claude", "codex", "antigravity", "user")
GLOBAL = "@office"
LIMIT = 16384
SECRET = re.compile(
    r"(?i)(?:-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9]{12,}|"
    r"AKIA[A-Z0-9]{16}|AIza[\w-]{25,}|Bearer\s+\S+)|(?:password|passwd|secret|token|"
    r"api[ _-]?key|비밀번호|인증키|접근키|토큰)[\"']?\s*[:=]\s*\S|\b\d{6}-[1-8]\d{6}\b)"
)


def checked(text, limit=LIMIT):
    if not isinstance(text, str) or not text.strip() or len(text.encode()) > limit or "\0" in text:
        raise ValueError("빈 값, NUL 또는 길이 제한 초과")
    if SECRET.search(text):
        raise ValueError("비밀값 또는 식별번호 의심. 내용을 제거한 후 재시도")
    return text.strip()


def label(value):
    value = unicodedata.normalize("NFC", checked(value, 160))
    if not re.fullmatch(r"[\w가-힣][\w가-힣. -]*", value):
        raise ValueError("식별자에 허용되지 않은 문자")
    return value


def read_text(path=None, limit=LIMIT):
    if path:
        with Path(path).open("rb") as src:
            raw = src.read(limit + 1)
    else:
        raw = sys.stdin.buffer.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("입력 크기 초과")
    return checked(raw.decode("utf-8-sig"), limit)


def digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


@contextlib.contextmanager
def database(write=False):
    if DB.is_symlink() or HOME.is_symlink():
        raise ValueError("공동 저장소에 심볼릭 링크를 사용할 수 없습니다")
    if not write and not DB.exists():
        yield None
        return
    if write:
        HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = DB.resolve().as_uri() + ("?mode=rwc" if write else "?mode=ro")
    with contextlib.closing(sqlite3.connect(path, uri=True, timeout=10)) as con, con:
        con.row_factory = sqlite3.Row
        if write:
            if os.name != "nt":
                DB.chmod(0o600)
            con.execute("BEGIN IMMEDIATE")
            con.execute("""CREATE TABLE IF NOT EXISTS journal(
                scope TEXT, kind TEXT, name TEXT, rev INTEGER, body TEXT NOT NULL,
                agent TEXT NOT NULL, stamp TEXT NOT NULL, PRIMARY KEY(scope,kind,name,rev))""")
        yield con


def latest(con, item):
    if con is not None:
        return con.execute("""SELECT * FROM journal WHERE scope=? AND kind=? AND name=?
                            ORDER BY rev DESC LIMIT 1""", item).fetchone()


def save(con, item, body, agent, expected):
    old = latest(con, item)
    revision = old["rev"] if old else 0
    if old and old["body"] == body:
        return {"rev": revision, "changed": False}
    if expected != revision:
        raise ValueError(f"수정 충돌. 최신 버전 {revision}을 읽고 병합하세요")
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    con.execute("INSERT INTO journal VALUES(?,?,?,?,?,?,?)",
                (*item, revision + 1, body, agent, now))
    return {"rev": revision + 1, "changed": True}


def public(row):
    result = dict(row)
    if row["kind"] == "handoff" and row["body"]:
        result["body"] = json.loads(row["body"])
    if row["kind"] == "skill":
        result["digest"] = digest(result.pop("body"))
    return result


def context(con, scope, query):
    if con is None:
        return []
    rows = con.execute("""SELECT j.* FROM journal j JOIN (
        SELECT scope,kind,name,max(rev) rev FROM journal WHERE scope IN (?,?)
        GROUP BY scope,kind,name) USING(scope,kind,name,rev)
        WHERE body != '' ORDER BY stamp DESC, name""", (GLOBAL, scope))
    return [public(r) for r in rows if not query or query.casefold() in
            (r["name"] + (" " + r["body"] if r["kind"] != "skill" else "")).casefold()]


def normalize(kind, body):
    if kind == "memory":
        return checked(body)
    data = json.loads(body)
    if not isinstance(data, dict) or set(data) != {"done", "next", "open", "artifacts"}:
        raise ValueError("인계 필수 항목은 done, next, open, artifacts")
    for field, value in data.items():
        if field == "artifacts":
            if not isinstance(value, list) or len(value) > 32:
                raise ValueError("artifacts는 경로 문자열 목록")
            for path in value:
                checked(path, 1024)
        else:
            checked(value)
    return checked(json.dumps(data, ensure_ascii=False, sort_keys=True))


def workspace(args):
    command = args.command
    if command == "skill":
        from shared_skills import manage
        return manage(args)
    scope = label(args.case) if args.case is not None else GLOBAL
    if command == "context":
        with database() as con:
            return context(con, scope, args.query)
    if args.kind == "handoff" and scope == GLOBAL:
        raise ValueError("인계에는 --case 지정 필요")
    item = (scope, args.kind, label(args.name))
    if command in ("history", "export"):
        with database() as con:
            row = latest(con, item)
            if row is None:
                return []
            if command == "history":
                return [public(r) for r in con.execute(
                    "SELECT * FROM journal WHERE scope=? AND kind=? AND name=? ORDER BY rev DESC", item)]
            if not row["body"]:
                raise ValueError("비활성 항목")
            # A portable, single-item snapshot. The recipient checks the local revision.
            return {"format": 1, "item": list(item), "body": row["body"]}
    if args.expect < 0:
        raise ValueError("버전은 0 이상이어야 합니다")
    if command == "put":
        body = normalize(args.kind, read_text(args.file))
    elif command == "import":
        packet = json.loads(read_text(args.file, LIMIT * 3))
        if not isinstance(packet, dict) or packet.get("format") != 1 or packet.get("item") != list(item):
            raise ValueError("대상 사건·종류·이름이 일치하지 않습니다")
        body = normalize(args.kind, checked(packet.get("body")))
    elif command == "forget":
        body = ""
    with database(True) as con:
        if command == "restore":
            row = con.execute("SELECT body FROM journal WHERE scope=? AND kind=? AND name=? AND rev=?",
                              (*item, args.revision)).fetchone()
            if not row:
                raise ValueError("복원할 버전 없음")
            body = row["body"]
        if command == "forget" and not latest(con, item):
            raise ValueError("없는 항목")
        if command in ("put", "import") and args.kind == "memory" and not latest(con, item):
            dup = con.execute("""SELECT j.name FROM journal j WHERE j.scope=? AND j.kind='memory' AND j.body=?
                AND j.rev=(SELECT max(rev) FROM journal WHERE scope=j.scope AND kind=j.kind AND name=j.name)""", (scope, body)).fetchone()
            if dup:
                return {"duplicate": dup["name"], "changed": False}
        return save(con, item, body, args.agent, args.expect)


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    cmds = root.add_subparsers(dest="command", required=True)
    for cmd in ("context", "put", "history", "forget", "restore", "export", "import"):
        p = cmds.add_parser(cmd)
        p.add_argument("--case", help="확인된 사건 ID. 생략하면 공통 범위")
        if cmd == "context":
            p.add_argument("--query")
            continue
        p.add_argument("name")
        p.add_argument("--kind", choices=("memory", "handoff"), default="memory")
        if cmd not in ("history", "export"):
            p.add_argument("--agent", choices=HOSTS, required=True)
            p.add_argument("--expect", type=int, required=True)
        if cmd in ("put", "import"):
            p.add_argument("--file", type=Path)
        if cmd == "restore":
            p.add_argument("--revision", type=int, required=True)
    p = cmds.add_parser("skill")
    p.add_argument("action", choices=("publish", "sync", "restore", "history"))
    p.add_argument("name")
    p.add_argument("--source", type=Path)
    p.add_argument("--revision", type=int)
    p.add_argument("--expect", type=int)
    p.add_argument("--agent", choices=HOSTS, default="user")
    return root


if __name__ == "__main__":
    if os.name != "nt":
        os.umask(0o077)
    sys.stdout.reconfigure(encoding="utf-8")
    # Make this module available to the adjacent optional skill manager under -I.
    sys.modules["shared"] = sys.modules[__name__]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        print(json.dumps(workspace(parser().parse_args()), ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"공동 작업 오류: {exc}", file=sys.stderr)
        sys.exit(1)
