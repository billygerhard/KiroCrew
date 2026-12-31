"""The ``publish_branch`` tool: publish one named branch, with no shell.

A shell ``git push`` is the wrong path on backends whose permission title wraps
the command in backticks. The publish floor reads that title as command
substitution and refuses the call before it can see the branch. This tool never
builds a shell command. The caller passes a repo path, a remote name, and a
branch; the handler checks the same publish floor on the literal
``git push [flags] <remote> <branch>`` (the path stays out of that string,
because a space in it would split the wrong way), then runs ``git`` from an
argument list.

The floor is unchanged. A protected branch, a refspec, a wildcard, a mirror,
and anything the floor cannot verify are refused here and never executed.
``-u`` and ``--force-with-lease`` are the only optional flags, and both are
no-value options the floor already models. Env is inherited so ``SSH_AUTH_SOCK``
and ``GIT_SSH`` survive; stdin is closed so a missing credential fails instead
of prompting.

Handlers reach shared plumbing as attributes of ``mcp_core`` so a test that
rebinds one still intercepts.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from kiro_crew import mcp_core
from kiro_crew.mcp_tools.catalog.git_publish import schemas  # noqa: F401
from kiro_crew.platform_compat import run_killing_tree_on_timeout
from kiro_crew.security.argv_floor_git import _git_publish_floor_tags
from kiro_crew.security.paths import sensitive_path_refusal
from kiro_crew.security.redaction import redact_credentials
from kiro_crew.subprocess_utf8 import UTF8_TEXT
from kiro_crew.validation import (
    GIT_PUSH_SCHEMA,
    ValidationError,
    is_valid_followup_branch,
    validate_tool_args,
)

_PROBE_TIMEOUT_S = 30.0
# A repo's own pre-push hook runs inside this: a type check and every test took 4 min 20 s on a busy Mac.
_PUSH_TIMEOUT_S = 900.0
_CAPTURE_CAP = 64 * 1024
_REPLY_CAP = 16 * 1024


def _audit(session_key: str, outcome: str, remote: str, branch: str, **extra: Any) -> None:
    metadata: dict[str, Any] = {"remote": remote, "branch": branch, **extra}
    try:
        mcp_core.sel().log_tool_invocation(
            session_key=session_key,
            source="mcp",
            tool_name="publish_branch",
            tool_kind="execute",
            outcome=outcome,
            metadata=metadata,
        )
    except Exception:
        return


def _reply(text: str) -> str:
    """Redact credentials, then keep the reply inside the cap (the tail survives)."""
    redacted, _warnings = redact_credentials(text)
    if len(redacted) <= _REPLY_CAP:
        return redacted
    note = "[output truncated]\n"
    return note + redacted[-(_REPLY_CAP - len(note)) :]


def _failed(text: str) -> str:
    body = _reply(text).lstrip()
    return body if body.startswith("Error:") else f"Error: {body}"


def _git(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str] | str:
    """Run one fixed-shape git argv. No shell. Inherited env. Closed stdin."""
    try:
        # In a session of its own, so a timeout ends the hook's tests too: left running,
        # they slow the retry that follows and the push may still land unseen.
        return run_killing_tree_on_timeout(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            start_new_session=True,
            **UTF8_TEXT,
        )
    except subprocess.TimeoutExpired:
        return (
            f"Error: publish_branch timed out after {timeout:.0f} s and stopped git and its hooks. "
            "Read the remote branch before a retry."
        )
    except FileNotFoundError:
        return "Error: publish_branch could not run git."
    except OSError as exc:
        return _failed(f"publish_branch could not run git: {type(exc).__name__}: {exc}")


def _floor_command(remote: str, branch: str, *, set_upstream: bool, force_with_lease: bool) -> str:
    """The publish the floor judges. The repo path is not in it."""
    parts = ["git", "push"]
    if set_upstream:
        parts.append("-u")
    if force_with_lease:
        parts.append("--force-with-lease")
    parts.extend((remote, branch))
    return " ".join(parts)


def _repo_dir(repo: str) -> tuple[Path | None, str]:
    reason = sensitive_path_refusal(repo)
    if reason:
        return None, f"Error: {reason}"
    try:
        resolved = Path(repo).resolve(strict=True)
    except (OSError, RuntimeError):
        return None, "Error: repo does not exist or could not be resolved."
    if not resolved.is_dir():
        return None, "Error: repo must be a directory."
    if str(resolved) != repo:
        reason = sensitive_path_refusal(str(resolved))
        if reason:
            return None, f"Error: {reason}"
    return resolved, ""


def _streams(proc: subprocess.CompletedProcess[str]) -> str:
    # The end of each: git says there whether the push landed, after all the hook printed.
    out = (proc.stdout or "")[-_CAPTURE_CAP:]
    err = (proc.stderr or "")[-_CAPTURE_CAP:]
    return out + err


def publish_branch(name: str, args: dict[str, Any]) -> str:
    try:
        args = validate_tool_args(args, GIT_PUSH_SCHEMA)
    except ValidationError as exc:
        return f"Error: {exc}"

    session_key, refusal = mcp_core.require_strict_session_key(
        "Error: publish_branch requires an established session. A sub-agent with no "
        "session of its own asks the parent session to publish."
    )
    if refusal:
        return refusal

    remote = str(args.get("remote") or "")
    branch = str(args.get("branch") or "")
    set_upstream = bool(args.get("set_upstream"))
    force_with_lease = bool(args.get("force_with_lease"))
    if not remote:
        return "Error: remote must be a remote name, not a URL."
    if not is_valid_followup_branch(branch):
        _audit(session_key, "denied", remote, branch, reason="branch-name")
        return "Error: branch is not a name git will accept."

    # The floor lowercases. The push below keeps the caller's spelling.
    command = _floor_command(
        remote, branch, set_upstream=set_upstream, force_with_lease=force_with_lease
    )
    tags = _git_publish_floor_tags(command.lower())
    if tags:
        _audit(session_key, "denied", remote, branch, tags=sorted(tags))
        names = ", ".join(sorted(tags))
        return (
            f"Error: publish_branch refused ({names}). "
            "A protected branch stays refused; ask the user instead of another command."
        )

    resolved, path_error = _repo_dir(str(args.get("repo") or ""))
    if path_error or resolved is None:
        _audit(session_key, "denied", remote, branch, reason="repo")
        return path_error or "Error: repo must be a directory."

    flags: list[str] = []
    if set_upstream:
        flags.append("-u")
    if force_with_lease:
        flags.append("--force-with-lease")
    probe = _git(
        ["git", "-C", str(resolved), "rev-parse", "--is-inside-work-tree"],
        _PROBE_TIMEOUT_S,
    )
    if isinstance(probe, str):
        _audit(session_key, "error", remote, branch, step="rev-parse")
        return probe
    if probe.returncode != 0 or (probe.stdout or "").strip() != "true":
        _audit(session_key, "error", remote, branch, step="rev-parse")
        detail = _streams(probe).strip() or "not a git worktree"
        return _failed(f"repo is not a git worktree: {detail}")

    pushed = _git(
        ["git", "-C", str(resolved), "push", *flags, remote, branch],
        _PUSH_TIMEOUT_S,
    )
    if isinstance(pushed, str):
        _audit(session_key, "error", remote, branch, step="push")
        return pushed
    body = _streams(pushed).strip()
    if pushed.returncode != 0:
        _audit(session_key, "error", remote, branch, returncode=pushed.returncode)
        return _failed(body or f"publish exited {pushed.returncode}")
    _audit(
        session_key,
        "success",
        remote,
        branch,
        set_upstream=set_upstream,
        force_with_lease=force_with_lease,
    )
    if not body:
        body = f"pushed {remote} {branch}"
    return _reply(body)


HANDLERS: dict[str, Callable[[str, dict[str, Any]], str]] = {
    "publish_branch": publish_branch,
}
