# TrailsBI Diff for pull requests

A GitHub Action for Power BI projects saved as PBIP (TMDL and PBIR). On every pull request it compares the
project with the base branch and comments with what the change breaks: visuals, measures, report filters,
relationships, new Health findings and AI readiness. When the change breaks something, the check fails.

It runs [TrailsBI Diff](https://trailsbi.com/diff/) on the runner. It reads the project's files only: no
sign-in, no Power BI service, nothing uploaded. Free and open source (Apache-2.0).

## Use it

Add `.github/workflows/trailsbi.yml` to the repository that holds the project:

```yaml
name: TrailsBI Diff
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: trailsbi/trailsbi-action@v1
```

Each push to the pull request updates the same comment. It looks like this:

> ### TrailsBI Diff: #12 against `main`: 1 visual and 1 report filter break
>
> Renaming column `Category` to `Kind` in `Product` breaks:
>
> - Report filter filters by it
> - Page `Overview`: `Clustered column chart`
>
> **This check fails:** `--fail-on new-broken: 1 visual and 1 report filter break.`

The full Diff page (impact.html) is kept as an artifact of the run, and the Markdown is in the run's summary.

## Options

| Input | Default | What it does |
|---|---|---|
| `path` | `.` | The project's folder, or a folder with several projects (such as a workspace's Git folder) |
| `fail-on` | `new-broken` | When to fail the check, as for [`trailsbi diff --fail-on`](https://github.com/trailsbi/trailsbi/blob/main/docs/build-servers.md#fail-the-build-when-something-breaks): `new-broken,new-error,readiness-drop:5`. Empty never fails |
| `comment` | `true` | Comment on the pull request |
| `upload` | `true` | Keep impact.html, impact.md and impact.json as an artifact |
| `base` | the pull request's base | The commit to compare with |
| `version` | `>=1.9.3` | Which TrailsBI to install, such as `1.9.3` |
| `python-version` | `3.12` | The Python to set up. Empty uses the runner's |
| `token` | `github.token` | The token that comments. It needs `pull-requests: write` |

Outputs: `exit-code` (0 all well, 3 a `fail-on` condition was met, 1 or 2 it couldn't run), `broken` (how
many things the change breaks) and `folder` (where the reports are).

Several projects in one repository each get their own comment:

```yaml
      - uses: trailsbi/trailsbi-action@v1
        with:
          path: Sales
      - uses: trailsbi/trailsbi-action@v1
        with:
          path: Finance
          fail-on: new-broken,new-error
```

## Good to know

- A pull request from a fork gets a read-only token, so it can't comment: the impact is still in the run's
  summary and artifact.
- The comment shows names and code from the project to everyone who can see the pull request. Run
  [TrailsBI Scan](https://trailsbi.com/scan/) for secrets first, and treat the comment like the project itself.
- A project that is new in the pull request has nothing to compare with: the comment says so and the check
  passes.

## Develop

The action is `action.yml`, `run.py` (runs the diff) and `comment.py` (posts the comment), standard library
only. `python -m pytest` runs them on a small Git repository and a fake GitHub API; it needs
`pip install "trailsbi>=1.9.3" pytest`. `.github/workflows/test.yml` runs them on GitHub.
