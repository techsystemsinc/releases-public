"""Copy published release attachments and update the public download index."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ORG = "techsystemsinc"
DEST = f"{ORG}/releases-public"
PRODUCTS = {
    "bans": "BANS",
    "ccure-checkin": "CCURE Check-In",
    "restream": "Restream",
    "replay": "Replay",
}
ROOT = Path(__file__).resolve().parents[1]


def gh(*args, source=False, output=None):
    env = os.environ.copy()
    reader = env.pop("RELEASE_SOURCE_TOKEN", None)
    if source and reader:
        env["GH_TOKEN"] = reader
    result = subprocess.run(
        ["gh", *args], cwd=ROOT, env=env, check=True,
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


def mirror(slug, public):
    release, files = latest(slug)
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


def update_index(index):
    path = ROOT / "README.md"
    before, table = path.read_text(encoding="utf-8").split("<!-- releases -->", 1)
    _, after = table.split("<!-- /releases -->", 1)
    rows = ["| Product | Latest release |", "| --- | --- |"]
    for slug, product in PRODUCTS.items():
        if slug in index:
            release = index[slug]
            rows.append(f"| {product} | [{release['version']}]({release['release']}) |")
    path.write_text(before + "<!-- releases -->\n" + "\n".join(rows) + "\n<!-- /releases -->" + after,
                    encoding="utf-8", newline="\n")
    (ROOT / "downloads.json").write_text(json.dumps(index, indent=2, sort_keys=True) + "\n",
                                         encoding="utf-8", newline="\n")


def main():
    if os.environ.get("GITHUB_ACTIONS") and not os.environ.get("RELEASE_SOURCE_TOKEN"):
        sys.exit("Set the RELEASE_SOURCE_TOKEN Actions secret with Contents read access to the four source repositories.")
    public = {release["tag_name"]: release for release in items(f"repos/{DEST}/releases")}
    index = json.loads((ROOT / "downloads.json").read_text(encoding="utf-8"))
    failed = False
    for slug in PRODUCTS:
        try:
            index[slug] = mirror(slug, public)
            print(f"{PRODUCTS[slug]} {index[slug]['version']} verified", flush=True)
        except (subprocess.CalledProcessError, OSError, ValueError) as error:
            print(f"{slug}: {error}", file=sys.stderr)
            failed = True
    update_index(index)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
