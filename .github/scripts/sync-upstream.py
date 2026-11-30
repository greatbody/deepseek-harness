#!/usr/bin/env python3
"""Mirror official Git refs and select Intel installers that still need building."""

import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


UPSTREAM = "https://github.com/deepseek-ai/deepseek-harness.git"
AUTOMATION_REF = "refs/heads/greatbody-automation"
BACKUP_PREFIX = "greatbody-mirror-backup/"
PRODUCT_TAG = re.compile(r"dsh-v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?")
BASELINE = Path(__file__).with_name("existing-product-tags.txt")


def output(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True)


def remote_refs(remote):
    rows = output("git", "ls-remote", "--branches", "--tags", remote).splitlines()
    refs = dict(row.split("\t", 1)[::-1] for row in rows)
    peeled = {ref[:-3]: oid for ref, oid in refs.items() if ref.endswith("^{}")}
    return {ref: oid for ref, oid in refs.items() if not ref.endswith("^{}")}, peeled


def mirror(upstream, fork, destination, desired, existing):
    changed = {ref: oid for ref, oid in desired.items() if existing.get(ref) != oid}
    if not changed:
        print("All upstream branches and tags are already synchronized.")
        return

    with TemporaryDirectory(prefix="upstream-sync-") as repo:
        def git(*args, **kwargs):
            return subprocess.run(("git", *args), cwd=repo, check=True, **kwargs)

        git("init", "--bare", "--quiet")
        git("fetch", "--quiet", "--no-tags", upstream, *(f"{ref}:{ref}" for ref in changed))
        fetched = dict(line.split(" ", 1) for line in output(
            "git", "for-each-ref", "--format=%(refname) %(objectname)", cwd=repo
        ).splitlines())
        if fetched != changed:
            raise SystemExit("Upstream refs changed during fetch. Retry with a fresh snapshot.")

        previous = {ref: existing[ref] for ref in changed if ref in existing}
        if previous:
            git("fetch", "--quiet", "--no-tags", fork, *(
                f"{ref}:refs/previous/{ref}" for ref in previous
            ))

        leases = [f"--force-with-lease={ref}:{existing.get(ref, '')}" for ref in changed]
        refspecs = [f"{ref}:{ref}" for ref in changed]
        backups = {}
        for ref, old_oid in previous.items():
            old_ref = f"refs/previous/{ref}"
            if output("git", "rev-parse", old_ref, cwd=repo).strip() != old_oid:
                raise SystemExit(f"Fork ref {ref} changed during fetch. Retry with a fresh snapshot.")
            if ref.startswith("refs/heads/"):
                result = subprocess.run(
                    ("git", "merge-base", "--is-ancestor", old_ref, ref), cwd=repo
                )
                if result.returncode == 0:
                    continue
                if result.returncode != 1:
                    result.check_returncode()
            namespace = ref.split("/", 2)[1]
            backup = f"refs/{namespace}/{BACKUP_PREFIX}{old_oid}"
            if backup in existing and existing[backup] != old_oid:
                raise SystemExit(f"Backup ref {backup} already points to a different object.")
            if backup not in existing:
                backups[backup] = old_ref

        for backup, old_ref in backups.items():
            leases.append(f"--force-with-lease={backup}:")
            refspecs.append(f"{old_ref}:{backup}")
        git("push", "--atomic", *leases, destination, *refspecs)

    mirrored, _ = remote_refs(fork)
    if any(mirrored.get(ref) != oid for ref, oid in desired.items()):
        raise SystemExit("Fork refs changed before post-push verification.")
    print(f"Synchronized {len(changed)} upstream refs.")


def pending_builds(refs, peeled, released, baseline, requested):
    products = {ref.removeprefix("refs/tags/"): peeled.get(ref, oid)
                for ref, oid in refs.items()
                if ref.startswith("refs/tags/") and PRODUCT_TAG.fullmatch(ref.removeprefix("refs/tags/"))}
    if requested and requested not in products:
        raise SystemExit(f"{requested!r} is not an official DSH product tag.")
    targets = []
    for tag, commit in sorted(products.items()):
        if (requested and tag != requested) or (not requested and tag in baseline):
            continue
        version = tag.removeprefix("dsh-v")
        asset = f"deepseek-harness-{version}-mac-x64-unsigned-{commit}.dmg"
        if asset not in released.get(tag, set()):
            targets.append({"tag": tag, "commit": commit, "asset": asset})
    return targets


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    fork = f"https://github.com/{repository}.git"
    destination = f"git@github.com:{repository}.git"
    desired, peeled = remote_refs(UPSTREAM)
    existing, _ = remote_refs(fork)
    if not desired or AUTOMATION_REF in desired or any(
        ref.split("/", 2)[2].startswith(BACKUP_PREFIX) for ref in desired
    ):
        raise SystemExit("Upstream refs are empty or collide with reserved fork refs.")
    mirror(UPSTREAM, fork, destination, desired, existing)

    pages = json.loads(output("gh", "api", "--paginate", "--slurp",
                              f"repos/{repository}/releases?per_page=100"))
    released = {
        release["tag_name"]: {asset["name"] for asset in release["assets"]
                              if asset["state"] == "uploaded" and asset["size"] > 0}
        for page in pages for release in page if not release["draft"]
    }
    targets = pending_builds(desired, peeled, released, set(BASELINE.read_text().splitlines()),
                             os.environ.get("REQUESTED_TAG", "").strip())
    print(f"{len(targets)} Intel installer(s) to build.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as github_output:
        github_output.write(f"has_builds={str(bool(targets)).lower()}\n")
        github_output.write(f"matrix={json.dumps({'include': targets})}\n")


if __name__ == "__main__":
    main()
