"""Copy published release attachments and update the public download index."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

ORG = "techsystemsinc"
DEST = f"{ORG}/releases-public"
PRODUCTS = {
    "bans": "BANS",
    "ccure-checkin": "CCURE Check-In",
    "restream": "Restream",
    "replay": "Replay",
}


def gh(*args, source=False, output=None, payload=None):
    env = os.environ.copy()
    writer = env.pop("PUBLIC_RELEASES_TOKEN", None)
    if not source and writer:
        env["GH_TOKEN"] = writer
    result = subprocess.run(
        ["gh", *args], env=env, check=True,
        input=json.dumps(payload).encode() if payload is not None else None,
        stdout=subprocess.PIPE if output is None else output,
    )
    return result.stdout


def api(path, source=False):
    return json.loads(gh("api", path, source=source))


def items(path, source=False):
    pages = json.loads(gh("api", "--paginate", "--slurp", path + "?per_page=100", source=source))
    return [record for page in pages for record in page]


def assets(repo, release, source=False):
    files = items(f"repos/{repo}/releases/{release['id']}/assets", source)
    if len({file["name"].casefold() for file in files}) != len(files):
        raise ValueError("Release has duplicate filenames")
    return {file["name"]: file for file in files}


def signature(files):
    return {name: (file["size"], file["digest"]) for name, file in files.items()}


def latest(slug):
    repo = f"{ORG}/{slug}"
    release = api(f"repos/{repo}/releases/latest", source=True)
    tag = release["tag_name"]
    if release["draft"] or release["prerelease"] or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,95}", tag):
        raise ValueError("Expected a published stable release with a URL-safe tag")
    files = assets(repo, release, source=True)
    if not files:
        raise ValueError(f"{tag} has no release attachments")
    for name, file in files.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+ -]{0,180}", name) or name.endswith((".", " ")):
            raise ValueError("Unsupported release filename")
        if file["state"] != "uploaded" or not re.fullmatch(r"sha256:[0-9a-f]{64}", file.get("digest") or ""):
            raise ValueError(f"{name} has no verified source digest")
    return release, files


def mirror(slug, release, files, public):
    version = release["tag_name"]
    tag = f"{slug}-{version}"
    expected = signature(files)
    target = public.get(tag)
    existing = assets(DEST, target) if target else {}
    # Keep working download links when the publisher replaces an asset under the same version.
    if target and not target["draft"] and signature(existing) != expected:
        fingerprint = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()[:16]
        tag += "-" + fingerprint
        target = public.get(tag)
        existing = assets(DEST, target) if target else {}

    if not target or target["draft"]:
        if existing.keys() - files.keys():
            raise ValueError(f"Public draft {tag} contains unexpected files")
        if not target:
            target = json.loads(gh(
                "api", "--method", "POST", f"repos/{DEST}/releases",
                "-f", f"tag_name={tag}", "-f", "target_commitish=main",
                "-f", f"name={PRODUCTS[slug]} {version}", "-F", "draft=true",
            ))
        with TemporaryDirectory() as scratch:
            for name, file in sorted(files.items()):
                if signature(existing).get(name) == expected[name]:
                    continue
                path = Path(scratch) / name
                with path.open("wb") as output:
                    gh("api", "-H", "Accept: application/octet-stream",
                       f"repos/{ORG}/{slug}/releases/assets/{file['id']}", source=True, output=output)
                with path.open("rb") as downloaded:
                    digest = hashlib.file_digest(downloaded, "sha256").hexdigest()
                if path.stat().st_size != file["size"] or "sha256:" + digest != file["digest"]:
                    raise ValueError(f"Source digest mismatch for {name}")
                gh("release", "upload", tag, str(path), "--repo", DEST, "--clobber")
                path.unlink()
        existing = assets(DEST, target)
        if signature(existing) != expected:
            raise ValueError(f"Public draft {tag} did not verify")
        current, current_files = latest(slug)
        if current["id"] != release["id"] or current["tag_name"] != version or signature(current_files) != expected:
            raise ValueError("Source release changed during upload. Run the publisher again.")
        target = json.loads(gh("api", "--method", "PATCH", f"repos/{DEST}/releases/{target['id']}",
                               "-F", "draft=false", "-f", "make_latest=false"))
        # GitHub changes the download URLs when a draft becomes public.
        existing = assets(DEST, target)
    if target["draft"] or target["prerelease"] or signature(existing) != expected:
        raise ValueError(f"Public release {tag} does not match its source")
    return {
        "version": version, "release": target["html_url"],
        "assets": [
            {"name": name, "url": file["browser_download_url"], "size": file["size"], "sha256": file["digest"][7:]}
            for name, file in sorted(existing.items())
        ],
    }


def read_file(name, commit):
    document = api(f"repos/{DEST}/contents/{name}?ref={commit}")
    return base64.b64decode(document["content"]).decode("utf-8")


def render_table(readme, index):
    before, table = readme.split("<!-- releases -->", 1)
    _, after = table.split("<!-- /releases -->", 1)
    rows = ["| Product | Latest release |", "| --- | --- |"]
    for slug, product in PRODUCTS.items():
        if slug in index:
            release = index[slug]
            rows.append(f"| {product} | [{release['version']}]({release['release']}) |")
    return before + "<!-- releases -->\n" + "\n".join(rows) + "\n<!-- /releases -->" + after


def git_api(method, path, payload):
    return json.loads(gh("api", "--method", method, f"repos/{DEST}/git/{path}", "--input", "-", payload=payload))


def update_index(slug, entry):
    for attempt in range(5):
        parent = api(f"repos/{DEST}/git/ref/heads/main")["object"]["sha"]
        raw = read_file("downloads.json", parent)
        index = json.loads(raw)
        index[slug] = entry
        readme = read_file("README.md", parent)
        table = render_table(readme, index)
        listing = json.dumps(index, indent=2, sort_keys=True) + "\n"
        if raw == listing and readme == table:
            return
        base_tree = api(f"repos/{DEST}/git/commits/{parent}")["tree"]["sha"]
        tree = git_api("POST", "trees", {
            "base_tree": base_tree,
            "tree": [
                {"path": path, "mode": "100644", "type": "blob", "content": content}
                for path, content in [("README.md", table), ("downloads.json", listing)]
            ],
        })
        commit = git_api("POST", "commits", {
            "message": f"Update {PRODUCTS[slug]} downloads to {entry['version']}",
            "parents": [parent],
            "tree": tree["sha"],
        })
        try:
            git_api("PATCH", "refs/heads/main", {"sha": commit["sha"], "force": False})
            return
        except subprocess.CalledProcessError:
            # Another product may have advanced main. Merge just this entry into the new index.
            if attempt == 4 or api(f"repos/{DEST}/git/ref/heads/main")["object"]["sha"] == parent:
                raise
            time.sleep(attempt + 1)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {f"{ORG}/{slug}" for slug in PRODUCTS}:
        sys.exit("Specify one of the four source repositories as OWNER/REPO.")
    source_repo = sys.argv[1]
    in_ci = bool(os.environ.get("GITHUB_ACTIONS"))
    if in_ci and (os.environ.get("GITHUB_REPOSITORY") != source_repo or not os.environ.get("GH_TOKEN")):
        sys.exit("Run this action in the source repository with its read-only workflow token.")
    slug = source_repo.split("/")[1]
    release, files = latest(slug)
    print(f"Read {PRODUCTS[slug]} {release['tag_name']} and {len(files)} attachments from {source_repo}.", flush=True)
    if in_ci and not os.environ.get("PUBLIC_RELEASES_TOKEN"):
        sys.exit("Set PUBLIC_RELEASES_TOKEN in the source repository or its organization with Contents write access to techsystemsinc/releases-public.")
    public = {item["tag_name"]: item for item in items(f"repos/{DEST}/releases")}
    entry = mirror(slug, release, files, public)
    # Recheck before moving the public pointer, including when reusing a previously published release.
    current, current_files = latest(slug)
    if (current["id"], current["tag_name"], signature(current_files)) != (release["id"], release["tag_name"], signature(files)):
        sys.exit("The source release changed during publication. Rerun this workflow.")
    update_index(slug, entry)
    print(f"Verified {entry['release']}", flush=True)


if __name__ == "__main__":
    main()
