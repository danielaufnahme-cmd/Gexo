"""Gexo command line tools: help, version and update.

Kept apart from gexo.py so the compiler entry point stays small.
Everything here uses subprocess with argument lists (no shell), so it works
the same on Linux, macOS and Windows.
"""

import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO_URL = "https://github.com/danielaufnahme-cmd/Gexo"
SITE_URL = "https://getgexo.dev"

HELP_TEXT = f"""Usage: gexo <command> [file]

Commands:
  check <file.gx>      lex, parse and type-check a program (nothing runs)
  build <file.gx>      compile to bytecode and write file.gxb
  run <file.gx>        compile and run a program
  run <file.gxb>       run saved bytecode
  update               update to the newest release (alias: upgrade)
  update --beta        update to the newest development version
  version              show version, channel, commit and install folder
  help                 show this help

Repository: {REPO_URL}
Website:    {SITE_URL}"""


def print_help():
    print(HELP_TEXT)


# ---------------------------------------------------------------- git helpers

def _git(root, *args):
    """Run git in root. Returns (returncode, stdout, stderr)."""
    try:
        res = subprocess.run(["git", "-C", root] + list(args),
                             capture_output=True, text=True)
    except OSError:
        return 127, "", "git not found"
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def _git_out(root, *args):
    code, out, _ = _git(root, *args)
    return out if code == 0 else None


def project_version(root=ROOT):
    try:
        with open(os.path.join(root, "pyproject.toml"), encoding="utf-8") as f:
            m = re.search(r'^version\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1) if m else "unknown"
    except OSError:
        return "unknown"


def _release_tag_at_head(root):
    tag = _git_out(root, "describe", "--exact-match", "--tags", "HEAD")
    if tag and re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        return tag
    return None


def _state(root):
    """(version, channel, short commit)."""
    commit = _git_out(root, "rev-parse", "--short", "HEAD") or "unknown"
    channel = "release" if _release_tag_at_head(root) else "beta"
    return project_version(root), channel, commit


def print_version(root=ROOT):
    version, channel, commit = _state(root)
    print(f"Gexo {version}")
    print(f"channel: {channel}")
    print(f"commit:  {commit}")
    print(f"folder:  {root}")


# ---------------------------------------------------------------------- update

def _semver_key(tag):
    m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tag)
    return tuple(int(x) for x in m.groups()) if m else None


def newest_release_tag(root):
    """Highest vX.Y.Z tag on origin, or None. Returns (tag, error)."""
    code, out, err = _git(root, "ls-remote", "--tags", "--refs", "origin", "v*")
    if code != 0:
        return None, err or "could not read the tags from origin"
    best = None
    for line in out.splitlines():
        ref = line.split("\t")[-1]
        tag = ref[len("refs/tags/"):] if ref.startswith("refs/tags/") else ref
        key = _semver_key(tag)
        if key and (best is None or key > best[0]):
            best = (key, tag)
    return (best[1] if best else None), None


def _find_cargo():
    cargo = shutil.which("cargo")
    if cargo:
        return cargo
    for name in ("cargo", "cargo.exe"):
        path = os.path.join(os.path.expanduser("~"), ".cargo", "bin", name)
        if os.path.isfile(path):
            return path
    return None


def _rebuild(root):
    if os.environ.get("GEXO_SKIP_BUILD") == "1":  # tests only
        return True
    cargo = _find_cargo()
    if cargo is None:
        print("The Rust VM could not be rebuilt: cargo was not found.")
        print("Install Rust from https://rustup.rs, then run:")
        print(f"  cargo build --release --manifest-path {os.path.join(root, 'gvm', 'Cargo.toml')}")
        print("The old VM binary may still be there and keep working.")
        return False
    print("Building the Rust VM (this can take a minute)...")
    res = subprocess.run([cargo, "build", "--release", "--manifest-path",
                          os.path.join(root, "gvm", "Cargo.toml")])
    if res.returncode != 0:
        print("Building the VM failed. Fix the error above (cargo needs internet the first time), then run:")
        print(f"  cargo build --release --manifest-path {os.path.join(root, 'gvm', 'Cargo.toml')}")
        print("The old VM binary may still be there and keep working.")
        return False
    return True


def _reinstall(root):
    if os.environ.get("GEXO_SKIP_BUILD") == "1":  # tests only
        return True
    print("pyproject.toml changed, reinstalling the Python package...")
    res = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                          "--disable-pip-version-check", "--editable", root])
    if res.returncode != 0:
        print("pip install failed. Run it yourself:")
        print(f"  {sys.executable} -m pip install --editable {root}")
        return False
    return True


def update(beta=False, root=ROOT):
    """Update the install at root. Returns an exit code."""
    if shutil.which("git") is None:
        print("GEXO: git is not installed, so Gexo cannot update itself. Install git and try again.")
        return 1
    if _git_out(root, "rev-parse", "--is-inside-work-tree") != "true" or \
            not os.path.exists(os.path.join(root, ".git")):
        print(f"GEXO: {root} is not a git clone, so Gexo cannot update itself.")
        print(f"Clone it again: git clone {REPO_URL}.git")
        return 1
    if _git_out(root, "remote", "get-url", "origin") is None:
        print("GEXO: this clone has no 'origin' remote. Nothing changed.")
        return 1

    # Protect the developer's own work before touching anything.
    if _git_out(root, "status", "--porcelain", "--untracked-files=no"):
        print("GEXO: you have uncommitted changes in " + root + ". Nothing changed.")
        print("Commit or stash them first (git stash), then run the update again.")
        return 1

    old_version, old_channel, old_commit = _state(root)
    old_full = _git_out(root, "rev-parse", "HEAD")

    code, _, err = _git(root, "fetch", "--tags", "origin")
    if code != 0:
        print("GEXO: could not reach origin (" + (err.splitlines()[-1] if err else "git fetch failed") + "). Nothing changed.")
        return 1

    ahead = _git_out(root, "rev-list", "--count", "HEAD", "--not", "--remotes=origin")
    if ahead not in (None, "0"):
        print(f"GEXO: this clone has {ahead} local commit(s) that are not on origin. Nothing changed.")
        print("Push them, or move them to a branch, so they are not lost.")
        return 1

    if beta:
        code, _, err = _git(root, "checkout", "main")
        if code != 0:
            print("GEXO: could not switch to main: " + err)
            return 1
        code, _, err = _git(root, "pull", "--ff-only", "origin", "main")
        if code != 0:
            print("GEXO: could not fast-forward main: " + err)
            return 1
    else:
        tag, err = newest_release_tag(root)
        if err:
            print("GEXO: " + err + ". Nothing changed.")
            return 1
        if tag is None:
            print("There is no release yet. You are on beta; use `gexo update --beta`.")
            return 0
        code, _, err = _git(root, "checkout", "--quiet", tag)
        if code != 0:
            print(f"GEXO: could not check out {tag}: {err}")
            return 1

    new_full = _git_out(root, "rev-parse", "HEAD")
    if new_full == old_full:
        print(f"Already up to date: Gexo {old_version} ({old_channel}, {old_commit}).")
        return 0

    changed = _git_out(root, "diff", "--name-only", old_full, new_full) or ""
    if not _rebuild(root):
        return 1
    if "pyproject.toml" in changed.splitlines() and not _reinstall(root):
        return 1

    new_version, new_channel, new_commit = _state(root)
    print(f"Updated Gexo: {old_version} ({old_commit}) -> {new_version} ({new_commit}), channel: {new_channel}.")
    return 0


def run_update(args):
    beta = False
    for a in args:
        if a == "--beta":
            beta = True
        else:
            print(f"GEXO: unknown option '{a}'. Usage: gexo update [--beta]")
            return 1
    return update(beta=beta)
