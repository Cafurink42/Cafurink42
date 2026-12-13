#!/usr/bin/env python3
"""Rewrites the "Also working with" block of README.md using recent commits.

For every repository pushed to within the last DAYS days, it looks at the
commits authored by the user, checks which files changed and maps their
extensions to languages. The most frequent ones are rendered as icons.
"""
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

USER = os.environ["GH_USER"]
TOKEN = os.environ.get("GH_TOKEN", "")
INCLUDE_PRIVATE = os.environ.get("INCLUDE_PRIVATE") == "1"
DAYS = int(os.environ.get("DAYS", "30"))
MAX_REPOS = int(os.environ.get("MAX_REPOS", "10"))
MAX_COMMITS = int(os.environ.get("MAX_COMMITS", "20"))
MAX_LANGS = 6

README = "README.md"
START = "<!-- RECENT-LANGS:START -->"
END = "<!-- RECENT-LANGS:END -->"

# extension -> (display name, skillicons.dev id)
EXTENSIONS = {
    ".py": ("Python", "py"),
    ".js": ("JavaScript", "js"),
    ".mjs": ("JavaScript", "js"),
    ".cjs": ("JavaScript", "js"),
    ".ts": ("TypeScript", "ts"),
    ".jsx": ("React", "react"),
    ".tsx": ("React", "react"),
    ".vue": ("Vue", "vue"),
    ".php": ("PHP", "php"),
    ".html": ("HTML", "html"),
    ".htm": ("HTML", "html"),
    ".css": ("CSS", "css"),
    ".scss": ("Sass", "sass"),
    ".sass": ("Sass", "sass"),
    ".c": ("C", "c"),
    ".h": ("C", "c"),
    ".cpp": ("C++", "cpp"),
    ".cc": ("C++", "cpp"),
    ".hpp": ("C++", "cpp"),
    ".cs": ("C#", "cs"),
    ".java": ("Java", "java"),
    ".go": ("Go", "go"),
    ".rs": ("Rust", "rust"),
    ".kt": ("Kotlin", "kotlin"),
    ".swift": ("Swift", "swift"),
    ".dart": ("Dart", "dart"),
    ".rb": ("Ruby", "ruby"),
    ".lua": ("Lua", "lua"),
    ".sh": ("Bash", "bash"),
    ".bash": ("Bash", "bash"),
    ".ps1": ("PowerShell", "powershell"),
}
IGNORED_PARTS = ("node_modules/", "vendor/", "dist/", "build/", ".min.")


def api(path, params=None):
    url = "https://api.github.com" + path
    if params:
        url += "?" + urlencode(params)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "readme-recent-languages",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        return json.load(response)


def detect(filename):
    """Return (name, icon) for a changed file, or None if it should be ignored."""
    lower = filename.lower()
    if any(part in lower for part in IGNORED_PARTS):
        return None
    base = lower.rsplit("/", 1)[-1]
    if base.endswith(".blade.php"):
        return ("Laravel", "laravel")
    if base == "dockerfile" or base.startswith("dockerfile."):
        return ("Docker", "docker")
    dot = base.rfind(".")
    if dot == -1:
        return None
    return EXTENSIONS.get(base[dot:])


def recent_repos(since):
    if INCLUDE_PRIVATE:
        repos = api("/user/repos", {"affiliation": "owner", "sort": "pushed",
                                    "direction": "desc", "per_page": 30})
    else:
        repos = api(f"/users/{USER}/repos", {"type": "owner", "sort": "pushed",
                                             "direction": "desc", "per_page": 30})
    selected = []
    for repo in repos:
        pushed = datetime.strptime(repo["pushed_at"], "%Y-%m-%dT%H:%M:%SZ")
        if pushed.replace(tzinfo=timezone.utc) < since:
            break
        if repo["name"].lower() == USER.lower():  # skip the profile repo itself
            continue
        selected.append(repo["full_name"])
        if len(selected) == MAX_REPOS:
            break
    return selected


def collect():
    since = datetime.now(timezone.utc) - timedelta(days=DAYS)
    counts = Counter()
    for full_name in recent_repos(since):
        try:
            commits = api(f"/repos/{full_name}/commits", {
                "author": USER,
                "since": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "per_page": MAX_COMMITS,
            })
        except (HTTPError, URLError) as error:
            print(f"skipping {full_name}: {error}", file=sys.stderr)
            continue
        for commit in commits:
            if len(commit.get("parents", [])) > 1:  # ignore merge commits
                continue
            try:
                detail = api(f"/repos/{full_name}/commits/{commit['sha']}")
            except (HTTPError, URLError) as error:
                print(f"skipping {commit['sha'][:7]}: {error}", file=sys.stderr)
                continue
            for changed in detail.get("files", []):
                language = detect(changed["filename"])
                if language:
                    counts[language] += 1
    return counts


def render(counts):
    top = counts.most_common(MAX_LANGS)
    if not top:
        return f'<p align="center"><sub>No recent commits in the last {DAYS} days.</sub></p>'
    icons = ",".join(icon for (_, icon), _ in top)
    names = ", ".join(name for (name, _), _ in top)
    return (
        '<p align="center">\n'
        f'  <img src="https://skillicons.dev/icons?i={icons}&theme=dark" alt="{names}" />\n'
        "</p>\n\n"
        f'<p align="center"><sub>{names} (last {DAYS} days)</sub></p>'
    )


def main():
    with open(README, encoding="utf-8") as file:
        content = file.read()
    if START not in content or END not in content:
        sys.exit(f"Markers {START} / {END} not found in {README}")
    block = f"{START}\n{render(collect())}\n{END}"
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
    updated = pattern.sub(lambda _: block, content)
    if updated != content:
        with open(README, "w", encoding="utf-8") as file:
            file.write(updated)
        print("README updated")
    else:
        print("No changes")


if __name__ == "__main__":
    main()
