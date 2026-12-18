"""Posts the impact on the pull request, or updates the comment it posted before. Used by action.yml."""

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

LIMIT = 60000  # GitHub takes 65536 characters in a comment
env = os.environ
folder = Path(env.get("FOLDER") or ".")
project = (env.get("PROJECT") or ".").strip()
marker = "<!-- trailsbi-diff" + ("" if project in (".", "./") else f" {project}") + " -->"
api = env.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
repo, pr = env.get("GITHUB_REPOSITORY", ""), env.get("PR", "")


def read(name):
    try:
        return (folder / name).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def body():
    impact, note = read("impact.md"), read("note.md")
    where = f"`{project}` in " if project not in (".", "./") else ""
    title = f"### TrailsBI Diff: {where}#{pr} against `{env.get('BASE_NAME') or 'the base'}`"
    if impact:
        first, _, rest = impact.partition("\n")
        verdict = re.sub(r"^## Impact of .*?: ", "", first) if first.startswith("## Impact of") else first
        impact = f"{title}: {verdict}\n{rest}"
        if len(impact) > LIMIT:
            impact = impact[:LIMIT].rsplit("\n", 1)[0] + "\n\n_The rest is in the run's artifact._"
    else:
        impact = f"{title}\n\n{note or 'TrailsBI could not compare the two versions: see the run.'}"
    failed = [line for line in read("stderr.txt").splitlines() if line.startswith("--fail-on ")]
    parts = [marker, impact]
    if failed:
        parts.append("**This check fails:** " + " ".join(f"`{line}`" for line in failed))
    run_url = env.get("RUN_URL", "")
    if impact and env.get("UPLOAD") == "true" and read("impact.html") and run_url:
        parts.append(
            f"The Diff page is in [this run's artifacts]({run_url}): download it and open impact.html."
        )
    parts.append(
        "<sub>[TrailsBI Diff](https://trailsbi.com/diff/?utm_source=github&utm_medium=action&utm_campaign=action)"
        " · free and open source · it reads the project's files on the runner, nothing is uploaded</sub>"
    )
    return "\n\n".join(parts)


def call(method, url, data=None):
    request = urllib.request.Request(
        url,
        data=None if data is None else json.dumps(data).encode(),
        method=method,
        headers={
            "Authorization": f"Bearer {env.get('TOKEN', '')}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "trailsbi-action",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read() or b"null")


def ours():
    """The comment this action posted before on this pull request, if any."""
    page = 1
    while True:
        found = call("GET", f"{api}/repos/{repo}/issues/{pr}/comments?per_page=100&page={page}")
        for comment in found:
            if (comment.get("body") or "").startswith(marker):
                return comment
        if len(found) < 100:
            return None
        page += 1


def main():
    if not (repo and pr):
        print("Not a pull request: no comment.")
        return
    text = body()
    try:
        before = ours()
        if before:
            call(
                "PATCH",
                f"{api}/repos/{repo}/issues/comments/{before['id']}",
                {"body": text},
            )
            print(f"Updated {before.get('html_url', 'the comment')}")
        else:
            made = call("POST", f"{api}/repos/{repo}/issues/{pr}/comments", {"body": text})
            print(f"Commented: {made.get('html_url', '')}")
    except urllib.error.HTTPError as exc:
        why = "give the job 'permissions: pull-requests: write'"
        if exc.code == 403:
            why += " (a pull request from a fork gets a read-only token: the impact is in the run's summary)"
        print(f"::warning::Couldn't comment on the pull request ({exc.code} {exc.reason}): {why}.")
    except (urllib.error.URLError, OSError) as exc:
        print(f"::warning::Couldn't comment on the pull request: {exc}")


if __name__ == "__main__":
    sys.exit(main())
