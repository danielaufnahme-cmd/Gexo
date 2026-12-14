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
  build --native <file.gx>
                       compile to a standalone executable (needs a C linker)
  run <file.gx>        compile and run a program (as machine code when it can)
  run <file.gxb>       run saved bytecode
  update               update to the newest release (alias: upgrade)
  update --beta        ... to the newest beta or release
  update --alpha       ... to the newest published version of any kind
  update --newest      ... to the newest code on GitHub, even unpublished
  get <version>        switch to exactly that version, e.g. gexo get 0.0.15
  get --list           show all versions you can get
  pip install <pkg>    install a Python package for `import py.<module>;`
                       (runs pip of the Python that runs gexo)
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


# ------------------------------------------------------------------ versions
#
# Gexo versions are X.Y.Z, each number 0-99:
#   0.0.Z  alpha     (0.0.1 ... 0.0.99, then 0.1.0)
#   0.Y.Z  beta      (Y >= 1)
#   X.Y.Z  release   (X >= 1)
# A version is a git tag "vX.Y.Z" on GitHub. Numbers may skip (0.0.1 -> 0.0.3).

CHANNELS = ("alpha", "beta", "release")


def parse_version(text):
    """'0.0.15' or 'v0.0.15' -> (0, 0, 15), or None if it breaks the rules."""
    m = re.fullmatch(r"v?(\d{1,2})\.(\d{1,2})\.(\d{1,2})", text.strip())
    return tuple(int(x) for x in m.groups()) if m else None


def channel_of(key):
    major, minor, _ = key
    if major >= 1:
        return "release"
    return "beta" if minor >= 1 else "alpha"


def format_version(key):
    return "%d.%d.%d" % key


def _tag_at_head(root):
    tag = _git_out(root, "describe", "--exact-match", "--tags", "HEAD")
    return tag if tag and parse_version(tag) and tag.startswith("v") else None


def _state(root):
    """(version, channel, short commit, tag or None)."""
    commit = _git_out(root, "rev-parse", "--short", "HEAD") or "unknown"
    version = project_version(root)
    key = parse_version(version)
    channel = channel_of(key) if key else "unknown"
    return version, channel, commit, _tag_at_head(root)


def print_version(root=ROOT):
    version, channel, commit, tag = _state(root)
    print(f"Gexo {version} ({channel})")
    print(f"tag:     {tag or 'none (development code, not a published version)'}")
    print(f"commit:  {commit}")
    print(f"folder:  {root}")


def remote_versions(root):
    """All vX.Y.Z tags on origin, sorted oldest first: ([(key, tag)], error)."""
    code, out, err = _git(root, "ls-remote", "--tags", "--refs", "origin", "v*")
    if code != 0:
        return None, err or "could not read the versions from origin"
    found = {}
    for line in out.splitlines():
        ref = line.split("\t")[-1]
        tag = ref[len("refs/tags/"):] if ref.startswith("refs/tags/") else ref
        key = parse_version(tag)
        if key and tag.startswith("v"):
            found[key] = tag
    return sorted(found.items()), None


def newest_tag(root, lowest_channel):
    """Highest tag whose channel is lowest_channel or better. Returns (tag, error)."""
    versions, err = remote_versions(root)
    if err:
        return None, err
    allowed = CHANNELS[CHANNELS.index(lowest_channel):]
    best = [tag for key, tag in versions if channel_of(key) in allowed]
    return (best[-1] if best else None), None



# ------------------------------------------------- prebuilt GVM from Releases

def gvm_target():
    """The Rust target name of this computer, as used in the Release files."""
    import platform
    machine = platform.machine().lower()
    arch = {"x86_64": "x86_64", "amd64": "x86_64", "arm64": "aarch64",
            "aarch64": "aarch64"}.get(machine)
    system = {"linux": "unknown-linux-gnu", "darwin": "apple-darwin",
              "windows": "pc-windows-msvc"}.get(platform.system().lower())
    if arch is None or system is None:
        return None
    return f"{arch}-{system}"


def _github_repo(root):
    url = _git_out(root, "remote", "get-url", "origin") or ""
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else None


def download_gvm(root=ROOT, quiet=False):
    """Download the prebuilt GVM for the tag this folder is on.

    Only when HEAD is exactly a release tag, so the binary matches the source.
    Returns True when gvm/target/release/gvm[.exe] is in place and starts."""
    import hashlib
    import io
    import tarfile
    import urllib.request
    import zipfile

    def say(msg):
        if not quiet:
            print(msg)

    tag = _git_out(root, "describe", "--tags", "--exact-match", "HEAD")
    repo = _github_repo(root)
    target = gvm_target()
    if not tag or not parse_version(tag) or not repo or not target:
        return False
    windows = target.endswith("windows-msvc")
    name = f"gvm-{tag}-{target}" + (".zip" if windows else ".tar.gz")
    base = os.environ.get("GEXO_RELEASE_URL",  # tests use a local server
                          f"https://github.com/{repo}/releases/download") + f"/{tag}/"
    try:
        say(f"Downloading the prebuilt GVM for {target}...")
        with urllib.request.urlopen(base + name, timeout=60) as r:
            data = r.read()
        with urllib.request.urlopen(base + "SHA256SUMS", timeout=60) as r:
            sums = r.read().decode()
    except Exception:
        say("No prebuilt GVM for this version and computer, building it instead.")
        return False
    want = next((line.split()[0] for line in sums.splitlines()
                 if line.strip().endswith(name)), None)
    if want != hashlib.sha256(data).hexdigest():
        say("The downloaded GVM did not match its checksum, building it instead.")
        return False
    exe = "gvm.exe" if windows else "gvm"
    out_dir = os.path.join(root, "gvm", "target", "release")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, exe)
    try:
        if windows:
            blob = zipfile.ZipFile(io.BytesIO(data)).read(exe)
        else:
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                blob = tar.extractfile(exe).read()
    except Exception:
        say("The downloaded GVM could not be unpacked, building it instead.")
        return False
    tmp = path + ".download"
    with open(tmp, "wb") as f:
        f.write(blob)
    os.chmod(tmp, 0o755)
    try:
        subprocess.run([tmp], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        os.remove(tmp)
        say("The downloaded GVM does not run on this computer, building it instead.")
        return False
    os.replace(tmp, path)
    say("Installed the prebuilt GVM.")
    return True


# ---------------------------------------------------------------------- update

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
    if download_gvm(root):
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


def _prepare(root):
    """Safety checks + fetch. Returns (ok, old_commit_full, old_state)."""
    if shutil.which("git") is None:
        print("GEXO: git is not installed, so Gexo cannot update itself. Install git and try again.")
        return False, None, None
    if _git_out(root, "rev-parse", "--is-inside-work-tree") != "true" or \
            not os.path.exists(os.path.join(root, ".git")):
        print(f"GEXO: {root} is not a git clone, so Gexo cannot update itself.")
        print(f"Clone it again: git clone {REPO_URL}.git")
        return False, None, None
    if _git_out(root, "remote", "get-url", "origin") is None:
        print("GEXO: this clone has no 'origin' remote. Nothing changed.")
        return False, None, None

    # Protect the developer's own work before touching anything.
    if _git_out(root, "status", "--porcelain", "--untracked-files=no"):
        print("GEXO: you have uncommitted changes in " + root + ". Nothing changed.")
        print("Commit or stash them first (git stash), then try again.")
        return False, None, None

    old_state = _state(root)
    old_full = _git_out(root, "rev-parse", "HEAD")

    code, _, err = _git(root, "fetch", "--tags", "origin")
    if code != 0:
        print("GEXO: could not reach origin (" + (err.splitlines()[-1] if err else "git fetch failed") + "). Nothing changed.")
        return False, None, None

    ahead = _git_out(root, "rev-list", "--count", "HEAD", "--not", "--remotes=origin")
    if ahead not in (None, "0"):
        print(f"GEXO: this clone has {ahead} local commit(s) that are not on origin. Nothing changed.")
        print("Push them, or move them to a branch, so they are not lost.")
        return False, None, None
    return True, old_full, old_state


def _finish(root, old_full, old_state):
    """After the checkout: rebuild if something changed, and report."""
    old_version, old_channel, old_commit, _ = old_state
    new_full = _git_out(root, "rev-parse", "HEAD")
    if new_full == old_full:
        print(f"Already there: Gexo {old_version} ({old_channel}, {old_commit}).")
        return 0
    changed = _git_out(root, "diff", "--name-only", old_full, new_full) or ""
    if not _rebuild(root):
        return 1
    if "pyproject.toml" in changed.splitlines() and not _reinstall(root):
        return 1
    new_version, new_channel, new_commit, _ = _state(root)
    print(f"Gexo {old_version} ({old_channel}, {old_commit}) -> {new_version} ({new_channel}, {new_commit}).")
    return 0


def _checkout_tag(root, tag):
    code, _, err = _git(root, "checkout", "--quiet", tag)
    if code != 0:
        print(f"GEXO: could not switch to {tag}: {err}")
        return False
    return True


UPDATE_TARGETS = {"release": "release", "--beta": "beta", "--alpha": "alpha", "--newest": "newest"}


def update(target="release", root=ROOT):
    """target: release | beta | alpha | newest. Returns an exit code."""
    ok, old_full, old_state = _prepare(root)
    if not ok:
        return 1
    if target == "newest":
        code, _, err = _git(root, "checkout", "--quiet", "main")
        if code != 0:
            print("GEXO: could not switch to main: " + err)
            return 1
        code, _, err = _git(root, "pull", "--ff-only", "--quiet", "origin", "main")
        if code != 0:
            print("GEXO: could not fast-forward main: " + err)
            return 1
    else:
        tag, err = newest_tag(root, target)
        if err:
            print("GEXO: " + err + ". Nothing changed.")
            return 1
        if tag is None:
            names = {"release": "release", "beta": "beta or release", "alpha": "published version"}
            print(f"There is no {names[target]} yet. Nothing changed.")
            hints = [f"`gexo update {o}`" for o in ("--beta", "--alpha", "--newest")
                     if UPDATE_TARGETS[o] != target and
                     (o == "--newest" or CHANNELS.index(UPDATE_TARGETS[o]) < CHANNELS.index(target))]
            print("Try " + " or ".join(hints) + ".")
            return 0
        if not _checkout_tag(root, tag):
            return 1
    return _finish(root, old_full, old_state)


def run_update(args):
    target = "release"
    for a in args:
        if a in UPDATE_TARGETS and a != "release":
            target = UPDATE_TARGETS[a]
        else:
            print(f"GEXO: unknown option '{a}'. Usage: gexo update [--beta | --alpha | --newest]")
            return 1
    return update(target)


# ------------------------------------------------------------------------ get

def list_versions(root=ROOT):
    versions, err = remote_versions(root)
    if err:
        print("GEXO: " + err)
        return 1
    if not versions:
        print("No versions are published yet. `gexo update --newest` gets the newest code.")
        return 0
    current = _tag_at_head(root)
    print("Versions you can get (gexo get <version>):")
    for key, tag in reversed(versions):
        mark = "   <- you have this" if tag == current else ""
        print(f"  {format_version(key):<10}{channel_of(key)}{mark}")
    return 0


def get(version_text, root=ROOT):
    key = parse_version(version_text)
    if key is None:
        print(f"GEXO: '{version_text}' is not a version. Versions look like 0.0.15 (each number 0-99).")
        return 1
    ok, old_full, old_state = _prepare(root)
    if not ok:
        return 1
    versions, err = remote_versions(root)
    if err:
        print("GEXO: " + err + ". Nothing changed.")
        return 1
    tag = dict(versions).get(key)
    if tag is None:
        print(f"There is no version {format_version(key)}. See `gexo get --list`.")
        return 1
    if not _checkout_tag(root, tag):
        return 1
    return _finish(root, old_full, old_state)


def run_get(args):
    if args == ["--list"] or args == ["list"]:
        return list_versions()
    if len(args) != 1:
        print("Usage: gexo get <version>     for example: gexo get 0.0.15")
        print("       gexo get --list        show all versions")
        return 1
    return get(args[0])


# ------------------------------------------------------------- hidden extras

COFFEE = r"""
       ( (
        ) )
     .........
     |       |]
     \       /
      `-----'

Here is a coffee. Stand up, stretch, drink some water.
Even compilers think you deserve a break."""

ORIGIN = """Gexo began in September 2026 as Geonex: a one-person hobby project with
a lexer, a parser and a lot of curiosity. A virtual machine followed, first
written in Python, then in Rust. In December 2026 the language got a new
name, Gexo, its own website, and a JIT that turns programs into machine code.

It is still small and still growing, made by one person who wanted to know
how programming languages really work."""


def run_pip(args):
    """`gexo pip install numpy`: pip of the Python that runs Gexo, which is
    the Python that `import py.numpy;` uses. Returns the exit code."""
    if not args:
        print("Usage: gexo pip install <package>     for example: gexo pip install numpy")
        print("       (any pip command works: gexo pip list, gexo pip uninstall numpy)")
        return 1
    command = [sys.executable, "-m", "pip"] + list(args)
    try:
        return subprocess.run(command).returncode
    except OSError as error:
        print(f"GEXO: cannot run pip of {sys.executable}: {error}")
        return 1


def print_coffee():
    print(COFFEE.lstrip("\n"))


def print_origin():
    print(ORIGIN)
