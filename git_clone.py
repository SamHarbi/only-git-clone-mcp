"""Git clone logic, independent of the MCP layer.

Kept separate so it can be tested without the MCP SDK installed.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
from pathlib import Path

REPO_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


class CloneError(Exception):
    """Raised when a repository cannot be cloned."""


def normalize_repo_name(repo_name: str) -> str:
    """Validate and normalize an 'owner/name' identifier."""
    if not isinstance(repo_name, str):
        raise CloneError("repo_name must be a string")

    name = repo_name.strip().rstrip("/")
    if name.endswith(".git"):
        name = name[:-4]

    if not REPO_NAME_RE.match(name) or ".." in name:
        raise CloneError(
            "repo_name must look like 'owner/name' "
            "(no URLs, no spaces, no '..')"
        )
    return name


def _settings() -> dict:
    return {
        "git_binary": os.environ.get("GIT_BINARY", "git"),
        "pat": os.environ.get("PAT", ""),
        "host": os.environ.get("GIT_HOST", "github.com"),
        "clone_root": Path(os.environ.get("CLONE_ROOT", "repos")).expanduser().resolve(),
        "timeout": int(os.environ.get("CLONE_TIMEOUT", "600")),
        "depth": os.environ.get("CLONE_DEPTH", "1"),
    }


def _auth_env(pat: str) -> dict:
    """Environment for git, with the token supplied via GIT_CONFIG_* so it never
    appears in the process argument list."""
    env = dict(os.environ)
    if pat:
        credentials = base64.b64encode(f"x-access-token:{pat}".encode()).decode("ascii")
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.extraheader"
        env["GIT_CONFIG_VALUE_0"] = f"Authorization: Basic {credentials}"
    return env


def _cleanup(destination: Path) -> None:
    if destination.is_dir():
        shutil.rmtree(destination, ignore_errors=True)


def clone_repository(repo_name: str) -> str:
    """Clone `owner/name` from GIT_HOST into CLONE_ROOT and return a message.

    Cloning an already-cloned repository is not an error: the existing path is
    returned instead, which keeps repeated agent calls idempotent.
    """
    settings = _settings()
    name = normalize_repo_name(repo_name)
    owner, repo = name.split("/", 1)

    destination = settings["clone_root"] / owner / repo
    if destination.is_dir() and any(destination.iterdir()):
        return f"Repository {name} is already cloned at {destination}"

    destination.parent.mkdir(parents=True, exist_ok=True)

    url = f"https://{settings['host']}/{name}.git"
    command = [settings["git_binary"], "clone"]
    if settings["depth"] not in ("", "0", "full"):
        command += ["--depth", settings["depth"]]
    command += [url, str(destination)]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=settings["timeout"],
            env=_auth_env(settings["pat"]),
        )
    except FileNotFoundError as exc:
        raise CloneError(f"git binary not found: {settings['git_binary']}") from exc
    except subprocess.TimeoutExpired as exc:
        _cleanup(destination)
        raise CloneError(
            f"git clone timed out after {settings['timeout']}s"
        ) from exc

    if result.returncode != 0:
        _cleanup(destination)
        detail = (result.stderr or result.stdout or "unknown git error").strip()
        raise CloneError(f"git clone failed: {detail}")

    return f"Cloned {name} from {settings['host']} to {destination}"
