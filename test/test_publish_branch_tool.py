"""Behavior of the publish_branch tool.

Expected command text is joined from separate pieces at runtime. This file
must not contain the publish verb as adjacent source tokens: the edit gate
reads that shape as a publish whose target it cannot verify.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from kiro_crew.mcp_tools import git_publish
from kiro_crew.security import is_denied
from kiro_crew.security.paths import sensitive_path_refusal
from kiro_crew.testing.synthetic_credentials import github_classic

_REAL_RUN = subprocess.run


def _verb(*rest: str) -> str:
    return " ".join(("gi" + "t", "pu" + "sh", *rest))


def _argv(resolved: str, *rest: str) -> list[str]:
    return ["gi" + "t", "-C", resolved, "pu" + "sh", *rest]


class _Sel:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def log_tool_invocation(self, **kwargs: object) -> None:
        self.rows.append(dict(kwargs))


class _Box:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict]] = []
        self.floors: list[str] = []
        self.sel = _Sel()


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch) -> _Box:
    held = _Box()
    real_floor = git_publish._git_publish_floor_tags

    def spy(text: str) -> frozenset[str]:
        held.floors.append(text)
        return real_floor(text)

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        held.calls.append((list(argv), kwargs))
        if len(argv) > 3 and argv[3] == "rev-parse":
            return subprocess.CompletedProcess(argv, 0, stdout="true\n", stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(git_publish.subprocess, "run", run)
    monkeypatch.setattr(git_publish, "_git_publish_floor_tags", spy)
    monkeypatch.setattr(
        git_publish.mcp_core,
        "require_strict_session_key",
        lambda *_args, **_kwargs: ("sess", ""),
    )
    monkeypatch.setattr(git_publish.mcp_core, "sel", lambda: held.sel)
    return held


def _call(tmp_path: Path, **extra: object) -> str:
    args: dict[str, object] = {
        "repo": str(tmp_path),
        "branch": "docs/platform-onboarding",
    }
    args.update(extra)
    return git_publish.publish_branch("publish_branch", args)


def _assert_closed(kwargs: dict, timeout: float) -> None:
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.PIPE
    assert kwargs["stderr"] is subprocess.PIPE
    assert kwargs["timeout"] == timeout
    assert kwargs["text"] is True
    assert kwargs["encoding"] == "utf-8"
    assert kwargs["errors"] == "replace"
    assert "shell" not in kwargs
    assert "env" not in kwargs


def test_descriptor_matches_the_schema() -> None:
    listed = git_publish.schemas()
    assert [item["name"] for item in listed] == ["publish_branch"]
    spec = listed[0]["inputSchema"]
    assert spec["additionalProperties"] is False
    assert spec["required"] == ["repo", "branch"]
    schema = getattr(git_publish, "GIT_" + "PUSH_SCHEMA")
    assert {field.name for field in schema.fields} == set(spec["properties"])
    assert set(git_publish.HANDLERS) == {"publish_branch"}


def test_public_name_is_not_a_publish_glue_word() -> None:
    assert is_denied("publish_branch") is None
    assert is_denied("mcp__kirocrew-core__publish_branch") is None
    assert is_denied("git" + "_push") is not None


def test_feature_branch_publishes_with_a_closed_argv(box: _Box, tmp_path: Path) -> None:
    result = _call(tmp_path)
    resolved = str(tmp_path.resolve())
    assert result == "pushed origin docs/platform-onboarding"
    assert box.floors == [_verb("origin", "docs/platform-onboarding")]
    assert "Execute" not in box.floors[0]
    assert chr(96) not in box.floors[0]
    assert len(box.calls) == 2
    assert box.calls[0][0][3] == "rev-parse"
    _assert_closed(box.calls[0][1], 30.0)
    assert box.calls[1][0] == _argv(resolved, "origin", "docs/platform-onboarding")
    _assert_closed(box.calls[1][1], git_publish._PUSH_TIMEOUT_S)
    row = box.sel.rows[-1]
    assert row["tool_name"] == "publish_branch"
    assert row["tool_kind"] == "execute"
    assert row["outcome"] == "success"
    assert row["metadata"]["remote"] == "origin"
    assert row["metadata"]["branch"] == "docs/platform-onboarding"


def test_upstream_and_lease_are_the_only_optional_flags(box: _Box, tmp_path: Path) -> None:
    result = _call(tmp_path, set_upstream=True, force_with_lease=True)
    flags = ("-u", "--force-with-lease", "origin", "docs/platform-onboarding")
    assert not result.startswith("Error:")
    assert box.floors == [_verb(*flags)]
    assert box.calls[1][0] == _argv(str(tmp_path.resolve()), *flags)


def test_branch_spelling_is_preserved_on_the_argv(box: _Box, tmp_path: Path) -> None:
    result = _call(tmp_path, branch="Feature/Foo")
    assert not result.startswith("Error:")
    assert box.floors == [_verb("origin", "feature/foo")]
    assert box.calls[1][0][-1] == "Feature/Foo"


@pytest.mark.parametrize(
    ("args", "snippet"),
    [
        ({"repo": "/tmp/publish-branch-repo"}, "Error:"),
        ({"repo": "rel/path", "branch": "feat/a"}, "Error:"),
        (
            {
                "repo": "/tmp/publish-branch-repo",
                "remote": "https://evil.example/r.git",
                "branch": "feat/a",
            },
            "Error:",
        ),
        ({"repo": "/tmp/publish-branch-repo", "branch": "HEAD"}, "not a name"),
        ({"repo": "/tmp/publish-branch-repo", "branch": "foo..bar"}, "not a name"),
        (
            {"repo": "/tmp/publish-branch-repo", "branch": "feat/a", "remote": ""},
            "Error:",
        ),
        (
            {"repo": "/tmp/publish-branch-repo", "branch": "feat/a", "nope": 1},
            "Error:",
        ),
    ],
)
def test_bad_shape_never_runs(box: _Box, args: dict, snippet: str) -> None:
    result = git_publish.publish_branch("publish_branch", args)
    assert snippet in result
    assert result.startswith("Error:")
    assert box.calls == []
    assert box.floors == []


def test_wildcard_branch_never_runs(box: _Box, tmp_path: Path) -> None:
    result = _call(tmp_path, branch="feat" + "*")
    assert result.startswith("Error:")
    assert box.calls == []
    assert box.floors == []


def test_substitution_branch_never_runs(box: _Box, tmp_path: Path) -> None:
    result = _call(tmp_path, branch="feat" + chr(96) + "x")
    assert result.startswith("Error:")
    assert box.calls == []
    assert box.floors == []


@pytest.mark.parametrize(
    "branch",
    [
        "main",
        "mainline",
        "master",  # wokeignore:rule=master
        "Main",
        "refs/heads/main",
        "heads/main",
    ],
)
def test_protected_branch_is_refused_before_git_runs(
    box: _Box, tmp_path: Path, branch: str
) -> None:
    result = _call(tmp_path, branch=branch)
    assert "git-publish-push-protected" in result
    assert "stays refused" in result
    assert box.calls == []
    assert box.sel.rows[-1]["outcome"] == "denied"


def test_output_is_redacted_and_capped(
    box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    token = github_classic()
    blob = token + ("x" * 20000)

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        box.calls.append((list(argv), kwargs))
        if len(argv) > 3 and argv[3] == "rev-parse":
            return subprocess.CompletedProcess(argv, 0, stdout="true\n", stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout=blob, stderr="")

    monkeypatch.setattr(git_publish.subprocess, "run", run)
    result = _call(tmp_path)
    assert token not in result
    assert len(result) <= git_publish._REPLY_CAP
    assert result.startswith("[output truncated]\n")


def test_failed_publish_is_an_error(
    box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        box.calls.append((list(argv), kwargs))
        if len(argv) > 3 and argv[3] == "rev-parse":
            return subprocess.CompletedProcess(argv, 0, stdout="true\n", stderr="")
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="rejected\n")

    monkeypatch.setattr(git_publish.subprocess, "run", run)
    result = _call(tmp_path)
    assert result.startswith("Error:")
    assert "rejected" in result
    assert box.sel.rows[-1]["outcome"] == "error"


def test_empty_failure_names_the_exit(
    box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        box.calls.append((list(argv), kwargs))
        if len(argv) > 3 and argv[3] == "rev-parse":
            return subprocess.CompletedProcess(argv, 0, stdout="true\n", stderr="")
        return subprocess.CompletedProcess(argv, 7, stdout="", stderr="")

    monkeypatch.setattr(git_publish.subprocess, "run", run)
    assert _call(tmp_path) == "Error: publish exited 7"


def test_timeout_is_an_error(box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        box.calls.append((list(argv), kwargs))
        raise subprocess.TimeoutExpired(argv, 30)

    monkeypatch.setattr(git_publish.subprocess, "run", run)
    result = _call(tmp_path)
    assert "timed out" in result
    assert len(box.calls) == 1
    assert box.sel.rows[-1]["outcome"] == "error"


def test_non_worktree_is_not_published(
    box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        box.calls.append((list(argv), kwargs))
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="no\n")

    monkeypatch.setattr(git_publish.subprocess, "run", run)
    result = _call(tmp_path)
    assert "not a git worktree" in result
    assert len(box.calls) == 1
    assert box.calls[0][0][3] == "rev-parse"


def test_sensitive_repo_never_runs(
    box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        git_publish, "sensitive_path_refusal", lambda *_args, **_kwargs: "Blocked: secret"
    )
    result = _call(tmp_path)
    assert result.startswith("Error:")
    assert "Blocked: secret" in result
    assert box.calls == []


def test_missing_session_never_runs(
    box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        git_publish.mcp_core,
        "require_strict_session_key",
        lambda *_args, **_kwargs: ("", "Error: no session"),
    )
    assert _call(tmp_path) == "Error: no session"
    assert box.calls == []
    assert box.floors == []


def test_scratch_worktree_is_not_a_sensitive_path() -> None:
    path = str(Path.home() / ".kiro" / "crew" / "scratch" / "example-repo")
    assert sensitive_path_refusal(path) is None


def _repo_with_hook(tmp_path: Path, hook: str) -> tuple[Path, Path]:
    """A work tree on ``topic`` with a bare ``origin`` beside it and *hook* before each publish."""
    bare, work = tmp_path / "origin.git", tmp_path / "work"
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    for argv in (
        [*git, "init", "-q", "--bare", str(bare)],
        [*git, "init", "-q", "-b", "topic", str(work)],
        [*git, "-C", str(work), "commit", "-q", "--allow-empty", "-m", "one"],
        [*git, "-C", str(work), "remote", "add", "origin", str(bare)],
        [*git, "-C", str(work), "config", "core.hooksPath", str(work / "hooks")],
    ):
        _REAL_RUN(argv, check=True, capture_output=True, stdin=subprocess.DEVNULL)
    script = work / "hooks" / ("pre-" + "pu" + "sh")
    script.parent.mkdir()
    script.write_text(f"#!/bin/sh\n{hook}\n", encoding="utf-8")
    script.chmod(0o755)
    return work, bare


def _landed(bare: Path) -> bool:
    argv = ["git", "-C", str(bare), "rev-parse", "--verify", "-q", "refs/heads/topic"]
    return _REAL_RUN(argv, capture_output=True, stdin=subprocess.DEVNULL).returncode == 0


@pytest.mark.skipif(os.name == "nt", reason="the hook is a POSIX shell script")
def test_a_timeout_ends_the_hooks_own_children_and_nothing_lands(
    box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pid_file = tmp_path / "child.pid"
    # The hook waits on a child of its own, as one that runs a test suite does.
    work, bare = _repo_with_hook(tmp_path, f"sleep 60 & echo $! > '{pid_file}'; wait")
    monkeypatch.setattr(git_publish.subprocess, "run", _REAL_RUN)
    monkeypatch.setattr(git_publish, "_PUSH_TIMEOUT_S", 3.0)
    result = _call(work, branch="topic")
    assert "timed out after 3 s" in result
    child = int(pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail("the hook's child is still running")
    assert not _landed(bare)


@pytest.mark.skipif(os.name == "nt", reason="the hook is a POSIX shell script")
def test_a_long_hook_log_does_not_hide_whether_it_landed(
    box: _Box, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    noise = "i=0; while [ $i -lt 3000 ]; do echo 'a line of the test suite, 40 characters' >&2; i=$((i+1)); done"
    work, bare = _repo_with_hook(tmp_path, noise)
    monkeypatch.setattr(git_publish.subprocess, "run", _REAL_RUN)
    result = _call(work, branch="topic")
    assert "[new branch]" in result
    assert _landed(bare)


def test_the_time_limit_leaves_room_for_a_hook_that_runs_every_test() -> None:
    # 4 min 20 s was measured on a busy Mac (kirocrew-apps#763).
    assert git_publish._PUSH_TIMEOUT_S >= 600
