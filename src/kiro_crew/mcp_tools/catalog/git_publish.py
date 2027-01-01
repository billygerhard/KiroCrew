"""Tool declaration of the ``git_publish`` domain of ``kirocrew-core``.

The handler is in :mod:`kiro_crew.mcp_tools.git_publish`, which reads the name here
as its own. This module imports none of it (see the package docstring).
"""

from __future__ import annotations

from typing import Any


def schemas() -> list[dict[str, Any]]:
    """Descriptor for the sanctioned branch publish."""
    return [
        {
            "name": "publish_branch",
            "description": (
                "Publish one branch of one local git worktree to one named remote. "
                "This is the only sanctioned push. Pass the worktree's absolute path, "
                "the remote's name (default origin; a name, never a URL or a path), "
                "and the branch in the repo's own spelling. Optional: set_upstream "
                "(-u) and force_with_lease (--force-with-lease, never a plain force "
                "and never a delete). Do not publish from the shell. Some "
                "backends' tool titles make the destination unverifiable, and the "
                "publish floor then refuses the call. This tool refuses a protected "
                "branch (main, mainline, or master), HEAD, a refspec, a wildcard, "
                "a mirror, and any other destination the publish floor cannot "
                "verify. A protected branch stays refused; ask the user, and do not "
                "look for another command that publishes it."
            ),
            "inputSchema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["repo", "branch"],
                "properties": {
                    "repo": {
                        "type": "string",
                        "maxLength": 4096,
                        "description": (
                            "Absolute path of the git worktree to publish from. "
                            "A scratch worktree under the session scratch dir is allowed."
                        ),
                    },
                    "remote": {
                        "type": "string",
                        "maxLength": 128,
                        "default": "origin",
                        "description": (
                            "Remote name. Defaults to origin. A name only: not a URL "
                            "and not a path."
                        ),
                    },
                    "branch": {
                        "type": "string",
                        "maxLength": 1024,
                        "description": (
                            "The one branch to publish, in the repo's own spelling. "
                            "Not a refspec, not HEAD, and not main, mainline, or master."
                        ),
                    },
                    "set_upstream": {
                        "type": "boolean",
                        "default": False,
                        "description": "Pass -u so the branch tracks that remote.",
                    },
                    "force_with_lease": {
                        "type": "boolean",
                        "default": False,
                        "description": (
                            "Pass --force-with-lease. There is no plain --force "
                            "and no branch delete."
                        ),
                    },
                },
            },
        },
    ]
