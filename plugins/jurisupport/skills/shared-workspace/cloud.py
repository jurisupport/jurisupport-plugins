#!/usr/bin/env python3
"""Opt-in JuriSupport account sync. No token on disk, command line or request URL."""
import argparse
from concurrent.futures import ThreadPoolExecutor, TimeoutError as WaitTimeout
import contextlib
import http.client
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import GLOBAL, database, latest, save, digest, normalize, label, checked
from shared_skills import manage, stage

ENDPOINT = "/api/workspace-sync"


class SyncError(Exception):
    pass


class Transport:
    def __init__(self, token):
        if not token or not token.isascii() or any(ord(x) < 33 or ord(x) > 126 for x in token):
            raise SyncError("auth")
        self.token = token

    def __call__(self, payload=None):
        headers = {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"}
        with contextlib.closing(http.client.HTTPSConnection("api.jurisupport.com", timeout=28)) as conn:
            if payload is None:
                conn.request("GET", ENDPOINT + "/identity", headers=headers)
            else:
                conn.request("POST", ENDPOINT, json.dumps(payload, ensure_ascii=False).encode(), headers)
            r = conn.getresponse()
            if r.status in (401, 403):
                raise SyncError("auth")
            if r.status == 409:
                raise SyncError("conflict")
            if r.status != 200:
                raise SyncError("http-" + str(r.status))
            return json.loads(r.read(12 * 1024 * 1024))


def init(con):
    con.execute("""CREATE TABLE IF NOT EXISTS cloud_account(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), account TEXT NOT NULL, cursor INTEGER NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS cloud_items(
        scope TEXT, kind TEXT, name TEXT, remote INTEGER NOT NULL, local INTEGER NOT NULL,
        pending TEXT, PRIMARY KEY(scope,kind,name))""")


def mapping(con, item):
    return con.execute("SELECT * FROM cloud_items WHERE scope=? AND kind=? AND name=?",
                       item).fetchone() or {"local": 0, "remote": 0, "pending": None}


def mark(con, item, remote, local, pending=None):
    con.execute("INSERT OR REPLACE INTO cloud_items VALUES(?,?,?,?,?,?)",
                (*item, remote, local, pending))


def validate_item(key, body):
    scope, kind, name = key
    if (scope != GLOBAL and label(scope) != scope) or label(name) != name:
        raise ValueError("key")
    if kind == "handoff" and scope == GLOBAL:
        raise ValueError("case")
    if kind == "skill":
        if scope != GLOBAL or not body:
            raise ValueError("skill")
        return checked(body, 1500000)
    if kind not in ("memory", "handoff"):
        raise ValueError("kind")
    return normalize(kind, body) if body else ""


class Replica:
    def __init__(self, api, enable=False):
        self.api = api
        who = api()
        self.account = checked(who["account"], 160)
        self.company = who.get("company")
        with database(True) as con:
            init(con)
            row = con.execute("SELECT account FROM cloud_account").fetchone()
            if not row:
                if not enable:
                    raise SyncError("not-enabled")
                con.execute("INSERT INTO cloud_account VALUES(1,?,0)", (self.account,))
            elif row[0] != self.account:
                raise SyncError("account-mismatch")

    def request(self, op, office=False, **args):
        if office and not self.company:
            raise SyncError("no-company")
        return self.api(dict(account=self.account, company=self.company if office else None, op=op, **args))

    def cursor(self):
        with database() as con:
            row = con.execute("SELECT account,cursor FROM cloud_account").fetchone()
            if not row or row[0] != self.account:
                raise SyncError("account-mismatch")
            return str(row[1])

    def pull(self):
        while True:
            after = self.cursor()
            rows = self.request("pull", after=after)["items"]
            if not rows:
                return
            with database(True) as con:
                if not con.execute("SELECT 1 FROM cloud_account WHERE account=?", (self.account,)).fetchone():
                    raise SyncError("account-mismatch")
                for row in rows:
                    item = tuple(row["key"])
                    body = validate_item(item, row["body"])
                    remote = row["revision"]
                    meta = mapping(con, item)
                    if remote > meta["remote"]:
                        local = latest(con, item)
                        rev = local["rev"] if local else 0
                        if (local["body"] if local else "") == body:
                            mark(con, item, remote, rev)
                        elif item[1] == "skill" or rev != meta["local"] or meta["pending"] is not None:
                            mark(con, item, remote, meta["local"], body)
                        else:
                            new = save(con, item, body, "cloud", rev)
                            mark(con, item, remote, new["rev"])
                    con.execute("UPDATE cloud_account SET cursor=max(cursor,?) WHERE account=?",
                                (int(row["seq"]), self.account))
            if len(rows) < 4:
                return

    def push(self):
        with database() as con:
            con.execute("BEGIN")
            if not con.execute("SELECT 1 FROM cloud_account WHERE account=?", (self.account,)).fetchone():
                raise SyncError("account-mismatch")
            dirty = con.execute("""SELECT j.*,coalesce(m.remote,0) base FROM journal j
                LEFT JOIN cloud_items m USING(scope,kind,name)
                WHERE j.rev > coalesce(m.local,0) AND m.pending IS NULL AND
                j.rev=(SELECT max(rev) FROM journal WHERE scope=j.scope AND kind=j.kind AND name=j.name)
                ORDER BY j.rowid LIMIT 8""").fetchall()
        for row in dirty:
            item = (row["scope"], row["kind"], row["name"])
            body = validate_item(item, row["body"])
            try:
                result = self.request("write", key=list(item), body=body, expect=row["base"])
            except SyncError as error:
                if str(error) != "conflict":
                    raise
                self.pull()
                continue
            with database(True) as con:
                if not con.execute("SELECT 1 FROM cloud_account WHERE account=?", (self.account,)).fetchone():
                    raise SyncError("account-mismatch")
                if mapping(con, item)["remote"] <= row["base"]:
                    mark(con, item, result["revision"], row["rev"])
        return len(dirty)

    def cycle(self):
        self.pull()
        while self.push() == 8:
            time.sleep(7)
        return status()

    def office_list(self, key=None):
        after = "0"
        found = []
        while True:
            rows = self.request("pull", office=True, after=after)["items"]
            for row in rows:
                after = row["seq"]
                if key and tuple(row["key"]) == key:
                    return row
                found.append({"key": row["key"], "revision": row["revision"], "removed": not row["body"]})
            if len(rows) < 4:
                return found if not key else None

    def publish(self, item, expect, local):
        if item[0] != GLOBAL or item[1] == "handoff":
            raise SyncError("private-case")
        with database() as con:
            con.execute("BEGIN")
            if not con.execute("SELECT 1 FROM cloud_account WHERE account=?", (self.account,)).fetchone():
                raise SyncError("account-mismatch")
            row = latest(con, item)
            if not row or row["rev"] != local:
                raise SyncError("local-changed")
            body = validate_item(item, row["body"])
        return self.request("write", office=True, key=list(item), body=body, expect=expect)


def status(detail=False):
    with database(True) as con:
        init(con)
        rows = con.execute("SELECT scope,kind,name,remote FROM cloud_items WHERE pending IS NOT NULL").fetchall()
        return {"state": "review" if rows else ("idle" if detail else "synced"), "pending": len(rows),
                **({"items": [dict(r) for r in rows]} if detail else {})}


def resolve(item, action, remote, local):
    with database(True) as con:
        init(con)
        meta = mapping(con, item)
        body = meta["pending"]
        if body is None or meta["remote"] != remote:
            raise SyncError("remote-changed")
        row = latest(con, item)
        rev = row["rev"] if row else 0
        if action == "review":
            return {"remote": remote, "local": rev, "digest": digest(body), "body": body}
        if local != rev:
            raise SyncError("local-changed")
        if action == "keep":
            if not row:
                mark(con, item, remote, 0)
                return {"state": "skipped"}
            mark(con, item, remote, -1)
            return {"state": "queued"}
        if item[1] != "skill":
            new = save(con, item, body, "cloud", rev)
            mark(con, item, remote, new["rev"])
            return new
    # Only an explicit accept of the reviewed immutable revision can install a skill.
    with tempfile.TemporaryDirectory() as tmp:
        stage(Path(tmp), body, item[2])
        result = manage(SimpleNamespace(name=item[2], action="publish", source=Path(tmp),
                                        agent="cloud", expect=rev, remote=remote))
    return result


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def credentials(pipe):
    if pipe:
        if sys.stdin.isatty():
            raise SyncError("protected-pipe-required")
        return sys.stdin.buffer.readline(32768).decode("ascii").strip()
    if sys.platform == "darwin":
        import subprocess
        result = subprocess.run(["osascript", "-e",
            'text returned of (display dialog "JuriSupport MCP 토큰" default answer "" with hidden answer)'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return result.stdout.decode("utf-8").strip() if result.returncode == 0 else ""
    from tkinter import Tk, simpledialog
    root = Tk()
    root.withdraw()
    try:
        return simpledialog.askstring("JuriSupport", "MCP 토큰을 입력하세요. 저장하지 않습니다.",
                                      parent=root, show="*") or ""
    finally:
        root.destroy()


def watch(transport, enable):
    delay = 2
    while True:
        try:
            replica = Replica(transport, enable)
            emit(replica.cycle())
            delay = 2
            with ThreadPoolExecutor(max_workers=1) as pool:
                while True:
                    wait = pool.submit(replica.request, "wait", after=replica.cursor())
                    while not wait.done():
                        try:
                            wait.result(timeout=1)
                        except WaitTimeout:
                            if replica.push():
                                emit(status())
                    wait.result()
                    emit(replica.cycle())
        except (OSError, http.client.HTTPException, SyncError) as exc:
            if isinstance(exc, SyncError) and str(exc) not in ("http-429","http-500","http-502","http-503","http-504"):
                raise
            emit({"state": "offline"})
            time.sleep(delay)
            delay = min(60, delay * 2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["watch","sync","pending","review","accept","keep",
                                     "office-list","office-read","office-share"])
    p.add_argument("--enable", action="store_true", help="이 계정과 로컬 DB 연결 및 기존 항목 동기화")
    p.add_argument("--token-stdin", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--kind", default="memory", choices=["memory","handoff","skill"])
    p.add_argument("--case")
    p.add_argument("--name")
    p.add_argument("--remote", type=int)
    p.add_argument("--local", type=int)
    args = p.parse_args()
    if args.action == "pending":
        return status(True)
    if args.action not in ("watch","sync","office-list") and not args.name:
        raise SyncError("missing-name")
    item = (label(args.case) if args.case is not None else GLOBAL, args.kind, label(args.name) if args.name else "")
    if args.action in ("review","accept","keep"):
        return resolve(item, args.action, args.remote, args.local)
    api = Transport(credentials(args.token_stdin))
    if args.action == "watch":
        return watch(api, args.enable)
    replica = Replica(api, args.enable)
    if args.action == "sync":
        return replica.cycle()
    if args.action == "office-share":
        if args.remote is None or args.local is None:
            raise SyncError("missing-revision")
        return replica.publish(item, args.remote, args.local)
    return replica.office_list(item if args.name else None)


if __name__ == "__main__":
    if os.name != "nt":
        os.umask(0o077)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        emit(main())
    except SyncError as exc:
        emit({"state": str(exc)})
        sys.exit(1)
    except Exception:
        emit({"state": "sync-failed"})
        sys.exit(1)
