import contextlib
import io
import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ["GEXO_SKIP_BUILD"] = "1"  # tests never run cargo or pip
import gexo_tools

SCRATCH = "/tmp/claude-1000/s/636233105858/scratchpad"
BASE = SCRATCH if os.path.isdir(SCRATCH) else None

passed = 0
failed = 0


def check(name, fn):
    global passed, failed
    try:
        fn()
        print(f"PASS {name}")
        passed += 1
    except Exception as error:
        print(f"FAIL {name}: {error!r}")
        failed += 1


def git(cwd, *args):
    res = subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@t"] + list(args),
                         capture_output=True, text=True)
    assert res.returncode == 0, (args, res.stderr)
    return res.stdout.strip()


def commit(work, name, text="x"):
    with open(os.path.join(work, name), "w") as f:
        f.write(text)
    git(work, "add", name)
    git(work, "commit", "-q", "-m", name)


def make_world(folder):
    """origin (bare) + work (pushes to origin) + install (the clone under test)."""
    origin = os.path.join(folder, "origin.git")
    work = os.path.join(folder, "work")
    install = os.path.join(folder, "install")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", work], check=True)
    git(work, "remote", "add", "origin", origin)
    commit(work, "pyproject.toml", 'version = "0.0.1"\n')
    git(work, "push", "-q", "origin", "main")
    subprocess.run(["git", "clone", "-q", origin, install], check=True)
    return origin, work, install


def run(fn, *args, **kwargs):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = fn(*args, **kwargs)
    return code, buf.getvalue()


def head(path):
    return git(path, "rev-parse", "HEAD")


def with_world(test):
    def wrapper():
        with tempfile.TemporaryDirectory(dir=BASE) as folder:
            test(*make_world(folder))
    return wrapper


def cli(*args):
    return subprocess.run([sys.executable, "gexo.py"] + list(args), cwd=ROOT_DIR,
                          capture_output=True, text=True)


def test_help():
    for argv in (["help"], ["-h"], ["--help"]):
        res = cli(*argv)
        assert res.returncode == 0
        for word in ("check", "build", "run <file.gx>", "run <file.gxb>",
                     "update", "update --beta", "update --alpha", "update --newest",
                     "get <version>", "get --list", "version", "help",
                     "https://github.com/danielaufnahme-cmd/Gexo", "https://getgexo.dev"):
            assert word in res.stdout, (argv, word)
        assert "coffee" not in res.stdout and "origin" not in res.stdout  # hidden


def test_pip():
    # `gexo pip ...` is pip of the Python that runs gexo (the one
    # `import py.x;` uses); `--version` names that Python.
    res = cli("pip", "--version")
    assert res.returncode == 0, res.stdout + res.stderr
    version = f"python {sys.version_info[0]}.{sys.version_info[1]}"
    assert res.stdout.startswith("pip ") and version in res.stdout, res.stdout
    res = cli("pip")
    assert res.returncode == 1 and "gexo pip install numpy" in res.stdout, res.stdout
    assert "pip install <pkg>" in cli("help").stdout


def test_bare():
    res = cli()
    assert res.returncode == 1
    assert res.stdout.splitlines()[0] == "GEXO: no file to compile given"
    assert "update --beta" in res.stdout


def test_version_cmd():
    for flag in ("version", "--version"):
        res = cli(flag)
        assert res.returncode == 0
        assert res.stdout.startswith("Gexo 0.") and "tag:" in res.stdout
        assert "commit:" in res.stdout and "folder:" in res.stdout


def test_version_rules():
    P = gexo_tools.parse_version
    assert P("0.0.1") == (0, 0, 1) and P("v0.0.15") == (0, 0, 15) and P("1.2.99") == (1, 2, 99)
    for bad in ("0.0.100", "1.2", "1.2.3.4", "a.b.c", "v", "", "0.0.-1", "100.0.0"):
        assert P(bad) is None, bad
    C = gexo_tools.channel_of
    assert C((0, 0, 1)) == "alpha" and C((0, 0, 99)) == "alpha"
    assert C((0, 1, 0)) == "beta" and C((0, 99, 99)) == "beta"
    assert C((1, 0, 0)) == "release" and C((3, 2, 1)) == "release"


def test_project_version_valid():
    key = gexo_tools.parse_version(gexo_tools.project_version(ROOT_DIR))
    assert key is not None, "pyproject.toml version breaks the X.Y.Z (0-99) rule"


def publish(work, *tags):
    for tag in tags:
        commit(work, tag + ".txt")
        git(work, "tag", tag)
    git(work, "push", "-q", "origin", "main", "--tags")


@with_world
def test_version_channel(origin, work, install):
    _, out = run(gexo_tools.print_version, install)
    assert "Gexo 0.0.1 (alpha)" in out and "tag:     none" in out
    commit(work, "pyproject.toml", 'version = "1.0.0"\n')
    publish(work, "v1.0.0")
    git(install, "fetch", "-q", "--tags", "origin")
    git(install, "checkout", "-q", "v1.0.0")
    _, out = run(gexo_tools.print_version, install)
    assert "Gexo 1.0.0 (release)" in out and "tag:     v1.0.0" in out


@with_world
def test_update_channels(origin, work, install):
    publish(work, "v0.0.3", "v0.0.20", "v0.1.0", "v0.2.5", "v1.0.0", "v1.0.7", "v1.1.0",
            "notatag", "v0.0.100", "v2.3")
    # newest of each kind is the latest; add newer alpha/beta after the release
    publish(work, "v0.3.0")
    tag_commit = lambda t: git(work, "rev-parse", t + "^{commit}")
    code, out = run(gexo_tools.update, "release", install)
    assert code == 0 and head(install) == tag_commit("v1.1.0"), out
    code, out = run(gexo_tools.update, "beta", install)
    assert code == 0 and head(install) == tag_commit("v1.1.0"), out  # release is the highest beta-or-better
    code, out = run(gexo_tools.update, "alpha", install)
    assert code == 0 and head(install) == tag_commit("v1.1.0"), out
    code, out = run(gexo_tools.update, "newest", install)
    assert code == 0 and head(install) == head(work), out


@with_world
def test_update_beta_before_release(origin, work, install):
    publish(work, "v0.0.5", "v0.1.2", "v0.0.9")
    code, out = run(gexo_tools.update, "beta", install)
    assert code == 0 and head(install) == git(work, "rev-parse", "v0.1.2^{commit}"), out
    code, out = run(gexo_tools.update, "release", install)
    assert code == 0 and "There is no release yet" in out and "--beta" in out, out


@with_world
def test_no_tags(origin, work, install):
    before = head(install)
    code, out = run(gexo_tools.update, "release", install)
    assert code == 0 and "There is no release yet" in out and "--newest" in out, out
    code, out = run(gexo_tools.update, "alpha", install)
    assert code == 0 and "There is no published version yet" in out, out
    assert head(install) == before


@with_world
def test_newest_fast_forward(origin, work, install):
    commit(work, "new.txt")
    git(work, "push", "-q", "origin", "main")
    code, out = run(gexo_tools.update, "newest", install)
    assert code == 0, out
    assert head(install) == head(work)


@with_world
def test_get_version(origin, work, install):
    publish(work, "v0.0.1", "v0.0.15", "v0.1.0")
    code, out = run(gexo_tools.get, "0.0.15", install)
    assert code == 0 and head(install) == git(work, "rev-parse", "v0.0.15^{commit}"), out
    code, out = run(gexo_tools.get, "v0.0.1", install)   # downgrade, with or without v
    assert code == 0 and head(install) == git(work, "rev-parse", "v0.0.1^{commit}"), out
    before = head(install)
    code, out = run(gexo_tools.get, "0.0.7", install)
    assert code == 1 and "There is no version 0.0.7" in out and head(install) == before
    code, out = run(gexo_tools.get, "0.0.100", install)
    assert code == 1 and "not a version" in out
    code, out = run(gexo_tools.list_versions, install)
    assert code == 0, out
    lines = out.splitlines()
    assert "0.1.0" in lines[1] and "beta" in lines[1], out       # newest first
    assert "0.0.1" in out and "you have this" in out


@with_world
def test_dirty_refused(origin, work, install):
    publish(work, "v0.0.2")
    with open(os.path.join(install, "pyproject.toml"), "a") as f:
        f.write("# local edit\n")
    before = head(install)
    for fn, arg in ((gexo_tools.update, "newest"), (gexo_tools.get, "0.0.2")):
        code, out = run(fn, arg, install)
        assert code == 1 and "uncommitted" in out, out
        assert head(install) == before


@with_world
def test_unpushed_refused(origin, work, install):
    commit(install, "mine.txt")
    publish(work, "v1.0.0")
    before = head(install)
    for fn, arg in ((gexo_tools.update, "newest"), (gexo_tools.update, "release"),
                    (gexo_tools.get, "1.0.0")):
        code, out = run(fn, arg, install)
        assert code == 1 and "not on origin" in out, out
        assert head(install) == before


@with_world
def test_up_to_date(origin, work, install):
    code, out = run(gexo_tools.update, "newest", install)
    assert code == 0 and "Already there" in out
    publish(work, "v1.0.0")
    run(gexo_tools.update, "release", install)
    code, out = run(gexo_tools.update, "release", install)
    assert code == 0 and "Already there" in out


def test_not_a_clone():
    with tempfile.TemporaryDirectory(dir=BASE) as folder:
        code, out = run(gexo_tools.update, "release", folder)
        assert code == 1 and "not a git clone" in out


def test_bad_option():
    code, out = run(gexo_tools.run_update, ["--nope"])
    assert code == 1 and "unknown option" in out
    code, out = run(gexo_tools.run_get, [])
    assert code == 1 and "Usage: gexo get" in out


def test_easter_eggs():
    res = cli("coffee")
    assert res.returncode == 0 and "coffee" in res.stdout and "break" in res.stdout
    res = cli("--origin")
    assert res.returncode == 0 and "Geonex" in res.stdout and "2026" in res.stdout


def test_download_gvm():
    """Prebuilt GVM from a Release: only on an exact tag, checksum checked."""
    import hashlib
    import http.server
    import tarfile
    import threading
    target = gexo_tools.gvm_target()
    if target is None or target.endswith("windows-msvc"):
        return
    with tempfile.TemporaryDirectory(dir=BASE) as folder:
        origin, work, install = make_world(folder)
        git(install, "remote", "set-url", "origin", "https://github.com/someone/Gexo.git")
        git(install, "tag", "v0.0.2")
        site = os.path.join(folder, "site")
        os.makedirs(os.path.join(site, "v0.0.2"))
        fake = os.path.join(folder, "gvm")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(fake, 0o755)
        name = f"gvm-v0.0.2-{target}.tar.gz"
        archive = os.path.join(site, "v0.0.2", name)
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(fake, arcname="gvm")
        digest = hashlib.sha256(open(archive, "rb").read()).hexdigest()
        sums = os.path.join(site, "v0.0.2", "SHA256SUMS")

        handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=site, **k)
        http.server.SimpleHTTPRequestHandler.log_message = lambda *a: None
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        old = os.environ.get("GEXO_RELEASE_URL")
        os.environ["GEXO_RELEASE_URL"] = f"http://127.0.0.1:{server.server_port}"
        exe = os.path.join(install, "gvm", "target", "release", "gvm")
        try:
            with open(sums, "w") as f:
                f.write(f"{'0' * 64}  {name}\n")
            assert gexo_tools.download_gvm(install, quiet=True) is False  # bad checksum
            assert not os.path.exists(exe)
            with open(sums, "w") as f:
                f.write(f"{digest}  {name}\n")
            assert gexo_tools.download_gvm(install, quiet=True) is True
            assert os.path.exists(exe) and os.access(exe, os.X_OK)
            commit(install, "later.txt")  # no longer exactly on a tag
            assert gexo_tools.download_gvm(install, quiet=True) is False
        finally:
            server.shutdown()
            if old is None:
                os.environ.pop("GEXO_RELEASE_URL", None)
            else:
                os.environ["GEXO_RELEASE_URL"] = old


check("help lists commands and links", test_help)
check("bare gexo keeps first line, exit 1", test_bare)
check("gexo pip runs pip of this Python", test_pip)
check("version command", test_version_cmd)
check("version rules: X.Y.Z, 0-99, channels", test_version_rules)
check("pyproject version follows the rules", test_project_version_valid)
check("version shows channel and tag", test_version_channel)
check("update picks newest per channel", test_update_channels)
check("update --beta before any release", test_update_beta_before_release)
check("update with no tags", test_no_tags)
check("update --newest fast-forwards", test_newest_fast_forward)
check("get: up, down, unknown, invalid, list", test_get_version)
check("update/get refuse dirty tree", test_dirty_refused)
check("update/get refuse unpushed commits", test_unpushed_refused)
check("update already up to date", test_up_to_date)
check("update outside a git clone", test_not_a_clone)
check("bad options", test_bad_option)
check("hidden coffee and --origin", test_easter_eggs)
check("prebuilt GVM download from a Release", test_download_gvm)

print(f"\nResults: {passed} passed, {failed} failed")
if failed:
    sys.exit(1)
