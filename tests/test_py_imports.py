"""Python imports (`import py.math;`, compiler/py_imports.py,
gvm/runtime/src/pyffi.rs): end to end, in every engine.

Only standard modules and a local .py file are needed; the numpy test is
skipped when numpy is not installed (`gexo pip install numpy`).

    python tests/test_py_imports.py
"""

import json
import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler import py_imports  # noqa: E402
from compiler.codegen import CodeGenerator  # noqa: E402
from compiler.lexer import lex  # noqa: E402
from compiler.parser import Parser  # noqa: E402
from compiler.semantic import SemanticAnalyzer, SemanticError  # noqa: E402
from gexo import bytecode_document, find_gvm  # noqa: E402

passed = 0
failed = 0
skipped = 0


class Skip(Exception):
    pass


def check(name, fn):
    global passed, failed, skipped
    try:
        fn()
        passed += 1
        print(f"PASS: {name}")
    except Skip as why:
        skipped += 1
        print(f"SKIP: {name} ({why})")
    except Exception as error:
        failed += 1
        print(f"FAIL: {name} -> {type(error).__name__}: {error}")


def compile_in(folder, source, optimize=True):
    path = os.path.join(folder, "main.gx")
    with open(path, "w") as f:
        f.write(source)
    program = Parser(lex(source)).parse_program()
    SemanticAnalyzer(path).analyze(program)
    return bytecode_document(CodeGenerator(optimize=optimize).generate(program), path)


def run_in(folder, source, mode="", env=None):
    document = compile_in(folder, source)
    environment = dict(os.environ, GVM_MODE=mode, **(env or {}))
    return subprocess.run([find_gvm(), "-"], input=json.dumps(document), capture_output=True,
                          text=True, env=environment)


def build_native(folder, source):
    document = compile_in(folder, source)
    exe = os.path.join(folder, "program")
    result = subprocess.run([find_gvm(), "--native-out", exe, "-"], input=json.dumps(document),
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return exe + (".exe" if os.name == "nt" else "")


def semantic_error(source, folder=None):
    program = Parser(lex(source)).parse_program()
    try:
        SemanticAnalyzer(os.path.join(folder, "main.gx") if folder else None).analyze(program)
    except SemanticError as error:
        return error
    raise AssertionError("expected a compile error")


# ---------------------------------------------------------------- tests

def test_local_module_in_every_engine():
    """A helper.py next to the program, in the interpreters, the JIT and an
    executable."""
    source = ('import py.helper;\nimport py.math as m;\n'
              'py c = helper.Counter(5);\nc.add(2);\nint n = c.total;\nprintln(n);\n'
              'println(helper.join(["a", "b"], \'-\'));\nprintln(m.isclose(0.1 + 0.2, 0.3));\n')
    helper = ("class Counter:\n    def __init__(self, n):\n        self.total = n\n"
              "    def add(self, k):\n        self.total += k\n\n"
              "def join(parts, sep):\n    return sep.join(parts)\n")
    expected = "7\na-b\nTrue\n"
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, "helper.py"), "w") as f:
            f.write(helper)
        for mode in ("checked", "fast", "interp", "jit"):
            result = run_in(folder, source, mode)
            assert result.stdout == expected, (mode, result.stdout, result.stderr)
        exe = build_native(folder, source)
        result = subprocess.run([exe], capture_output=True, text=True)
        assert result.stdout == expected, (result.stdout, result.stderr)


def test_python_section():
    with tempfile.TemporaryDirectory() as folder:
        document = compile_in(folder, "import py.json;\nprintln(json.dumps(1));\n")
        python = document["python"]
        assert python["path"][0] == os.path.dirname(os.path.join(folder, "main.gx")), python["path"][:2]
        roots = [os.path.realpath(p) for p in python["path"]]
        assert os.path.realpath(ROOT_DIR) not in roots, "gexo's own folder is not a Python path"
        assert python["executable"] == sys.executable
        assert python["version"] == f"{sys.version_info[0]}.{sys.version_info[1]}"
        assert python["lib"] and os.path.exists(python["lib"]), python["lib"]
        assert "python" not in compile_in(folder, "println(1);\n")


def test_missing_package_help():
    with tempfile.TemporaryDirectory() as folder:
        error = semantic_error("import py.surely_not_installed_gexo;\n", folder)
        assert "cannot find the Python module `surely_not_installed_gexo`" in str(error), str(error)
        assert error.diagnostic.help == "install it with: gexo pip install surely_not_installed_gexo"
        saved = py_imports.find_module
        py_imports.find_module = lambda name, folder: False
        try:
            error = semantic_error("import py.cv2;\n", folder)
            assert error.diagnostic.help == "install it with: gexo pip install opencv-python"
            error = semantic_error("import py.sklearn.linear_model as lm;\n", folder)
            assert error.diagnostic.help == "install it with: gexo pip install scikit-learn"
        finally:
            py_imports.find_module = saved


def test_playground_has_no_python():
    saved = sys.platform
    sys.platform = "emscripten"
    try:
        error = semantic_error("import py.math;\nprintln(math.pi);\n")
    finally:
        sys.platform = saved
    assert str(error).startswith(py_imports.PLAYGROUND_MESSAGE), str(error)


def test_python_unavailable_is_a_clean_error():
    source = 'import py.math;\nprintln("before");\nprintln(math.pi);\n'
    with tempfile.TemporaryDirectory() as folder:
        for mode in ("checked", "jit"):
            result = run_in(folder, source, mode, {"GEXO_PYTHON_LIB": os.path.join(folder, "none.so")})
            out = result.stdout + result.stderr
            assert result.returncode == 1, out
            assert "Python is not available: cannot load the Python library" in out, out
            assert "Traceback" not in out and "panicked" not in out, out
        # An executable whose recorded library is gone still finds this
        # Python's library by its usual name (or stops cleanly).
        document = compile_in(folder, source)
        document["python"]["lib"] = os.path.join(folder, "moved", "libpython.so")
        result = subprocess.run([find_gvm(), "-"], input=json.dumps(document), capture_output=True,
                                text=True)
        out = result.stdout + result.stderr
        assert (result.returncode == 0 and out.startswith("before\n3.14159")) or \
            "Python is not available" in out, out


def test_programs_without_python_do_not_load_it():
    if not sys.platform.startswith("linux"):
        raise Skip("uses LD_DEBUG (Linux)")
    with tempfile.TemporaryDirectory() as folder:
        plain = run_in(folder, "println(1);\n", "jit", {"LD_DEBUG": "files"})
        assert plain.stdout == "1\n"
        assert "libpython" not in plain.stderr
        with_python = run_in(folder, "import py.math;\nprintln(math.pi);\n", "jit", {"LD_DEBUG": "files"})
        assert "libpython" in with_python.stderr


def test_memory_stays_bounded():
    """Python values that are no longer reachable are given back: a loop
    that makes 600 MB of Python objects stays small, in every engine."""
    source = ('import py.builtins as b;\nint total = 0;\npy keep = null;\n'
              'for (int i = 0; i < 60000; i++) {\n    py chunk = b.bytearray(10000);\n'
              '    py[] pair = [chunk, b.list([i])];\n    total += len(pair[0]);\n    keep = pair[1];\n}\n'
              'println(total);\nprintln(keep);\n')
    expected = "600000000\n[59999]\n"
    with tempfile.TemporaryDirectory() as folder:
        for mode in ("checked", "fast", "jit", "native"):
            if mode == "native":
                exe = build_native(folder, source)
                result = subprocess.run([exe], capture_output=True, text=True)
            else:
                result = run_in(folder, source, mode)
            assert result.stdout == expected, (mode, result.stdout, result.stderr)
    if os.name != "nt":
        import resource  # not on Windows
        peak_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        if sys.platform == "darwin":
            peak_kb //= 1024
        assert peak_kb < 300 * 1024, f"a run used {peak_kb} KB"


def test_output_order_with_python_prints():
    source = ('import py.builtins as b;\nprintln("one");\npy p = b.__import__("sys").stdout;\n'
              'p.write("two");\nprint("three");\nprintln("!");\np.write("four");\n')
    with tempfile.TemporaryDirectory() as folder:
        for mode in ("checked", "jit"):
            result = run_in(folder, source, mode)
            assert result.stdout == "one\ntwothree!\nfour", (mode, result.stdout, result.stderr)


def test_numpy_if_installed():
    if not py_imports.find_module("numpy", None):
        raise Skip("numpy is not installed")
    source = ("import py.numpy as np;\npy a = np.arange(6).reshape(2, 3);\nprintln(a.sum());\n"
              "float mean = a.mean();\nprintln(mean);\nprintln(a.shape);\nprintln(np.array_equal(np.array([1.5, 2.5]), [1.5, 2.5]));\n")
    with tempfile.TemporaryDirectory() as folder:
        for mode in ("checked", "jit"):
            result = run_in(folder, source, mode)
            assert result.stdout == "15\n2.5\n(2, 3)\nTrue\n", (mode, result.stdout, result.stderr)


def test_benchmark_matches_python():
    bench = os.path.join(ROOT_DIR, "gvm", "bench")
    with open(os.path.join(bench, "py_calls.gx")) as f:
        source = f.read()
    expected = subprocess.run([sys.executable, os.path.join(bench, "py_calls.py")],
                              capture_output=True, text=True).stdout
    with tempfile.TemporaryDirectory() as folder:
        result = run_in(folder, source, "jit")
    assert result.stdout == expected, (result.stdout, expected)


TESTS = [
    ("a local .py module in every engine and an executable", test_local_module_in_every_engine),
    ("the bytecode records this Python", test_python_section),
    ("a missing package names the pip package", test_missing_package_help),
    ("the playground has no Python", test_playground_has_no_python),
    ("no Python library: a clean runtime error", test_python_unavailable_is_a_clean_error),
    ("programs without py imports never load Python", test_programs_without_python_do_not_load_it),
    ("memory stays bounded (the collector frees Python values)", test_memory_stays_bounded),
    ("Gexo and Python output in order", test_output_order_with_python_prints),
    ("numpy (when installed)", test_numpy_if_installed),
    ("gvm/bench/py_calls.gx prints what Python prints", test_benchmark_matches_python),
]


if __name__ == "__main__":
    for name, fn in TESTS:
        check(name, fn)
    print(f"\nResults: {passed} passed, {failed} failed, {skipped} skipped")
    if failed:
        sys.exit(1)
