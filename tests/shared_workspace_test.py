"""Exercise the public CLI under a disposable OS profile, without accounts or network."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/jurisupport"
CLI = PLUGIN / "skills/shared-workspace/shared.py"


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="공동 작업 ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.env = dict(os.environ, HOME=temp.name, USERPROFILE=temp.name,
                        JURISUPPORT_HOME=str(self.home / ".jurisupport"),
                        CODEX_HOME=str(self.home / ".codex"), CLAUDE_CONFIG_DIR=str(self.home / ".claude"))

    def cli(self, *args, data="", fail=False):
        result = subprocess.run([sys.executable, "-I", "-B", str(CLI), *map(str, args)],
                                input=data.encode(), capture_output=True, env=self.env, cwd=self.home)
        self.assertEqual(result.returncode, int(fail), result.stderr.decode(errors="replace"))
        if fail:
            self.assertNotIn(b"Traceback", result.stderr)
            return result.stderr
        return json.loads(result.stdout)

    def put(self, key, value, *args, rev=0, agent="claude", fail=False):
        return self.cli("put", key, "--agent", agent, "--expect", rev, *args, data=value, fail=fail)

    def test_cases(self):
        self.assertEqual(self.cli("context"), [])
        self.assertFalse((self.home / ".jurisupport").exists())
        self.put("문체", "판결이라고 쓴다")
        self.put("기한", "검토 중", "--case", "법원A 2026가단100")
        self.put("기한", "별도 자료", "--case", "법원B 2026가단100", agent="codex")
        self.assertEqual(len(self.cli("context")), 1)
        a = self.cli("context", "--case", "법원A 2026가단100")
        self.assertEqual({r["body"] for r in a}, {"판결이라고 쓴다", "검토 중"})
        self.assertEqual(self.cli("context", "--case", "법원A 2026가단100", "--query", "별도"), [])
        self.cli("context", "--case", "@office", fail=True)
        if os.name == "posix":
            self.assertEqual((self.home / ".jurisupport/shared.db").stat().st_mode & 0o777, 0o600)

    def test_two_writers(self):
        self.put("선호", "initial")

        def write(agent):
            return subprocess.run([sys.executable, "-I", "-B", str(CLI), "put", "선호", "--agent",
                                   agent, "--expect", "1"], input=agent.encode(), env=self.env,
                                  capture_output=True)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(write, ["codex", "antigravity"]))
        self.assertEqual(sorted(r.returncode for r in results), [0, 1])
        self.assertIn("충돌", next(r.stderr.decode() for r in results if r.returncode))
        self.assertEqual(len(self.cli("history", "선호")), 2)
        self.cli("restore", "선호", "--revision", 1, "--expect", 2, "--agent", "user")
        self.assertEqual(self.cli("context")[0]["body"], "initial")

    def test_handoff(self):
        tag = ("--kind", "handoff")
        scope = (*tag, "--case", "C001")
        work = {"done": "v1", "next": "review", "open": "missing", "artifacts": ["v1.md"]}
        self.put("brief", json.dumps(work), *tag, fail=True)
        self.put("brief", "{}", *scope, fail=True)
        self.put("brief", json.dumps(work), *scope)
        self.assertEqual(self.cli("context", "--case", "C001")[0]["body"], work)
        self.assertEqual(self.cli("context", "--case", "C002"), [])
        packet = json.dumps(self.cli("export", "brief", *scope))
        self.cli("forget", "brief", *scope, "--expect", 1, "--agent", "user")
        self.assertEqual(self.cli("context", "--case", "C001"), [])
        self.assertEqual(len(self.cli("history", "brief", *scope)), 2)
        self.env["JURISUPPORT_HOME"] = str(self.home / "other")
        self.cli("import", "brief", *tag, "--case", "C002", "--expect", 0,
                 "--agent", "user", data=packet, fail=True)
        self.cli("import", "brief", *scope, "--expect", 0, "--agent", "user", data=packet)
        self.assertEqual(self.cli("context", "--case", "C001")[0]["body"], work)

    def test_explicit_file_and_secrets(self):
        f = self.home / "existing.md"
        f.write_text("공동 규칙", encoding="utf8")
        self.put("지침", "", "--file", f)
        self.assertEqual(self.put("규칙", "", "--file", f)["duplicate"], "지침")
        self.assertEqual(f.read_text(encoding="utf8"), "공동 규칙")
        self.put("지침", "변경된 규칙", rev=1)
        self.assertTrue(self.put("두번째", "", "--file", f)["changed"])
        for secret in ("token=synthetic", "비밀번호: test", "api_key: test", "123456-1234567"):
            err = self.put("secret", secret, fail=True)
            self.assertNotIn(secret.encode(), err)
        self.assertEqual(len(self.cli("context")), 2)

    def skill(self, text):
        src = self.home / "source"
        src.mkdir(exist_ok=True)
        (src / "SKILL.md").write_text("---\nname: sample\ndescription: Example\n---\n" + text, encoding="utf8")
        return src

    def test_skills(self):
        src = self.skill("one")
        (src / "refs").mkdir()
        (src / "refs/notes.md").write_text("example")
        script = src / "helper.sh"
        script.write_text("#! /bin/sh\nexit 0\n")
        script.chmod(0o700)
        self.cli("skill", "publish", "sample", "--source", src, "--expect", 0, "--agent", "claude")
        if os.name == "posix":
            self.assertTrue(os.access(self.home / ".agents/skills/sample/helper.sh", os.X_OK))
        files = [self.home / p / "skills/sample/SKILL.md" for p in [".jurisupport", ".claude", ".agents"]]
        self.assertEqual(len(set(f.read_bytes() for f in files)), 1)
        files[2].write_bytes(self.skill("two").joinpath("SKILL.md").read_bytes())
        self.cli("skill", "sync", "sample", "--expect", 1, "--agent", "codex")
        self.assertTrue(all(f.read_text().endswith("two") for f in files))
        self.cli("skill", "restore", "sample", "--expect", 2, "--revision", 1)
        self.assertTrue(all(f.read_text().endswith("one") for f in files))
        self.assertNotIn("body", self.cli("context")[0])
        for i in (0, 1):
            files[i].write_bytes(self.skill(str(i)).joinpath("SKILL.md").read_bytes())
        self.cli("skill", "sync", "sample", "--expect", 3, fail=True)
        self.assertTrue(files[0].read_text().endswith("0"))
        self.assertTrue(files[1].read_text().endswith("1"))
        self.assertEqual(len(self.cli("skill", "history", "sample")), 3)

    def test_unsafe_skill(self):
        for name in ("../outside", "case-index", "sample"):
            self.cli("skill", "publish", name, "--source", self.skill("가" * 8100), "--expect", 0, fail=True)
        src = self.skill("safe")
        (src / ".env").write_text("private")
        self.cli("skill", "publish", "sample", "--source", src, "--expect", 0, fail=True)
        if os.name != "nt":
            (src / ".env").unlink()
            (src / "link.md").symlink_to(src / "SKILL.md")
            self.cli("skill", "publish", "sample", "--source", src, "--expect", 0, fail=True)
        self.assertFalse((self.home / ".claude").exists())

    def test_manifests(self):
        versions = {json.loads((PLUGIN / f".{h}-plugin/plugin.json").read_text(encoding="utf8"))["version"]
                    for h in ["codex", "claude", "antigravity"]}
        self.assertEqual(len(versions), 1)
        for skill in (PLUGIN / "skills").glob("*/SKILL.md"):
            body = skill.read_bytes().split(b"---", 2)[2].strip()
            self.assertLessEqual(len(body), 24000, skill)
        hearing = (PLUGIN / "skills/mock-hearing/SKILL.md").read_text(encoding="utf8")
        for marker in ("resources.md", "checklist.md", "## 진행 조건", "평결이 EXIT"):
            self.assertIn(marker, hearing)


if __name__ == "__main__":
    unittest.main()
