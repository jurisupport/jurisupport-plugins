"""Stage the distributable plugin, excluding local playbooks, credentials and caches."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parents[1] / "plugins" / "jurisupport"


def install():
    agy = shutil.which("agy")
    if not agy:
        raise SystemExit("Antigravity CLI (agy)가 필요합니다. 설치 후 PATH를 확인하세요.")
    with tempfile.TemporaryDirectory(prefix="jurisupport-agy-") as temp:
        folder = Path(temp) / "jurisupport"
        for part in (".antigravity-plugin", "skills", "tools", "references", "schemas", "templates", "docs"):
            root = SOURCE / part
            if root.is_symlink():
                raise SystemExit("링크된 패키지 폴더는 설치할 수 없습니다.")
            for f in root.rglob("*"):
                rel = f.relative_to(root)
                if any(p.startswith(".") or p in ("__pycache__", "node_modules", "venv") for p in rel.parts):
                    continue
                if f.is_symlink() or not f.is_file() or f.suffix.lower() not in {
                        ".md", ".py", ".json", ".csv", ".html", ".js", ".txt"}:
                    continue
                if f.stem.lower() in {"claude", "credentials", "secrets", "auth", "token", "playbook"}:
                    continue
                target = folder / part / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, target)
        for name in ("CLAUDE.md.example", "README.md"):
            if not (SOURCE / name).is_symlink():
                shutil.copy2(SOURCE / name, folder / name)
        report = subprocess.run([agy, "plugin", "validate", str(folder), "--strict", "--json"],
                                stdout=subprocess.PIPE, check=True)
        count = len(list((SOURCE / "skills").glob("*/SKILL.md")))
        if not count or json.loads(report.stdout)["components"]["skills"] != count:
            raise SystemExit("Antigravity 스킬 인식 수가 다릅니다.")
        subprocess.run([agy, "plugin", "install", str(folder)], check=True)


if __name__ == "__main__":
    install()
