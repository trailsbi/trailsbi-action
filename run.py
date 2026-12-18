"""Runs trailsbi diff between the pull request's base and this checkout. Used by action.yml."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

env = os.environ
workspace = Path(env.get("GITHUB_WORKSPACE", ".")).resolve()
project = env.get("PROJECT", ".").strip() or "."
base = env.get("BASE", "").strip()
suffix = "" if project in (".", "./") else "-" + re.sub(r"[^A-Za-z0-9._-]+", "-", project).strip("-")
folder = Path(env.get("RUNNER_TEMP", "/tmp")) / ("trailsbi" + suffix)
folder.mkdir(parents=True, exist_ok=True)


def output(**values):
    with open(env.get("GITHUB_OUTPUT", os.devnull), "a", encoding="utf-8") as out:
        out.writelines(f"{key}={value}\n" for key, value in values.items())


def git(*args):
    return subprocess.run(["git", "-C", str(workspace), *args], capture_output=True, text=True, check=False)


def stop(code, message, note=""):
    print(f"::error::{message}" if code else message)
    (folder / "note.md").write_text(note or message, encoding="utf-8")
    output(**{"exit-code": code, "folder": folder, "suffix": suffix, "broken": 0})
    sys.exit(0)  # the last step of action.yml passes or fails, after the comment


if not base:
    stop(2, "No commit to compare with: run this on pull_request, or give base.")
if git("cat-file", "-e", base + "^{commit}").returncode:
    fetched = git("fetch", "--no-tags", "--quiet", "--depth=1", "origin", base)
    if fetched.returncode:
        stop(2, f"Couldn't fetch the base commit {base}: {fetched.stderr.strip()}")
before = folder / "base"
if not before.exists():
    added = git("worktree", "add", "--detach", "--quiet", str(before), base)
    if added.returncode:
        stop(2, f"Couldn't check out the base commit {base}: {added.stderr.strip()}")

old, new = before / project, workspace / project
if not new.exists():
    stop(2, f"There is no {project} in this checkout.")
if not old.exists():
    stop(
        0,
        f"{project} is new in this pull request: there is nothing to compare it with yet.",
    )

command = [
    sys.executable,
    "-m",
    "trailsbi",
    "diff",
    str(old),
    str(new),
    "--html",
    "--md",
    "--json",
    "-o",
    str(folder / "impact"),
]
if env.get("FAIL_ON", "").strip():
    command += ["--fail-on", env["FAIL_ON"].strip()]
run = subprocess.run(command, stderr=subprocess.PIPE, text=True, encoding="utf-8", check=False)
sys.stderr.write(run.stderr)
(folder / "stderr.txt").write_text(run.stderr, encoding="utf-8")

broken = 0
try:
    summary = json.loads((folder / "impact.json").read_text(encoding="utf-8")).get("summary", {})
    broken = sum((summary.get("broken") or {}).values())
except (OSError, ValueError, AttributeError, TypeError):
    pass
md = folder / "impact.md"
if md.exists():
    with open(env.get("GITHUB_STEP_SUMMARY", os.devnull), "a", encoding="utf-8") as out:
        out.write(md.read_text(encoding="utf-8") + "\n")
output(
    **{
        "exit-code": run.returncode,
        "folder": folder,
        "suffix": suffix,
        "broken": broken,
    }
)
