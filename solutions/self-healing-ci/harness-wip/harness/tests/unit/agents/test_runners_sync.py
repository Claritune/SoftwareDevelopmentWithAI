"""Runners, generated definitions and `heal agents sync`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from heal.agents.gateway import accept, build_tasks
from heal.agents.registry import AGENTS, DEFINITIONS_DIR, definition_files
from heal.agents.runners.api_stub import ApiRunner
from heal.agents.runners.claude_code import ClaudeCodeRunner, pending_dispatches
from heal.agents.sync import BEGIN_MARK, END_MARK, sync
from heal.contracts.interfaces import AgentRunner
from heal.contracts.models import AgentName, StepName
from heal.core.errors import ConfigError, NotImplementedYet

from .conftest import Env, analyst_outputs

# -- definitions --------------------------------------------------------------------------


def test_every_agent_has_a_definition():
    assert set(AGENTS) == set(AgentName)
    for a in AgentName:
        d = DEFINITIONS_DIR / a.value
        assert (d / "role.md").read_text().startswith(f"# heal-{a.value}\n")
        json.loads((d / "task.schema.json").read_text())
        json.loads((d / "output.schema.json").read_text())


def test_schema_files_match_the_models():
    """Regenerate with `uv run --project harness python -m heal.agents.registry`."""
    for rel, text in definition_files().items():
        assert (DEFINITIONS_DIR / rel).read_text() == text, rel
    assert definition_files() == definition_files()


# -- runners --------------------------------------------------------------------------------


def test_claude_code_dispatch(env: Env):
    (task, *_) = build_tasks(StepName.ANALYZE, env.run, env.cfg)
    runner = ClaudeCodeRunner()
    assert isinstance(runner, AgentRunner)
    d = runner.dispatch(task, Path("runs/x/agent/tasks/analyze-build.json"))
    assert d.subagent == "heal-build-analyst" and d.agent is AgentName.BUILD_ANALYST
    assert d.message == ("run subagent heal-build-analyst on task runs/x/agent/tasks/analyze-build.json "
                         f"(writes runs/{env.run.run_id}/agent/out/analyze-build.json)")


def test_pending_dispatches_follow_state(env: Env):
    assert pending_dispatches(env.run) == []  # ANALYZE still pending
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    assert [d.subagent for d in pending_dispatches(env.run)] == [
        "heal-build-analyst", "heal-runtime-analyst", "heal-test-analyst"]
    outs = analyst_outputs()
    outs["analyze-test"]["findings"].pop()
    for tid, data in outs.items():
        env.write_out(env.run.output(tid), data)
    accept(StepName.ANALYZE, env.run, env.cfg, env.git)
    (d,) = pending_dispatches(env.run)  # only the rejected one
    assert d.task_id == "analyze-test" and d.task_path == f"runs/{env.run.run_id}/agent/tasks/analyze-test.json"


def test_rejected_task_dispatch_mentions_rejection(env: Env):
    build_tasks(StepName.ANALYZE, env.run, env.cfg)
    accept(StepName.ANALYZE, env.run, env.cfg, env.git)  # all missing -> rejected
    tasks = build_tasks(StepName.ANALYZE, env.run, env.cfg)
    d = ClaudeCodeRunner().dispatch(tasks[0], Path("t.json"))
    assert "address runs/" in d.message and "analyze-build.rejected.md" in d.message


def test_api_runner_is_a_stub(env: Env):
    (task, *_) = build_tasks(StepName.ANALYZE, env.run, env.cfg)
    with pytest.raises(NotImplementedYet, match="API agent host is not implemented"):
        ApiRunner().dispatch(task, Path("t.json"))


# -- sync ------------------------------------------------------------------------------------


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_sync_writes_heal_files_only_and_is_deterministic(env: Env):
    ws = env.cfg.paths
    dev = ws.claude_dir / "agents" / "dev-agents.md"
    dev.parent.mkdir(parents=True)
    dev.write_text("---\nname: dev-agents\n---\nmine\n")
    other_cmd = ws.claude_dir / "commands" / "mine.md"
    other_cmd.parent.mkdir(parents=True)
    other_cmd.write_text("keep")
    written = sync(env.cfg)
    first = _snapshot(ws.claude_dir)
    assert sync(env.cfg) == written
    assert _snapshot(ws.claude_dir) == first
    assert dev.read_text() == "---\nname: dev-agents\n---\nmine\n" and other_cmd.read_text() == "keep"
    names = sorted(p.name for p in written)
    assert names == sorted(["CLAUDE.md"] + [f"heal-{a.value}.md" for a in AgentName]
                           + [f"heal-{s}.md" for s in ("analyze", "triage", "repro", "fix", "review", "cycle")])
    assert all(p.name.startswith("heal-") for p in written if p.name != "CLAUDE.md")


def _frontmatter(path: Path) -> dict:
    text = path.read_text()
    assert text.startswith("---\n")
    return yaml.safe_load(text.split("---\n")[1])


def test_generated_agent_files(env: Env):
    sync(env.cfg)
    agents = env.cfg.paths.claude_dir / "agents"
    fm = _frontmatter(agents / "heal-fixer.md")
    assert fm["name"] == "heal-fixer" and fm["tools"] == "Read, Grep, Glob, Edit, Write, Bash"
    assert "heal propose" in fm["description"]
    fm = _frontmatter(agents / "heal-triage-lead.md")
    assert fm["tools"] == "Read, Grep, Glob, Write, Bash"
    body = (agents / "heal-runtime-analyst.md").read_text()
    assert "# heal-runtime-analyst" in body and "## Rules for every heal agent" in body
    assert "Never run git, cmake, ctest" in body


def test_cycle_command(env: Env):
    sync(env.cfg)
    text = (env.cfg.paths.claude_dir / "commands" / "heal-cycle.md").read_text()
    assert _frontmatter(env.cfg.paths.claude_dir / "commands" / "heal-cycle.md")["description"]
    assert "uv run --project harness heal next" in text
    assert "At most 2 retries per step" in text
    assert "selection.yaml" in text and "never run `heal integrate` yourself" in text
    repro = (env.cfg.paths.claude_dir / "commands" / "heal-repro.md").read_text()
    assert "uv run --project harness heal repro" in repro and "heal accept repro" in repro


def test_claude_md_section_preserves_other_content(env: Env):
    md = env.cfg.paths.claude_md
    md.write_text("# My rules\n\nkeep me\n")
    sync(env.cfg)
    text = md.read_text()
    assert text.startswith("# My rules\n\nkeep me\n\n" + BEGIN_MARK)
    assert text.rstrip().endswith(END_MARK)
    md.write_text(text.replace(END_MARK, END_MARK + "\n\n## After\nalso keep\n").replace("Roles:", "OLD Roles:"))
    sync(env.cfg)
    text2 = md.read_text()
    assert "also keep" in text2 and "OLD Roles:" not in text2 and text2.count(BEGIN_MARK) == 1
    sync(env.cfg)
    assert md.read_text() == text2


def test_claude_md_created_when_missing(env: Env):
    sync(env.cfg)
    assert env.cfg.paths.claude_md.read_text().startswith(BEGIN_MARK)


def test_sync_rejects_unknown_target(env: Env):
    with pytest.raises(ConfigError):
        sync(env.cfg, "copilot")
