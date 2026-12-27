#!/usr/bin/env python3
"""Opt-in three-CLI integration check in a disposable macOS/Linux profile. No model prompts."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if os.name != "posix":
    raise SystemExit("Use the Windows unit tests. This smoke test relies on HOME isolation.")
for tool in ("claude", "codex", "agy", "bash"):
    if not shutil.which(tool):
        raise SystemExit(f"missing CLI: {tool}")

with tempfile.TemporaryDirectory(prefix="shared workspace ") as temp:
    home = Path(temp).resolve()
    repo = home / "repo"
    (home / ".codex").mkdir()
    env = dict(HOME=str(home), PATH=os.environ["PATH"], LANG="en_US.UTF-8",
               CLAUDE_CONFIG_DIR=str(home / ".claude"), CODEX_HOME=str(home / ".codex"),
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", NO_COLOR="1")
    for part in [".agents/plugins", ".claude-plugin", "lib", "plugins/jurisupport"]:
        shutil.copytree(ROOT / part, repo / part, ignore=shutil.ignore_patterns(
            "CLAUDE.md", "__pycache__", "node_modules", "*.env", ".env*", "*.local", ".DS_Store"))
    for part in ("scripts/install_antigravity.py", "install.sh", "uninstall.sh"):
        (repo / part).parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / part, repo / part)
    # Never register another local or third-party plugin in this test.
    for part in (".agents/plugins", ".claude-plugin"):
        path = repo / part / "marketplace.json"
        market = json.loads(path.read_text())
        market["plugins"] = [p for p in market["plugins"] if p["name"] == "jurisupport"]
        path.write_text(json.dumps(market))

    def call(*command, data=""):
        return subprocess.run(list(map(str, command)), cwd=repo, env=env, check=True,
                              input=data, text=True, stdout=subprocess.PIPE).stdout

    plugin = repo / "plugins/jurisupport"
    names = {p.parent.name for p in (plugin / "skills").glob("*/SKILL.md")}
    validated = call("claude", "plugin", "validate", plugin)
    assert names == set(re.findall(r"jurisupport:([a-z-]+)", validated)), validated
    call("claude", "plugin", "marketplace", "add", repo)
    call("claude", "plugin", "install", "jurisupport@jurisupport-plugins")
    assert "jurisupport@jurisupport-plugins" in call("claude", "plugin", "list")
    call("codex", "plugin", "marketplace", "add", repo)
    call("codex", "plugin", "add", "jurisupport@jurisupport-plugins")
    prompt = call("codex", "debug", "prompt-input", "-c", 'model="gpt-6.3-astra"', "test")
    assert names == set(re.findall(r"jurisupport:([a-z-]+)", prompt))
    for _ in range(2):
        call("bash", "install.sh", "--host", "antigravity")
    installed = json.loads(call("agy", "plugin", "list", "--json"))
    assert names == set(next(p for p in installed if p["name"] == "jurisupport")["skills"])
    print(f"Claude / Codex / Antigravity: {len(names)} skills")
    agy = home / ".gemini/config/plugins/jurisupport"
    version = json.loads((plugin / ".codex-plugin/plugin.json").read_text())["version"]
    codex = home / ".codex/plugins/cache/jurisupport-plugins/jurisupport" / version
    claude = home / ".claude/plugins/cache/jurisupport-plugins/jurisupport" / version
    for i, folder in enumerate((claude, codex, agy)):
        out = home / f"advisory candidate {i}"
        sample = folder / "skills/advisory-protocol/assets/opinion-example.json"
        assert (folder / "schemas/advisory-intake.schema.json").is_file()
        assert len(list((folder / "skills/advisory-protocol/presets").glob("*.json"))) == 6
        call(sys.executable, "-I", "-B", folder / "tools/advisory/render_opinion.py", sample, "--out", out)
        scan = json.loads(call(sys.executable, "-I", "-B", folder / "tools/advisory/lint_advisory.py", out / "client.html"))
        assert not scan["issues"] and scan["verdict"] == "REVISE"
    print("Advisory assets, rendering and unreviewed verdict OK")

    def run(folder, *args, data=""):
        script = folder / "skills/shared-workspace/shared.py"
        return json.loads(call(sys.executable, "-I", "-B", script, *args, data=data))

    run(plugin, "put", "style", "--agent", "claude", "--expect", 0, data="판결이라고 쓴다")
    assert run(codex, "context")[0]["body"] == "판결이라고 쓴다"
    handoff = {"done": "draft", "next": "check", "open": "pending", "artifacts": ["draft.md"]}
    run(codex, "put", "brief", "--case", "C001", "--kind", "handoff", "--agent", "codex",
        "--expect", 0, data=json.dumps(handoff))
    assert any(r["body"] == handoff for r in run(agy, "context", "--case", "C001"))
    assert len(run(agy, "context", "--case", "C002")) == 1
    source = home / "sample"
    source.mkdir()
    text = "---\nname: my-shared-test\ndescription: Synthetic test\n---\nTest"
    (source / "SKILL.md").write_text(text)
    run(agy, "skill", "publish", "my-shared-test", "--source", source, "--expect", 0,
        "--agent", "antigravity")
    assert "my-shared-test" in call("codex", "debug", "prompt-input", "test")
    assert (home / ".claude/skills/my-shared-test/SKILL.md").read_text() == text
    call("bash", "uninstall.sh", "--host", "antigravity", "--yes")
    rows = run(codex, "context", "--case", "C001")
    assert {r["kind"] for r in rows} == {"memory", "handoff", "skill"}
    assert not agy.exists()
    print("Shared memory, task handoff, case separation, personal skill and uninstall preservation OK")
