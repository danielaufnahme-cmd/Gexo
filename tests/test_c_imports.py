"""C imports (`import c.NAME;`, `extern "lib" ...`): the C declaration
reader, the type table, library lookup and its error messages, the shipped
bindings in std/c/, and whole programs through `gexo run`, `gexo build
--native` and every GVM engine.

The SQLite tests are skipped where libsqlite3 is not installed.

    python tests/test_c_imports.py
"""

import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT_DIR, os.path.dirname(os.path.abspath(__file__))):
    if path not in sys.path:
        sys.path.insert(0, path)

from compiler import c_imports  # noqa: E402
from compiler.lexer import lex  # noqa: E402
from compiler.parser import Parser  # noqa: E402
from compiler.semantic import SemanticAnalyzer, SemanticError  # noqa: E402
from c_programs import has_library  # noqa: E402

GEXO = os.path.join(ROOT_DIR, "gexo.py")
HAS_SQLITE = has_library("sqlite3")
HAS_COMPILER = c_imports.find_compiler() is not None
skipped = []


def read(source):
    """{name: (result kind, [param kinds], reason)} for C declarations."""
    reader = c_imports.DeclarationReader()
    reader.read_all(c_imports.tokenize(source))
    out = {}
    for name, (result, params, variadic, tokens) in reader.functions.items():
        kind, kinds, reason, _ = c_imports._signature(reader.types, name, result, params, variadic, tokens)
        out[name] = (kind, [k for _, k in kinds], reason)
    return out


def analyze(source, path=None):
    program = Parser(lex(source)).parse_program()
    SemanticAnalyzer(path).analyze(program) if path else SemanticAnalyzer().analyze(program)
    return program


def gexo(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, GEXO, *args], cwd=cwd, capture_output=True, text=True,
                          env=dict(os.environ, **(env or {})))


# ------------------------------------------------------------ declarations

def test_reader_maps_c_types():
    got = read("""
        typedef unsigned long size_t;
        typedef struct sqlite3 sqlite3;
        typedef long long sqlite3_int64;
        typedef int (*callback)(void *, int);
        typedef struct { int quot, rem; } div_t;
        size_t strlen(const char *s);
        double cos(double);
        float sqrtf(float x);
        signed char sc(unsigned short u, short s);
        _Bool flag(void);
        sqlite3_int64 big(unsigned int u, long l, unsigned long long ull);
        int open(const char *name, sqlite3 **db);
        const unsigned char *text(sqlite3 *db, int i);
        char *copy(char *dest, const char *src);
        void run(callback cb, void *arg);
        div_t div(int n, int d);
        int printf(const char *format, ...);
        long double cosl(long double x);
        int many(int a, int b, int c, int d, int e, int f, int g, int h, int i);
        static int hidden(int x);
        extern int variable;
    """)
    # size_t is 64 bits everywhere Gexo runs (also where `long` is 32).
    assert got["strlen"] == ("u64", ["str"], None), got["strlen"]
    assert got["cos"] == ("f64", ["f64"], None)
    assert got["sqrtf"] == ("f32", ["f32"], None)
    assert got["sc"] == ("i8", ["u16", "i16"], None)
    assert got["flag"] == ("bool", [], None)
    assert got["big"] == ("i64", ["u32", "long", "u64"], None)
    assert got["open"] == ("i32", ["str", "ptr"], None)
    # A `char *` result is copied into a string; `const unsigned char *` too.
    assert got["text"] == ("str", ["ptr", "i32"], None)
    # A writable `char *` parameter is a pointer (C may write into it).
    assert got["copy"] == ("str", ["ptr", "str"], None)
    # Function pointers are opaque pointers.
    assert got["run"] == ("void", ["ptr", "ptr"], None)
    assert "struct by value" in got["div"][2] and "div_t" in got["div"][2]
    assert "variable number of arguments" in got["printf"][2]
    assert "long double" in got["cosl"][2]
    assert "9 parameters" in got["many"][2]
    assert "hidden" not in got and "variable" not in got


def test_prototype_text_is_tidy():
    reader = c_imports.DeclarationReader()
    reader.read_all(c_imports.tokenize("extern int sqlite3_open ( const char * __restrict filename , sqlite3 ** ppDb ) "
                                       "__attribute__((nonnull(1)));"))
    tokens = reader.functions["sqlite3_open"][3]
    assert c_imports.prototype_text(tokens) == "int sqlite3_open(const char *filename, sqlite3 **ppDb)", \
        c_imports.prototype_text(tokens)


def test_constants_from_defines():
    macros = {"A": "100", "B": "(A + 1)", "C": "(B << 2)", "F": "1.5e3", "H": "0x10", "NEG": "(-1)",
              "S": '"text"', "LOOP": "LOOP", "U": "10UL", "X": "(A | H)"}
    values = {name: c_imports._evaluate(name, macros) for name in macros}
    assert values["A"] == 100 and values["B"] == 101 and values["C"] == 404, values
    assert values["F"] == 1500.0 and values["H"] == 16 and values["NEG"] == -1, values
    assert values["S"] is None and values["LOOP"] is None, values
    assert values["U"] == 10 and values["X"] == 116, values


def test_manual_kinds():
    kind = c_imports.manual_kind
    assert kind(["const", "char"], 1, True) == "str"
    assert kind(["char"], 1, True) == "ptr"  # C may write into it
    assert kind(["const", "unsigned", "char"], 1, True) == "str"
    assert kind(["char"], 1, False) == "str"
    assert kind(["unsigned", "int"], 0, True) == "u32"
    assert kind(["size_t"], 0, True) == "u64"
    assert kind(["int64_t"], 0, True) == "i64"
    assert kind(["sqlite3"], 2, True) == "ptr"
    assert kind(["void"], 0, False) == "void"
    for words, stars in ((["long", "double"], 0), (["struct", "tm"], 0), (["sqlite3"], 0), ([], 1)):
        try:
            kind(words, stars, True)
            raise AssertionError(f"{words} should be unsupported")
        except c_imports.Unsupported:
            pass


# ------------------------------------------------------------ libraries

def test_missing_library_has_the_install_command():
    old = os.environ.get("GEXO_OS")
    try:
        for system, command in (("arch", "sudo pacman -S sqlite"), ("debian", "sudo apt install libsqlite3-dev"),
                                ("fedora", "sudo dnf install sqlite-devel"), ("macos", "brew install sqlite")):
            os.environ["GEXO_OS"] = system
            help, notes = c_imports.install_help("sqlite3")
            assert command in help, (system, help)
            assert len(notes) == 1 and system.capitalize()[:3] not in notes[0].message[:20], notes
        os.environ["GEXO_OS"] = "windows"
        help, _ = c_imports.install_help("sqlite3")
        assert "sqlite3.dll" in help and "sqlite.org" in help, help
        os.environ["GEXO_OS"] = "linux"
        help, _ = c_imports.install_help("foo")
        assert "package manager" in help, help
    finally:
        if old is None:
            os.environ.pop("GEXO_OS", None)
        else:
            os.environ["GEXO_OS"] = old
    try:
        c_imports.find_library("gexo_surely_missing")
        raise AssertionError("found a missing library")
    except c_imports.CError as error:
        assert error.message == "cannot find the C library `gexo_surely_missing`"


def test_playground_has_no_c():
    real = sys.platform
    sys.platform = "emscripten"
    try:
        c_imports.find_library("m")
        raise AssertionError("C in the playground")
    except c_imports.CError as error:
        assert error.message == "C libraries are not available in the playground"
    finally:
        sys.platform = real


def test_headers_give_every_function():
    if not HAS_COMPILER:
        skipped.append("headers (no C compiler)")
        return
    functions, constants = c_imports.read_headers(["math.h"], "m")
    assert functions["cos"][0] == "f64" and [k for _, k in functions["cos"][1]] == ["f64"], functions["cos"]
    assert "M_PI" in constants and abs(constants["M_PI"] - 3.141592653589793) < 1e-15
    functions, constants = c_imports.read_headers(["stdlib.h", "string.h", "stdio.h", "ctype.h", "time.h"], "c")
    assert functions["strlen"][0] == "u64" and functions["getenv"][0] == "str"
    assert [k for _, k in functions["strcpy"][1]] == ["ptr", "str"], functions["strcpy"]
    assert "variable number" in functions["printf"][2]
    assert constants.get("EOF") == -1
    if HAS_SQLITE and os.path.exists("/usr/include/sqlite3.h"):
        functions, constants = c_imports.read_headers(["sqlite3.h"], "sqlite3")
        assert len(functions) > 200, len(functions)
        assert functions["sqlite3_open"][3] == "int sqlite3_open(const char *filename, sqlite3 **ppDb)"
        assert constants["SQLITE_ROW"] == 100 and constants["SQLITE_OK"] == 0


def test_curated_bindings_match_the_headers():
    """std/c/*.gx (used without a C compiler) must say what the headers say."""
    if not HAS_COMPILER:
        skipped.append("curated vs headers (no C compiler)")
        return
    for name in ("m", "libc", "sqlite3"):
        if name == "sqlite3" and not (HAS_SQLITE and c_imports.read_headers(["sqlite3.h"], "sqlite3")):
            continue
        info = c_imports.KNOWN[name]
        functions, constants = c_imports.read_headers(info["headers"], info["library"])
        program = Parser(lex(open(c_imports.curated_file(name)).read())).parse_program()
        checked = 0
        for node in program.statements:
            extern = getattr(node, "extern", None)
            if extern is None:
                continue
            result, params, reason, _ = functions[extern["symbol"]]
            assert reason is None, (name, extern["symbol"], reason)
            # long and long long are the same size here; the names may differ.
            same = {"long": "i64", "ulong": "u64"}
            want = [same.get(k, k) for _, k in params], same.get(result, result)
            got = [same.get(k, k) for k in extern["params"]], same.get(extern["result"], extern["result"])
            assert got == want, (name, extern["symbol"], got, want)
            checked += 1
        assert checked >= 10, (name, checked)


def test_curated_fallback_without_headers():
    program_text = "import c.m;\nimport c.libc;\nprintln(m.cos(0.0) + m.M_PI);\nprintln(libc.strlen(\"abc\"));\n"
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "main.gx")
        with open(path, "w") as f:
            f.write(program_text)
        result = gexo("run", path, env={"GEXO_C_NO_HEADERS": "1"})
        assert result.stdout == "4.141592653589793\n3\n", result.stdout + result.stderr
        # A library without shipped bindings needs the compiler.
        with open(path, "w") as f:
            f.write("import c.gexo_test_has_no_bindings;\n")
        result = gexo("check", path, env={"GEXO_C_NO_HEADERS": "1"})
        assert "cannot find the C library" in result.stdout + result.stderr, result.stdout + result.stderr


# ------------------------------------------------------------ programs

def test_only_used_constants_are_compiled():
    program = analyze("import c.m;\nprintln(m.M_PI);\n")
    names = [getattr(s, "name", None) for s in program.statements]
    constants = [n for n in names if n and n.startswith("c.m.M_")]
    assert constants == ["c.m.M_PI"], constants


def test_c_ptr_needs_an_import_for_helpers():
    try:
        analyze("c.ptr p = c.box();\n")
        raise AssertionError("c.box without an import")
    except SemanticError as error:
        assert "module `c`" in str(error), str(error)
    analyze("import c;\nc.ptr p = c.box();\nc.free(p);\n")


def test_demos_run_in_every_engine():
    demos = [("c_libm.gx", None), ("c_extern.gx", None), ("c_sqlite.gx", "sqlite3")]
    programs = os.path.join(ROOT_DIR, "gvm", "tests", "programs")
    for name, needs in demos:
        if needs and not has_library(needs):
            skipped.append(f"{name} (no {needs})")
            continue
        want = open(os.path.join(programs, name[:-3] + ".out")).read()
        for mode in ("checked", "fast", "jit"):
            result = gexo("run", os.path.join(programs, name), env={"GVM_MODE": mode})
            assert result.stdout == want, (name, mode, result.stdout + result.stderr)


def test_native_executable_with_sqlite():
    if not HAS_SQLITE:
        skipped.append("native sqlite (no sqlite3)")
        return
    example = os.path.join(ROOT_DIR, "examples", "c_sqlite.gx")
    with tempfile.TemporaryDirectory() as folder:
        source = os.path.join(folder, "demo.gx")
        with open(source, "w") as f:
            f.write(open(example).read())
        build = gexo("build", "--native", "demo.gx", cwd=folder)
        assert build.returncode == 0, build.stdout + build.stderr
        exe = os.path.join(folder, "demo" + (".exe" if os.name == "nt" else ""))
        result = subprocess.run([exe], capture_output=True, text=True)
        assert result.returncode == 0 and "Ada" in result.stdout, result.stdout + result.stderr
        if sys.platform.startswith("linux"):
            # Found with dlopen when it runs: not linked to libsqlite3.
            ldd = subprocess.run(["ldd", exe], capture_output=True, text=True).stdout
            assert "sqlite" not in ldd, ldd


def test_missing_library_at_run_time():
    """A .gxb built where a library was installed, run where it is not."""
    import json
    from gexo import bytecode_document, compile_source
    doc = bytecode_document(compile_source("import c.libc;\nprintln(1);\nprintln(libc.abs(-2));\n")[2])
    doc["c_functions"]["c.libc.abs"].update(library="gexo_gone", files=["libgexo_gone.so.1"])
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "p.gxb")
        with open(path, "w") as f:
            json.dump(doc, f)
        for mode in ("checked", "fast", "jit"):
            result = gexo("run", path, env={"GVM_MODE": mode})
            out = result.stdout + result.stderr
            assert result.returncode == 1 and out.startswith("1\n"), (mode, out)
            assert "cannot load the C library `gexo_gone`" in out, (mode, out)
            assert "cannot load the C library `gexo_gone`" in out, (mode, out)


TESTS = [value for name, value in sorted(globals().items()) if name.startswith("test_")]

if __name__ == "__main__":
    failed = 0
    for test in TESTS:
        try:
            test()
            print(f"PASS: {test.__name__}")
        except Exception as error:  # noqa: BLE001
            failed += 1
            print(f"FAIL: {test.__name__}: {type(error).__name__}: {error}")
    for name in skipped:
        print(f"SKIP: {name}")
    print(f"\nResults: {len(TESTS) - failed} passed, {failed} failed")
    if failed:
        sys.exit(1)
