#!/usr/bin/env python3
"""Keeps seen.json: the day each version of a package was first seen, and its commit.

    python3 tools/seen.py            looks at every public repository of binx-packages
    python3 tools/seen.py --check    only checks that seen.json has the right shape

`binx add` and `binx update` read the file, so that a new version waits some days before
it's taken: a hijacked one is found out first. That's why

- the day is when this job saw the version, never a date that its author wrote;
- a day that is written down stays, whatever happens to the repository;
- a version whose code changed is new again, and the job says so and ends red.
"""

import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OWNER = "binx-packages"
INDEX = "packages"  # this repository: not a package
FILE = Path(__file__).resolve().parent.parent / "seen.json"

VERSION = re.compile(r"v?\d+\.\d+\.\d+([-+][0-9A-Za-z.+-]+)?")
ENTRY = re.compile(r"\d{4}-\d{2}-\d{2} [0-9a-f]{40}")


def repositories():
    """The public repositories, as (address, where git finds it)."""
    found, page = [], 1
    while True:
        ask = urllib.request.Request(
            f"https://api.github.com/orgs/{OWNER}/repos?type=public&per_page=100&page={page}",
            headers={"Accept": "application/vnd.github+json"},
        )
        if token := os.environ.get("GITHUB_TOKEN"):
            ask.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(ask, timeout=30) as answer:
            repos = json.load(answer)

        found += [r["name"] for r in repos if r["name"] != INDEX]
        if len(repos) < 100:
            break
        page += 1

    return [(f"github.com/{OWNER}/{n}".lower(), f"https://github.com/{OWNER}/{n}") for n in sorted(found)]


def versions(url):
    """Each version tag of a repository, with the commit it points to."""
    text = subprocess.run(
        ["git", "ls-remote", "--tags", "--", url],
        capture_output=True, text=True, check=True, timeout=60,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    ).stdout

    plain, annotated = {}, {}
    for line in text.splitlines():
        commit, _, ref = line.partition("\t")
        tag = ref.removeprefix("refs/tags/")
        if tag.endswith("^{}"):
            annotated[tag[:-3]] = commit
        else:
            plain[tag] = commit
    return {t: c for t, c in {**plain, **annotated}.items() if VERSION.fullmatch(t)}


def look(seen, packages, today):
    """Adds what's new to `seen`. Answers (new, moved, failed), each a list of lines."""
    new, moved, failed = [], [], []
    for address, url in packages:
        try:
            now = versions(url)
        except (subprocess.SubprocessError, OSError) as e:
            # One that can't be reached today keeps what was known.
            failed.append(f"{address}: {(getattr(e, 'stderr', None) or str(e)).strip()}")
            continue

        known = seen.setdefault(address, {}) if now else seen.get(address, {})
        for tag, commit in now.items():
            before = known.get(tag, "").partition(" ")[2]
            if before == commit:
                continue
            known[tag] = f"{today} {commit}"
            if before:
                moved.append(f"{address} {tag}: was {before}, is {commit}")
            else:
                new.append(f"{address} {tag}")
    return new, moved, failed


def wrong(data):
    """What isn't right in the file, or None."""
    if not isinstance(data, dict) or not isinstance(data.get("seen"), dict):
        return 'the file must be {"seen": {...}}'
    for address, tags in data["seen"].items():
        if address != address.lower() or not isinstance(tags, dict) or not tags:
            return f"{address}: an address in small letters, with its versions"
        for tag, entry in tags.items():
            if not VERSION.fullmatch(tag) or not isinstance(entry, str) or not ENTRY.fullmatch(entry):
                return f"{address} {tag}: must be a version, with a day and a commit"
    return None


def order(tag):
    """v0.9.0 before v0.10.0, and v1.0.0-beta before v1.0.0."""
    numbers, _, rest = tag.lstrip("v").partition("-")
    return [int(n) for n in numbers.partition("+")[0].split(".")], rest == "", rest


def written(seen):
    tidy = {a: dict(sorted(seen[a].items(), key=lambda v: order(v[0]))) for a in sorted(seen)}
    return json.dumps({"seen": tidy}, indent=2) + "\n"


def main():
    data = json.loads(FILE.read_text()) if FILE.exists() else {"seen": {}}
    if problem := wrong(data):
        sys.exit(f"seen.json: {problem}")
    if "--check" in sys.argv:
        print(f"seen.json: {len(data['seen'])} packages, {sum(map(len, data['seen'].values()))} versions")
        return

    today = datetime.now(timezone.utc).date().isoformat()
    new, moved, failed = look(data["seen"], repositories(), today)
    FILE.write_text(written(data["seen"]))

    for title, lines in (("new", new), ("MOVED TO OTHER CODE", moved), ("not reached", failed)):
        for line in lines:
            print(f"{title}: {line}")
    print(f"{len(new)} new, {len(moved)} moved, {len(failed)} not reached")

    # What was found is written before this: the workflow keeps it, then ends red.
    if moved or failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
