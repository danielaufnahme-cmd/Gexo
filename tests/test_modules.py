"""Modules (`import utils;`, `import lib.utils;`) and the standard library
(std/*.gx: math, strings, files, io).

Multi-file programs are written into a temporary folder. Every standard
library program runs eight ways like tests/test_differential.py (optimized
and plain bytecode, on the fast and checked loops, the JIT and as a native
executable) and all must print the same.

    python tests/test_modules.py
"""

import json
import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler.codegen import CodeGenerator  # noqa: E402
from compiler.lexer import lex  # noqa: E402
from compiler.parser import Parser  # noqa: E402
from compiler.semantic import SemanticAnalyzer, SemanticError  # noqa: E402
from gexo import bytecode_document, find_gvm  # noqa: E402

GEXO = os.path.join(ROOT_DIR, "gexo.py")
WAYS = [(True, "fast"), (True, "checked"), (False, "fast"), (False, "checked"),
        (True, "jit"), (False, "jit"), (True, "native"), (False, "native")]


def write_files(folder, files):
    for name, text in files.items():
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)


def compile_file(path, optimize=True):
    with open(path) as f:
        source = f.read()
    program = Parser(lex(source)).parse_program()
    SemanticAnalyzer(path).analyze(program)
    return CodeGenerator(optimize=optimize).generate(program)


def run_way(path, optimize, mode, stdin="", cwd=None):
    document = json.dumps(bytecode_document(compile_file(path, optimize), os.path.basename(path)))
    if mode == "native":
        with tempfile.TemporaryDirectory() as folder:
            exe = os.path.join(folder, "program")
            build = subprocess.run([find_gvm(), "--native-out", exe, "-"], input=document,
                                   capture_output=True, text=True)
            if build.returncode != 0:
                return "build failed: " + build.stdout + build.stderr
            if os.name == "nt":
                exe += ".exe"
            return subprocess.run([exe], input=stdin, capture_output=True, text=True, cwd=cwd).stdout
    with tempfile.TemporaryDirectory() as folder:
        gxb = os.path.join(folder, "p.gxb")
        with open(gxb, "w") as f:
            f.write(document)
        result = subprocess.run([find_gvm(), gxb], input=stdin, capture_output=True, text=True,
                                cwd=cwd, env=dict(os.environ, GVM_MODE=mode))
    return result.stdout


def all_ways(path, stdin="", cwd=None, before=None):
    """The output, after checking that all eight ways print the same."""
    outputs = {}
    for optimize, mode in WAYS:
        if before is not None:
            before()
        outputs[(optimize, mode)] = run_way(path, optimize, mode, stdin, cwd)
    reference = outputs[(False, "checked")]
    for way, got in outputs.items():
        assert got == reference, f"{way}:\n  expected {reference!r}\n  got      {got!r}"
    return reference


def run_program(files, main="main.gx", stdin="", before=None):
    with tempfile.TemporaryDirectory() as folder:
        write_files(folder, files)
        return all_ways(os.path.join(folder, main), stdin, folder, before)


def compile_error(files, main="main.gx"):
    with tempfile.TemporaryDirectory() as folder:
        write_files(folder, files)
        try:
            compile_file(os.path.join(folder, main))
        except (SyntaxError, SemanticError) as error:
            path = getattr(error, "path", None)
            return str(error), (os.path.relpath(path, folder) if path and not path.startswith("<") else path)
    raise AssertionError("expected a compile error")


def gexo_cli(files, *args, stdin=""):
    with tempfile.TemporaryDirectory() as folder:
        write_files(folder, files)
        result = subprocess.run([sys.executable, GEXO, *args], capture_output=True, text=True,
                                cwd=folder, input=stdin, env=dict(os.environ, NO_COLOR="1"))
        return result.stdout + result.stderr, result.returncode


# ---------------------------------------------------------------- modules

def test_module_functions_globals_and_nested_paths():
    out = run_program({
        "main.gx": "import utils;\nimport lib.shapes;\n"
                   "println(utils.add(1, 2));\nprintln(utils.count);\nutils.bump();\nutils.bump();\n"
                   "println(utils.count);\nprintln(shapes.area(3));\nprintln(shapes.NAME);\n",
        "utils.gx": "int count = 10;\nint add(int a, int b) { return a + b; }\n"
                    "void bump() { count++; }\n",
        "lib/shapes.gx": "import sizes;\nstring NAME = \"square\";\n"
                         "int area(int side) { return side * side * sizes.SCALE; }\n",
        "lib/sizes.gx": "int SCALE = 2;\n",
    })
    assert out == "3\n10\n12\n18\nsquare\n"


def test_module_code_runs_once_at_first_import():
    out = run_program({
        "main.gx": "import a;\nimport b;\nprintln(\"main\");\nprintln(a.n + b.n);\n",
        "a.gx": "import shared;\nint n = shared.next();\nprintln(\"a\");\n",
        "b.gx": "import shared;\nint n = shared.next();\nprintln(\"b\");\n",
        "shared.gx": "int counter = 0;\nprintln(\"shared\");\n"
                     "int next() { counter++; return counter; }\n",
    })
    assert out == "shared\na\nb\nmain\n3\n"


def test_same_names_in_different_modules():
    out = run_program({
        "main.gx": "import a;\nimport b;\nint x = 1;\nint f() { return 100; }\n"
                   "println(x + a.x + b.x);\nprintln(f() + a.f() + b.f());\n",
        "a.gx": "int x = 10;\nint f() { return x; }\n",
        "b.gx": "int x = 1000;\nint f() { int x = 5; return x; }\n",
    })
    assert out == "1011\n115\n"


def test_import_cycle_is_an_error():
    message, path = compile_error({
        "main.gx": "import a;\n",
        "a.gx": "import b;\nint f() { return 1; }\n",
        "b.gx": "import a;\n",
    })
    assert "import cycle: `a` -> `b` -> `a`" in message, message
    assert path == "b.gx"


def test_standard_module_name_clash_is_an_error():
    message, _ = compile_error({"main.gx": "import math;\n", "math.gx": "int x = 1;\n"})
    assert "`math` is a standard module, and there is also a file `" in message


def test_error_in_imported_file_names_that_file():
    message, path = compile_error({
        "main.gx": "import utils;\nprintln(utils.f());\n",
        "utils.gx": "int f() {\n    return \"no\";\n}\n",
    })
    assert "mismatched types" in message and path == "utils.gx"
    message, path = compile_error({"main.gx": "import utils;\n", "utils.gx": "int x = ;\n"})
    assert path == "utils.gx"
    text, code = gexo_cli({"main.gx": "import utils;\n", "utils.gx": "int x = 1\n"}, "check", "main.gx")
    assert code == 1 and "--> utils.gx:1:" in text, text


def test_note_points_into_the_other_file():
    text, code = gexo_cli({"main.gx": "import math;\nprintln(math.sqrt(2));\n"}, "check", "main.gx")
    assert code == 1 and "--> main.gx:2:19" in text and "--> <std>/math.gx:" in text, text
    assert "builtin float sqrt(float x);" in text, text


def test_runtime_error_in_module_shows_its_file():
    files = {
        "main.gx": "import calc;\nprintln(calc.div(10, 2));\nprintln(calc.deep(1));\n",
        "calc.gx": "int div(int a, int b) {\n    return a / b;\n}\n"
                   "int deep(int x) {\n    if (x > 5) { return x; }\n    return div(x, 0) + deep(x + 1);\n}\n",
    }
    text, code = gexo_cli(files, "run", "main.gx")
    assert code == 1, text
    assert "--> calc.gx:2:16" in text, text
    assert "called from `calc.deep` at calc.gx:6:12" in text, text
    assert "called from `main` at main.gx:3:9" in text, text
    # The bytecode names a module's file as it was found (here: absolute).
    out = run_program(files)
    assert out.startswith("5\nRuntime error: division by zero at ") and out.endswith("calc.gx:2:16\n"), out


# ---------------------------------------------------------------- classes in modules

SHAPES = """
global int made = 0;
class Circle {
    float r;
    Circle(float r) { this.r = r; made++; }
    float area() { return 3.0 * r * r; }
    Circle bigger() { return new Circle(r * 2.0); }
}
class Box { Circle inner; Box next; }
Circle unit() { return new Circle(1.0); }
float total(Circle[] cs) { float t = 0.0; for (Circle c : cs) { t += c.area(); } return t; }
"""


def test_classes_in_modules():
    out = run_program({
        "main.gx": "import lib.shapes;\nshapes.Circle c = new shapes.Circle(2.0);\nprintln(c.area());\n"
                   "println(c);\nshapes.Circle[] cs = [c, shapes.unit(), c.bigger()];\n"
                   "println(shapes.total(cs));\ncs[1].r = 3.5;\nprintln(cs[1].area());\n"
                   "shapes.Box b = new shapes.Box();\nb.inner = c;\nb.next = b;\nprintln(b);\n"
                   "println(shapes.made);\nshapes.Circle none = null;\nprintln(none == null);\n"
                   "class Circle { int id; }\nCircle mine = new Circle();\nprintln(mine);\n",
        "lib/shapes.gx": SHAPES,
    })
    assert out == ("12.0\nCircle{r: 2.0}\n63.0\n36.75\nBox{inner: Circle{r: 2.0}, next: Box{...}}\n3\ntrue\n"
                   "Circle{id: 0}\n"), out


def test_module_class_errors():
    message, _ = compile_error({"main.gx": "import shapes;\nshapes.Square s = null;\n", "shapes.gx": SHAPES})
    assert "the module `shapes` has no class `Square`" in message, message
    message, _ = compile_error({"main.gx": "import shapes;\nshapes.Circle c = new shapes.Circle(1);\n",
                                "shapes.gx": SHAPES})
    assert "expects a float for `r`, but got an int" in message, message
    message, _ = compile_error({"main.gx": "import shapes;\nshapes.Circle c = shapes.unit();\nprintln(c.d);\n",
                                "shapes.gx": SHAPES})
    assert "the class `shapes.Circle` has no field `d`" in message, message
    # A class of one module is not the same type as a class of another.
    message, _ = compile_error({"main.gx": "import shapes;\nclass Circle { float r; }\n"
                                           "Circle c = shapes.unit();\n", "shapes.gx": SHAPES})
    assert "mismatched types" in message, message


def test_null_object_in_module_shows_its_file():
    files = {"main.gx": "import shapes;\nshapes.Box b = new shapes.Box();\nprintln(b.inner.area());\n",
             "shapes.gx": SHAPES}
    text, code = gexo_cli(files, "run", "main.gx")
    assert code == 1 and "error: null object" in text and "--> main.gx:3:9" in text, text


def test_build_makes_one_self_contained_file():
    with tempfile.TemporaryDirectory() as folder:
        write_files(folder, {"main.gx": "import utils;\nprintln(utils.twice(21));\n",
                             "utils.gx": "int twice(int x) { return x * 2; }\n"})
        subprocess.run([sys.executable, GEXO, "build", "main.gx"], cwd=folder, check=True,
                       capture_output=True)
        os.rename(os.path.join(folder, "utils.gx"), os.path.join(folder, "utils.gx.moved"))
        result = subprocess.run([find_gvm(), "main.gxb"], cwd=folder, capture_output=True, text=True)
        assert result.stdout == "42\n"


def test_zen_still_works_with_modules():
    text, code = gexo_cli({"main.gx": "import math;\nimport gexo.zen;\nprintln(math.abs(-2));\n"},
                          "run", "main.gx")
    assert code == 0 and text.startswith("The Zen of Gexo") and text.endswith("2\n"), text


def test_unused_module_functions_are_left_out():
    with tempfile.TemporaryDirectory() as folder:
        write_files(folder, {"main.gx": "import math;\nimport strings;\nprintln(math.max(1, 2));\n"})
        functions = compile_file(os.path.join(folder, "main.gx"))
        assert set(functions) == {"<main>"}, list(functions)


# ---------------------------------------------------------- standard library

MATH = """import math;
println(math.PI); println(math.E);
println(math.abs(-5)); println(math.abs(5)); println(math.fabs(-2.5));
println(math.min(3, -4)); println(math.max(3, -4)); println(math.fmin(0.5, 1.5)); println(math.fmax(0.5, 1.5));
println(math.clamp(15, 0, 10)); println(math.clamp(-1, 0, 10)); println(math.fclamp(0.25, 0.0, 1.0));
println(math.pow(2, 10)); println(math.pow(-3, 3)); println(math.pow(7, 0)); println(math.fpow(2.0, 0.5));
println(math.sqrt(16.0)); println(math.sqrt(2.0)); println(math.sqrt(-1.0));
println(math.floor(2.7)); println(math.floor(-2.5)); println(math.ceil(2.1)); println(math.round(2.5)); println(math.round(-2.5));
println(math.sin(0.5)); println(math.cos(0.5)); println(math.tan(0.5)); println(math.log(10.0)); println(math.exp(1.5)); println(math.log(0.0));
println(math.to_int(-2.7)); println(math.to_int(1000000000000000000.0)); println(math.to_float(3));
float total = 0.0;
for (int i = 1; i <= 100; i++) { total += math.sqrt(math.to_float(i)); }
println(total);
"""


def test_math():
    out = run_program({"main.gx": MATH})
    lines = out.splitlines()
    assert lines[:4] == ["3.141592653589793", "2.718281828459045", "5", "5"]
    assert lines[12:16] == ["1024", "-27", "1", "1.4142135623730951"]
    assert lines[16:19] == ["4.0", "1.4142135623730951", "nan"]
    assert lines[19:24] == ["2.0", "-3.0", "3.0", "3.0", "-3.0"]
    assert lines[-4:-1] == ["-2", "1000000000000000000", "3.0"]


def test_math_errors():
    assert run_program({"main.gx": "import math;\nprintln(1);\nprintln(math.pow(2, 64));\n"}) == \
        "1\nRuntime error: integer overflow at main.gx:3:9\n"
    assert run_program({"main.gx": "import math;\nprintln(math.pow(2, -1));\n"}) == \
        "Runtime error: math.pow needs an exponent of 0 or more at main.gx:2:9\n"
    assert run_program({"main.gx": "import math;\nfloat big = 1.0;\nfor (int i = 0; i < 400; i++) { big *= 10.0; }\nprintln(math.to_int(big));\n"}) == \
        "Runtime error: math.to_int: inf does not fit in an int at main.gx:4:9\n"


STRINGS = """import strings;
string word = "Héllo, Wörld";
println(strings.len(word)); println(strings.len(""));
println(strings.upper(word)); println(strings.lower(word)); println(strings.upper("straße"));
println("[" + strings.trim("  \tpadded   ") + "]");
println(strings.contains(word, "Wö")); println(strings.contains(word, "x"));
println(strings.starts_with(word, "Hé")); println(strings.ends_with(word, "rld")); println(strings.ends_with(word, "Hé"));
println(strings.index_of(word, "W")); println(strings.index_of(word, "zz")); println(strings.index_of(word, ""));
println(strings.substring(word, 0, 5)); println(strings.substring(word, 7, 12)); println("[" + strings.substring(word, 3, 3) + "]");
println(strings.replace("a-b-c", "-", " + ")); println(strings.replace("aaa", "a", "aa"));
println(strings.repeat("ab", 3)); println("[" + strings.repeat("ab", 0) + "]");
println(strings.to_int("42") + strings.to_int(" -7 ")); println(strings.to_float("2.5") * 2.0); println(strings.to_float("1e3"));
println(strings.from_int(-12) + "/" + strings.from_float(0.1) + "/" + strings.from_float(100000000000000000000.0) + "/" + strings.from_bool(false));
string built = "";
for (int i = 0; i < 5; i++) { built += strings.from_int(i * i) + ","; }
println(built);
println(strings.len(strings.repeat("xyz", 1000)));
"""


def test_strings():
    out = run_program({"main.gx": STRINGS})
    assert out == (
        "12\n0\nHÉLLO, WÖRLD\nhéllo, wörld\nSTRASSE\n[padded]\ntrue\nfalse\ntrue\ntrue\nfalse\n"
        "7\n-1\n0\nHéllo\nWörld\n[]\na + b + c\naaaaaa\nababab\n[]\n35\n5.0\n1000.0\n"
        "-12/0.1/1e+20/false\n0,1,4,9,16,\n3000\n"
    ), out


def test_string_errors():
    def error(code):
        return run_program({"main.gx": "import strings;\n" + code + "\n"})

    assert error('println(strings.to_int("12a"));') == \
        'Runtime error: cannot turn "12a" into an int at main.gx:2:9\n'
    assert error('println(strings.to_int("99999999999999999999"));') == \
        'Runtime error: cannot turn "99999999999999999999" into an int at main.gx:2:9\n'
    assert error('println(strings.to_float(""));') == \
        'Runtime error: cannot turn "" into a float at main.gx:2:9\n'
    assert error('println(strings.substring("hello", 2, 9));') == \
        "Runtime error: substring(2, 9) is out of range for a string of length 5 at main.gx:2:9\n"
    assert error('println(strings.substring("hello", 3, 2));').startswith("Runtime error: substring(3, 2)")
    assert error('println(strings.replace("abc", "", "x"));') == \
        'Runtime error: strings.replace needs a text to look for, not "" at main.gx:2:9\n'
    # An unused result of a call that can fail still fails.
    assert error('strings.to_int("x");\nprintln("not reached");') == \
        'Runtime error: cannot turn "x" into an int at main.gx:2:1\n'


def test_files():
    def clean(folder):
        def remove_output():
            path = os.path.join(folder, "out.txt")
            if os.path.exists(path):
                os.replace(path, os.path.join(folder, "old-out.txt"))
        return remove_output

    source = """import files;
println(files.exists("out.txt"));
files.write("out.txt", "first");
files.append("out.txt", " second");
println(files.read("out.txt"));
files.write("out.txt", "replaced");
println(files.read("out.txt"));
println(files.exists("out.txt"));
println(files.read("input.txt"));
files.read("missing.txt");
"""
    with tempfile.TemporaryDirectory() as folder:
        write_files(folder, {"main.gx": source, "input.txt": "héllo"})
        out = all_ways(os.path.join(folder, "main.gx"), cwd=folder, before=clean(folder))
    assert out == ('false\nfirst second\nreplaced\ntrue\nhéllo\n'
                   'Runtime error: cannot read "missing.txt": file not found at main.gx:10:1\n'), out


def test_file_errors():
    with tempfile.TemporaryDirectory() as folder:
        os.mkdir(os.path.join(folder, "adir"))
        with open(os.path.join(folder, "bad.txt"), "wb") as f:
            f.write(b"\xff\xfe")
        write_files(folder, {"a.gx": 'import files;\nprintln(files.read("adir"));\n',
                             "b.gx": 'import files;\nprintln(files.read("bad.txt"));\n',
                             "c.gx": 'import files;\nfiles.write("no/such/dir.txt", "x");\n'})
        assert all_ways(os.path.join(folder, "a.gx"), cwd=folder) == \
            'Runtime error: cannot read "adir": it is a folder at a.gx:2:9\n'
        assert all_ways(os.path.join(folder, "b.gx"), cwd=folder) == \
            'Runtime error: cannot read "bad.txt": it is not UTF-8 text at b.gx:2:9\n'
        assert all_ways(os.path.join(folder, "c.gx"), cwd=folder) == \
            'Runtime error: cannot write to "no/such/dir.txt": file not found at c.gx:2:1\n'


def test_read_lines_from_input():
    source = """import io;
import strings;
print("name? ");
string name = io.read_line();
println("hi " + name);
int total = 0;
string line = io.read_line();
while (!io.at_end()) {
    total += strings.to_int(line);
    line = io.read_line();
}
println(total);
println(io.at_end());
"""
    out = run_program({"main.gx": source}, stdin="Ada\r\n1\n2\n 39")
    assert out == "name? hi Ada\n42\ntrue\n"
    assert run_program({"main.gx": source}, stdin="") == "name? hi \n0\ntrue\n"


def test_gexo_run_passes_input_through():
    text, code = gexo_cli({"main.gx": 'import io;\nprintln("[" + io.read_line() + "]");\n'},
                          "run", "main.gx", stdin="typed\n")
    assert code == 0 and text == "[typed]\n", text


def test_native_build_with_modules_and_files():
    with tempfile.TemporaryDirectory() as folder:
        write_files(folder, {
            "main.gx": 'import store;\nstore.save("n.txt", 41);\nprintln(store.load("n.txt") + 1);\n',
            "store.gx": "import files;\nimport strings;\n"
                        "void save(string path, int n) { files.write(path, strings.from_int(n)); }\n"
                        "int load(string path) { return strings.to_int(files.read(path)); }\n",
        })
        build = subprocess.run([sys.executable, GEXO, "build", "--native", "main.gx"], cwd=folder,
                               capture_output=True, text=True)
        assert build.returncode == 0, build.stdout + build.stderr
        exe = os.path.join(folder, "main" + (".exe" if os.name == "nt" else ""))
        result = subprocess.run([exe], cwd=folder, capture_output=True, text=True)
        assert result.stdout == "42\n", result.stdout


def test_pure_builtins_go_when_unused_but_others_stay():
    with tempfile.TemporaryDirectory() as folder:
        write_files(folder, {"main.gx": 'import strings;\nimport files;\nstring s = "abc";\n'
                                        'strings.upper(s);\nfiles.exists("x");\nstrings.to_int(s);\n'})
        code = compile_file(os.path.join(folder, "main.gx"))["<main>"]["code"]
        names = [arg[0] for op, arg in code if op == "BUILTIN"]
        assert names == ["files.exists", "strings.to_int"], names



def test_c_modules_in_user_modules():
    """A module can import C libraries; `c.ptr` crosses module borders;
    each module that uses a C library imports it itself."""
    out, code = gexo_cli({
        "main.gx": "import lib.mathc;\nimport c.m;\nprintln(mathc.half_pi() == m.M_PI / 2.0);\n"
                   "c.ptr p = mathc.nothing();\nprintln(p == null);\nprintln(mathc.size(\"four\"));\n",
        "lib/mathc.gx": "import c.m;\nimport c.libc;\nfloat half_pi() { return m.M_PI / 2.0; }\n"
                        "c.ptr nothing() { return null; }\nint size(string s) { return libc.strlen(s); }\n",
    }, "run", "main.gx")
    assert code == 0 and out == "true\ntrue\n4\n", out
    out, code = gexo_cli({"main.gx": "import lib.mathc;\nprintln(mathc.m.cos(0.0));\n",
                          "lib/mathc.gx": "import c.m;\n"}, "check", "main.gx")
    assert code == 1 and "has no variable `m`" in out, out
    # A file named like a C library does not hide it, and `c` is not a file.
    out, code = gexo_cli({"main.gx": "import c.m;\nprintln(m.floor(1.5));\n", "m.gx": "int x = 1;\n"},
                         "run", "main.gx")
    assert code == 0 and out == "1.0\n", out


TESTS = [value for name, value in sorted(globals().items()) if name.startswith("test_")]

if __name__ == "__main__":
    failed = 0
    for test in TESTS:
        try:
            test()
            print(f"ok   {test.__name__}")
        except Exception as error:  # noqa: BLE001
            failed += 1
            print(f"FAIL {test.__name__}: {error}")
    print(f"\nResults: {len(TESTS) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
