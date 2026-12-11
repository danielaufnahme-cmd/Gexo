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
    commit(work, "pyproject.toml", 'version = "0.1.0"\n')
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
                     "update", "update --beta", "version", "help",
                     "https://github.com/danielaufnahme-cmd/Gexo", "https://getgexo.dev"):
            assert word in res.stdout, (argv, word)


def test_bare():
    res = cli()
    assert res.returncode == 1
    assert res.stdout.splitlines()[0] == "GEXO: no file to compile given"
    assert "update --beta" in res.stdout


def test_version_cmd():
    for flag in ("version", "--version"):
        res = cli(flag)
        assert res.returncode == 0
        assert "Gexo 0." in res.stdout and "channel:" in res.stdout
        assert "commit:" in res.stdout and "folder:" in res.stdout


@with_world
def test_version_channel(origin, work, install):
    _, out = run(gexo_tools.print_version, install)
    assert "channel: beta" in out and "Gexo 0.1.0" in out
    git(work, "tag", "v0.1.0")
    git(work, "push", "-q", "origin", "v0.1.0")
    git(install, "fetch", "-q", "--tags", "origin")
    git(install, "checkout", "-q", "v0.1.0")
    _, out = run(gexo_tools.print_version, install)
    assert "channel: release" in out


@with_world
def test_release_highest_tag(origin, work, install):
    for tag in ("v0.1.0", "v0.2.0", "v0.10.0", "v0.9.5", "notatag"):
        commit(work, tag + ".txt")
        git(work, "tag", tag)
    git(work, "push", "-q", "origin", "main", "--tags")
    expected = git(work, "rev-parse", "v0.10.0^{commit}")
    code, out = run(gexo_tools.update, beta=False, root=install)
    assert code == 0, out
    assert head(install) == expected, out
    assert "channel: release" in out and "->" in out


@with_world
def test_no_tags(origin, work, install):
    before = head(install)
    code, out = run(gexo_tools.update, beta=False, root=install)
    assert code == 0
    assert "There is no release yet. You are on beta; use `gexo update --beta`." in out
    assert head(install) == before


@with_world
def test_beta_fast_forward(origin, work, install):
    commit(work, "new.txt")
    git(work, "push", "-q", "origin", "main")
    code, out = run(gexo_tools.update, beta=True, root=install)
    assert code == 0, out
    assert head(install) == head(work)
    assert "channel: beta" in out


@with_world
def test_dirty_refused(origin, work, install):
    commit(work, "new.txt")
    git(work, "push", "-q", "origin", "main")
    with open(os.path.join(install, "pyproject.toml"), "a") as f:
        f.write("# local edit\n")
    before = head(install)
    code, out = run(gexo_tools.update, beta=True, root=install)
    assert code == 1 and "uncommitted" in out
    assert head(install) == before


@with_world
def test_unpushed_refused(origin, work, install):
    commit(install, "mine.txt")
    git(work, "tag", "v1.0.0")
    git(work, "push", "-q", "origin", "v1.0.0")
    before = head(install)
    for beta in (True, False):
        code, out = run(gexo_tools.update, beta=beta, root=install)
        assert code == 1 and "not on origin" in out, out
        assert head(install) == before


@with_world
def test_up_to_date(origin, work, install):
    code, out = run(gexo_tools.update, beta=True, root=install)
    assert code == 0 and "Already up to date" in out
    git(work, "tag", "v1.0.0")
    git(work, "push", "-q", "origin", "v1.0.0")
    run(gexo_tools.update, beta=False, root=install)
    code, out = run(gexo_tools.update, beta=False, root=install)
    assert code == 0 and "Already up to date" in out


def test_not_a_clone():
    with tempfile.TemporaryDirectory(dir=BASE) as folder:
        code, out = run(gexo_tools.update, beta=False, root=folder)
        assert code == 1 and "not a git clone" in out


def test_bad_option():
    code, out = run(gexo_tools.run_update, ["--nope"])
    assert code == 1 and "unknown option" in out


check("help lists commands and links", test_help)
check("bare gexo keeps first line, exit 1", test_bare)
check("version command", test_version_cmd)
check("version channel beta/release", test_version_channel)
check("update picks highest release tag", test_release_highest_tag)
check("update with no tags", test_no_tags)
check("update --beta fast-forwards", test_beta_fast_forward)
check("update refuses dirty tree", test_dirty_refused)
check("update refuses unpushed commits", test_unpushed_refused)
check("update already up to date", test_up_to_date)
check("update outside a git clone", test_not_a_clone)
check("update rejects unknown option", test_bad_option)

print(f"\nResults: {passed} passed, {failed} failed")
if failed:
    sys.exit(1)
