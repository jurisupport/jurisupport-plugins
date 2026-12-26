"""Version and reconcile explicitly selected personal skills across local hosts."""
import contextlib
import json
import os
from pathlib import Path
import re
import tempfile

from shared import GLOBAL, HOME, checked, database, latest, public, save

RESERVED = {"case-records", "court-forms", "clean-legal-db", "beopgoeul-search",
            "law-forms", "lbox-guide", "legal-books", "ecfs"}

MAX_BYTES = 1024 * 1024
EXTENSIONS = {".md", ".txt", ".json", ".yaml", ".yml", ".py", ".js", ".sh", ".ps1"}


def locations(name):
    # Codex and Antigravity both discover the Agent Skills global directory.
    return (HOME / "skills" / name,
            Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "skills" / name,
            Path.home() / ".agents" / "skills" / name)


def reject_link(path):
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError(f"링크는 공유하지 않습니다: {path.name}")


def snapshot(directory, name):
    reject_link(directory)
    if not directory.is_dir():
        raise ValueError("스킬 디렉터리가 없습니다")
    files = {}
    size = 0
    for f in directory.rglob("*"):
        reject_link(f)
        if f.name.startswith(".") or f.name in ("__pycache__", "node_modules"):
            raise ValueError("숨김 파일과 캐시를 제외한 별도 스킬 폴더를 지정하세요")
        if f.is_dir():
            continue
        if (not f.is_file() or f.suffix.lower() not in EXTENSIONS or
                f.stem.lower() in {"credentials", "auth", "token", "secrets", "claude"}):
            raise ValueError("지원하지 않는 파일 또는 개인 설정 파일")
        size += f.stat().st_size
        if size > MAX_BYTES or len(files) >= 100:
            raise ValueError("스킬 크기 제한 초과")
        content = f.read_bytes().decode("utf-8")
        if content:
            checked(content, MAX_BYTES)
        files[f.relative_to(directory).as_posix()] = [content, bool(f.stat().st_mode & 0o100) if os.name == "posix" else False]
    text = files.get("SKILL.md", [""])[0].replace("\r\n", "\n")
    header, sep, body = text.partition("\n---\n")
    if (not header.startswith("---\n") or not sep or not body.strip()
            or not re.search(r"^name: +" + re.escape(name) + r" *$", header, re.M)
            or not re.search(r"^description: +\S", header, re.M)):
        raise ValueError("SKILL.md의 name, description 및 본문을 확인하세요")
    if len(body.strip().encode()) > 24000:
        raise ValueError("Antigravity 본문 한도 24000바이트 초과")
    return json.dumps(files, ensure_ascii=False, sort_keys=True)


def stage(directory, payload, name):
    # Re-validate paths even when restoring from local history.
    files = json.loads(payload)
    for relative, (content, executable) in files.items():
        if not re.fullmatch(r"[\w. /-]+", relative) or any(
                part in ("", ".", "..") for part in relative.split("/")):
            raise ValueError("부적합한 스킬 경로")
        f = directory / relative
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("xb") as stream:
            stream.write(content.encode())
        if executable and os.name == "posix":
            f.chmod(0o700)
    if snapshot(directory, name) != payload:
        raise ValueError("복사 검증 실패")


def manage(args):
    name = args.name
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", name) or name.split("-")[0] in {
            "con", "prn", "aux", "nul", *("com%d" % n for n in range(1, 10)),
            *("lpt%d" % n for n in range(1, 10))}:
        raise ValueError("개인 스킬 이름은 영문 소문자로 시작하고 숫자·하이픈만 추가 가능")
    if name in RESERVED or (Path(__file__).resolve().parents[1] / name / "SKILL.md").is_file():
        raise ValueError("기본 플러그인 스킬과 이름이 겹칩니다")
    item = (GLOBAL, "skill", name)
    if args.action == "history":
        with database() as con:
            if con is None:
                return []
            return [public(r) for r in con.execute(
                "SELECT * FROM journal WHERE scope=? AND kind=? AND name=? ORDER BY rev DESC", item)]
    roots = locations(name)
    if len({p.resolve() for p in roots}) != len(roots):
        raise ValueError("같은 경로를 중복으로 사용할 수 없습니다")
    for p in roots:
        reject_link(p.parent.parent)
        reject_link(p.parent)
        reject_link(p)
    for other in (Path.home() / ".gemini/config/skills" / name,
                  Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "skills" / name):
        if other.exists() and other.resolve() not in {p.resolve() for p in roots}:
            raise ValueError("기존 호스트 전용 스킬과 충돌합니다. 다른 이름을 사용하세요")
    with contextlib.ExitStack() as stack:
        undo = []
        try:
            with database(True) as con:
                old = latest(con, item)
                base = old["body"] if old else None
                current = {p: snapshot(p, name) if p.exists() else None for p in roots}
                edits = set(current.values()) - {base, None}
                if args.action == "publish" and args.source:
                    payload = snapshot(args.source, name)
                elif args.action == "sync" and old and len(edits) <= 1:
                    payload = next(iter(edits), base)
                elif args.action == "restore" and args.revision:
                    row = con.execute("SELECT body FROM journal WHERE scope=? AND kind=? AND name=? AND rev=?",
                                      (*item, args.revision)).fetchone()
                    if not row:
                        raise ValueError("없는 스킬 버전")
                    payload = row["body"]
                else:
                    raise ValueError("대상 버전·원본 누락 또는 여러 사본의 편집 충돌")
                if edits - {payload}:
                    raise ValueError("다른 사본의 수정 발견. 병합 후 다시 시도하세요")
                result = save(con, item, payload, args.agent, args.expect)
                if getattr(args, "remote", None) is not None:
                    updated = con.execute("""UPDATE cloud_items SET pending=NULL,local=?
                        WHERE scope=? AND kind=? AND name=? AND remote=? AND pending=?""",
                        (result["rev"], *item, args.remote, payload))
                    if updated.rowcount != 1:
                        raise ValueError("검토한 원격 버전이 바뀌었습니다")
                for target, before in current.items():
                    if before == payload:
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(
                        dir=target.parent, prefix=".jurisupport-")))
                    replacement = tmp / "new"
                    replacement.mkdir()
                    stage(replacement, payload, name)
                    if before is not None:
                        if snapshot(target, name) != before:
                            raise ValueError("설치 도중 수정됨")
                        target.rename(tmp / "old")
                    elif target.exists() or target.is_symlink():
                        raise ValueError("설치 도중 경로가 생성됨")
                    undo.append((target, tmp))
                    replacement.rename(target)
                result["updated"] = len(undo)
                result["locations"] = [str(p) for p in roots]
                return result
        except BaseException:
            for target, tmp in reversed(undo):
                if not (tmp / "new").exists():
                    target.rename(tmp / "new")
                if (tmp / "old").exists():
                    (tmp / "old").rename(target)
            raise
