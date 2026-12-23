"""Check the configured Git destination and every proposed commit before transfer."""

from __future__ import annotations

import json
import re
import subprocess
import sys

if __package__:
    from .repo_check import check_snapshot, check_text, git
else:
    from repo_check import check_snapshot, check_text, git

ZERO = "0" * 40
MAIN = "refs/heads/main"
# Lines in which a contributor deliberately publishes a name and an address.
IDENTITY = re.compile(r"^(?:author|committer|[A-Za-z-]+-by:) .*$", re.M)
RELEASE = re.compile(r"refs/tags/v((?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*))", re.ASCII)


def object_id(value):
    if not re.fullmatch(r"[a-f0-9]{40}", value):
        raise ValueError("invalid Git object ID")
    return value


def github(path):
    # Do not let a credential helper or the CLI consume the ref update stream.
    return json.loads(
        subprocess.check_output(
            ["gh", "api", "--hostname", "github.com", path],
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    )


def destination(remote, url):
    slug = git("config", "--local", "--get", "readplate.privateRepository").decode().strip()
    identity = git("config", "--local", "--get", "readplate.privateRepositoryId").decode().strip()
    # A public destination is accepted only after an explicit local decision.
    visibility = (
        git("config", "--local", "--default", "private", "--get", "readplate.expectedVisibility")
        .decode()
        .strip()
    )
    if not (
        re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", slug)
        and identity.isdecimal()
        and visibility in ("private", "public")
        and remote == "origin"
        and url == f"https://github.com/{slug}.git"
        and git("remote").splitlines() == [b"origin"]
        and all(
            git("remote", "get-url", *opts, "--all", "origin").splitlines() == [url.encode()]
            for opts in ((), ("--push",))
        )
    ):
        raise ValueError("unapproved Git destination")
    repo = github(f"repos/{slug}")
    if not (
        repo["private"] is (visibility == "private")
        and repo["visibility"] == visibility
        and repo["full_name"] == slug
        and str(repo["id"]) == identity
        and repo["default_branch"] == "main"
    ):
        raise ValueError("repository identity or visibility mismatch")
    if repo.get("size") == 0 and github(f"repos/{slug}/branches?per_page=1") == []:
        if github(f"repos/{slug}/tags?per_page=1") == []:
            return ZERO
    return object_id(github(f"repos/{slug}/git/ref/heads/main")["object"]["sha"])


def commit_id(oid):
    if git("cat-file", "-t", object_id(oid)).strip() != b"commit":
        raise ValueError("expected a commit")
    return oid


def annotated_release(oid, ref):
    match = RELEASE.fullmatch(ref)
    if not match or git("cat-file", "-t", oid).strip() != b"tag":
        raise ValueError("expected a new annotated vX.Y.Z tag")
    raw = git("cat-file", "tag", oid).decode("utf-8")
    check_text(raw)
    header = raw.split("\n\n", 1)[0].splitlines()
    if header[1:3] != ["type commit", "tag " + ref.removeprefix("refs/tags/")]:
        raise ValueError("release tag name or target type mismatch")
    tip = commit_id(header[0].removeprefix("object "))
    version = git("show", f"{tip}:readplate/__init__.py").decode("utf-8")
    if not re.search(r'^__version__\s*=\s*["\']' + re.escape(match[1]) + r'["\']\s*$', version, re.M):
        raise ValueError("release tag and application versions differ")
    return tip


def updates(lines, base):
    tips = set()
    for line in lines:
        local, oid, ref, old = line.split()
        check_text(local)
        check_text(ref)
        object_id(oid)
        object_id(old)
        if base == ZERO:
            if ref != MAIN or old != ZERO or tips or oid == ZERO:
                raise ValueError("an empty destination accepts only an initial main branch")
            if git("rev-list", "--count", commit_id(oid)).strip() != b"1":
                raise ValueError("the initial push must contain a single root commit")
            tips.add(oid)
            continue
        if ref.startswith("refs/heads/"):
            if ref == MAIN:
                if old != base or oid == ZERO:
                    raise ValueError("main cannot be deleted or updated from a stale base")
                git("merge-base", "--is-ancestor", base, oid)
            if oid != ZERO:
                tips.add(commit_id(oid))
        elif ref.startswith("refs/tags/") and old == ZERO and oid != ZERO:
            tips.add(annotated_release(oid, ref))
        else:
            raise ValueError("unsupported ref or attempt to update or delete a release tag")
    return tips


def history(base, tips, *, contributors=False):
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("history is shallow, fetch the full history first")
    if not tips:
        return
    exclusions = []
    if base != ZERO:
        commit_id(base)
        for tip in tips:
            git("merge-base", base, commit_id(tip))
        exclusions = ["--not", base]
    # Trust only the live main ancestry. Do not rely on possibly stale local
    # tracking refs, the work tree or the final diff of a merged branch.
    commits = git("rev-list", "--reverse", *sorted(tips), *exclusions).decode().splitlines()
    seen = set()
    for oid in commits:
        try:
            raw = git("cat-file", "commit", oid).decode("utf-8")
            check_text(raw, emails=not contributors)
            check_text(IDENTITY.sub("", raw))
            check_snapshot(oid, seen)
        except ValueError as exc:
            reason = str(exc) if type(exc) is ValueError else "invalid text"
            raise ValueError(f"commit {oid[:12]} ({reason})") from None
    print(f"ReadPlate checked {len(commits)} outgoing commit(s).", file=sys.stderr)


def main(args):
    if len(args) == 3 and args[0] == "--range":
        history(object_id(args[1]), {object_id(args[2])}, contributors=True)
    elif len(args) == 2:
        base = destination(*args)
        history(base, updates(sys.stdin, base))
    else:
        raise ValueError("expected the pre-push arguments or --range BASE HEAD")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as error:
        reason = str(error) if type(error) is ValueError else "cannot verify the destination or history"
        sys.exit(f"ReadPlate blocked this push: {reason}.")
