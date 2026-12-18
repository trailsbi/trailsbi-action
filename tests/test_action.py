"""Runs the action's two scripts the way action.yml does, on a small Git repository and a fake GitHub API."""

import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

HERE = Path(__file__).parent
ACTION = HERE.parent


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def repository(tmp_path):
    """A repository whose base commit has Shop, and whose next commit renames a column the report uses."""
    repo = tmp_path / "repo"
    shutil.copytree(HERE / "fixtures" / "Shop", repo / "Shop")
    git(repo.parent, "init", "-q", str(repo))
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", ".")
    git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "-qm",
        "base",
    )
    base = git(repo, "rev-parse", "HEAD")
    tmdl = repo / "Shop" / "Shop.SemanticModel" / "definition" / "tables" / "Product.tmdl"
    tmdl.write_text(
        tmdl.read_text(encoding="utf-8").replace("column Category", "column Kind"),
        encoding="utf-8",
    )
    git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "-qam",
        "rename",
    )
    return repo, base


def run(script, tmp_path, **extra):
    out = tmp_path / "output.txt"
    out.write_text("", encoding="utf-8")
    env = {
        **os.environ,
        "RUNNER_TEMP": str(tmp_path / "temp"),
        "GITHUB_OUTPUT": str(out),
    }
    env["GITHUB_STEP_SUMMARY"] = str(tmp_path / "summary.md")
    env.update({k: str(v) for k, v in extra.items()})
    done = subprocess.run(
        [sys.executable, str(ACTION / script)], env=env, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    values = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines() if "=" in line)
    return values, done.stdout


def test_diff_finds_what_breaks_and_fails(tmp_path):
    repo, base = repository(tmp_path)
    values, _ = run(
        "run.py",
        tmp_path,
        GITHUB_WORKSPACE=repo,
        BASE=base,
        PROJECT="Shop",
        FAIL_ON="new-broken",
    )
    assert values["exit-code"] == "3"
    assert values["broken"] == "2"
    folder = Path(values["folder"])
    assert {"impact.html", "impact.md", "impact.json"} <= {p.name for p in folder.iterdir()}
    assert "Category" in (tmp_path / "summary.md").read_text(encoding="utf-8")


def test_no_fail_on_passes(tmp_path):
    repo, base = repository(tmp_path)
    values, _ = run("run.py", tmp_path, GITHUB_WORKSPACE=repo, BASE=base, PROJECT=".", FAIL_ON="")
    assert values["exit-code"] == "0"
    assert values["broken"] == "2"


def test_a_new_project_has_nothing_to_compare(tmp_path):
    repo, base = repository(tmp_path)
    shutil.copytree(repo / "Shop", repo / "Second")
    values, out = run(
        "run.py",
        tmp_path,
        GITHUB_WORKSPACE=repo,
        BASE=base,
        PROJECT="Second",
        FAIL_ON="new-broken",
    )
    assert values["exit-code"] == "0"
    assert "new in this pull request" in out


def test_no_base_is_an_error(tmp_path):
    repo, _ = repository(tmp_path)
    values, out = run("run.py", tmp_path, GITHUB_WORKSPACE=repo, BASE="", FAIL_ON="new-broken")
    assert values["exit-code"] == "2"
    assert "::error::" in out


class FakeGitHub(BaseHTTPRequestHandler):
    comments: ClassVar[list] = []
    calls: ClassVar[list] = []

    def log_message(self, *args):
        pass

    def answer(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.calls.append(("GET", self.path, self.headers["Authorization"]))
        self.answer(self.comments)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append(("POST", self.path, data["body"]))
        self.comments.append({"id": 7, "body": data["body"], "html_url": "https://example.com/c/7"})
        self.answer(self.comments[-1], 201)

    def do_PATCH(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append(("PATCH", self.path, data["body"]))
        self.comments[0]["body"] = data["body"]
        self.answer(self.comments[0])


def test_comment_is_posted_then_updated(tmp_path):
    repo, base = repository(tmp_path)
    values, _ = run(
        "run.py",
        tmp_path,
        GITHUB_WORKSPACE=repo,
        BASE=base,
        PROJECT="Shop",
        FAIL_ON="new-broken",
    )
    server = HTTPServer(("127.0.0.1", 0), FakeGitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeGitHub.comments, FakeGitHub.calls = [{"id": 1, "body": "someone else"}], []
    common = {
        "GITHUB_API_URL": f"http://127.0.0.1:{server.server_port}",
        "GITHUB_REPOSITORY": "acme/reports",
        "PR": 12,
        "TOKEN": "t0ken",
        "BASE_NAME": "main",
        "PROJECT": "Shop",
        "FOLDER": values["folder"],
        "RUN_URL": "https://github.com/acme/reports/actions/runs/1",
        "UPLOAD": "true",
        "NO_PROXY": "127.0.0.1",
    }
    try:
        run("comment.py", tmp_path, **common)
        run("comment.py", tmp_path, **common)
    finally:
        server.shutdown()
    kinds = [c[0] for c in FakeGitHub.calls]
    assert kinds == ["GET", "POST", "GET", "PATCH"]
    assert FakeGitHub.calls[0][2] == "Bearer t0ken"
    body = FakeGitHub.calls[1][2]
    assert body.startswith("<!-- trailsbi-diff Shop -->")
    assert "### TrailsBI Diff: `Shop` in #12 against `main`: 1 visual and 1 report filter break" in body
    assert "**This check fails:** `--fail-on new-broken" in body
    assert "impact.html" in body
    assert FakeGitHub.calls[3][1] == "/repos/acme/reports/issues/comments/7"
