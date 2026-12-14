"""Programs that call C functions (`import c.NAME;`, `extern`), for
tests/test_differential.py (all eight ways) and tests/test_c_imports.py.

Each entry: (name, source, expected output, other modules or None).
C_PROGRAMS need only libc and libm (always installed); SQLITE_PROGRAMS
need libsqlite3 and are skipped without it (`has_library`).
"""

import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler import c_imports  # noqa: E402


def has_library(name):
    try:
        c_imports.find_library(name)
        return True
    except c_imports.CError:
        return False


C_PROGRAMS = [
    ("libm and libc", """
import c.m;
import c.libc;
println(m.cos(0.0));
println(m.pow(2.0, 10.0));
println(m.sqrt(16.0) + m.fabs(-0.5));
println(m.M_PI > 3.14);
println(libc.strlen("héllo"));
println(libc.abs(-42) + libc.atoi("8"));
println(libc.getenv("GEXO_SURELY_NOT_SET_42") == "");
println(libc.toupper(int('a')));
""", "1.0\n1024.0\n4.5\ntrue\n6\n50\ntrue\n65\n", None),
    ("extern declarations", """
extern "m" double cbrt(double x);
extern "m" float sqrtf(float x);
extern "c" {
    unsigned long strlen(const char *s);
    int strcmp(const char *a, const char *b);
    long long llabs(long long x);
    signed char abs(int x);
}
float twice(float x) { return 2.0 * cbrt(x); }
println(twice(8.0));
println(sqrtf(2.25));
println(strlen("") + strlen("four"));
println(strcmp("b", "a") > 0);
println(llabs(-9223372036854775807));
println(abs(-200));
""", "4.0\n1.5\n4\ntrue\n9223372036854775807\n-56\n", None),
    ("c.ptr values", """
import c.libc;
class Holder { c.ptr p; }
c.ptr nothing = null;
println(nothing == null);
c.ptr b = c.box();
println(b != null && null != b);
println(c.unbox(b) == null);
Holder h = new Holder();
println(h.p == null);
h.p = b;
println(h.p == b);
c.ptr[] all = [b, null, c.unbox(b)];
println(len(all));
c.ptr same(c.ptr p) { return p; }
println(same(null) == null);
c.free(b);
c.free(null);
""", "true\ntrue\ntrue\ntrue\ntrue\n3\ntrue\n", None),
    ("C calls in a loop and in a module", """
import geometry;
import c.m;
float total = 0.0;
for (int i = 0; i < 2000; i++) {
    total += geometry.length(m.sin(0.01 * i), m.cos(0.01 * i));
}
println(m.round(total));
""", "2000.0\n", {"geometry.gx": """
import c.m;
float length(float x, float y) { return m.hypot(x, y); }
"""}),
    ("an int too big for a C int", """
import c.libc;
println(libc.abs(-5));
int big = 3000000000;
println(libc.abs(big));
println("not reached");
""", "5\nRuntime error: 3000000000 does not fit in the C type `int` at line 5, column 9\n", None),
    ("a string with a NUL character", """
import c.libc;
println(libc.strlen("ab"));
string s = "a" + char(0) + "b";
println(libc.strlen(s));
""", "2\nRuntime error: a string passed to a C function cannot contain the character '\\0' at line 5, column 9\n",
     None),
    ("a missing C function at run time", """
extern "c" int gexo_surely_missing_function(int x);
println("before");
""", "before\n", None),
    ("c.unbox of null", """
import c;
c.ptr p = null;
println(c.unbox(p) == null);
""", "Runtime error: c.unbox got a null pointer at line 4, column 9\n", None),
]

SQLITE_PROGRAMS = [
    ("sqlite in memory", """
import c.sqlite3;

void run(c.ptr db, string sql) {
    if (sqlite3.sqlite3_exec(db, sql, null, null, null) != sqlite3.SQLITE_OK) {
        println("error: " + sqlite3.sqlite3_errmsg(db));
    }
}

c.ptr box = c.box();
println(sqlite3.sqlite3_open(":memory:", box) == sqlite3.SQLITE_OK);
c.ptr db = c.unbox(box);
run(db, "CREATE TABLE t (name TEXT, n INTEGER, x REAL)");
run(db, "INSERT INTO t VALUES ('a', 1, 0.5), ('b', 2, 1.5), (NULL, 3, 2.5)");
run(db, "SELECT nope");
sqlite3.sqlite3_prepare_v2(db, "SELECT name, n, x FROM t WHERE n >= ? ORDER BY n", -1, box, null);
c.ptr rows = c.unbox(box);
sqlite3.sqlite3_bind_int64(rows, 1, 2);
while (sqlite3.sqlite3_step(rows) == sqlite3.SQLITE_ROW) {
    print(sqlite3.sqlite3_column_text(rows, 0) + "|");
    print(sqlite3.sqlite3_column_int64(rows, 1));
    print("|");
    println(sqlite3.sqlite3_column_double(rows, 2));
}
println(sqlite3.sqlite3_finalize(rows));
println(sqlite3.sqlite3_changes(db));
println(sqlite3.sqlite3_close(db));
c.free(box);
""", "true\nerror: no such column: nope\nb|2|1.5\n|3|2.5\n0\n3\n0\n", None),
]


# Programs that use C and Python together (run like the PY_PROGRAMS, with
# their .py files next to them). C_PY_SQLITE_PROGRAMS need libsqlite3.
HELPER_PY = """
def scale(xs, k):
    return [x * k for x in xs]

def describe(name, age):
    return f"{name} ({age})"
"""

C_PY_PROGRAMS = [
    ("c and python: libm results through python and back", """
import c.m;
import c.libc;
import py.math;
import py.helper;

class Holder {
    py value;
    c.ptr handle;
    float total;
}

py twice(py v) { return helper.scale(v, 2); }

float back = math.sqrt(m.sqrt(16.0));
println(back);
int three = math.floor(m.cbrt(27.0));
int[] base = [three, libc.abs(-4)];
py xs = helper.scale(base, 3);
println(xs);
Holder h = new Holder();
h.handle = c.box();
h.value = twice(xs);
println(h.value);
println(h.handle != null && c.unbox(h.handle) == null);
int length = libc.strlen(string(h.value));
println(length);
float hyp = math.hypot(m.fabs(-3.0), 4.0);
h.total += hyp;
println(h.total);
println(math.isclose(m.pow(2.0, 0.5), math.sqrt(2.0)));
c.free(h.handle);
h.handle = null;
println(h.handle == null);
""", "2.0\n[9, 12]\n[18, 24]\ntrue\n8\n5.0\nTrue\ntrue\n", {"helper.py": HELPER_PY}),
    ("c and python: objects holding py values and c.ptr through the collector", """
import c.libc;
import c.m;
import py.helper;

class Cell {
    py value;
    c.ptr box;
    string name;
    Cell next;
}

Cell head = null;
int i = 0;
while (i < 3000) {
    Cell cell = new Cell();
    cell.box = c.box();
    cell.name = "cell" + string(py(i));
    cell.value = helper.describe(cell.name, libc.strlen(cell.name));
    cell.next = head;
    if (i % 2 == 0) {
        head = cell;
    } else {
        c.free(cell.box);
        cell.box = null;
    }
    i++;
}
int kept = 0;
int letters = 0;
Cell at = head;
while (at != null) {
    kept++;
    string text = at.value;
    letters += libc.strlen(text);
    c.free(at.box);
    at = at.next;
}
println(kept);
println(letters);
println(head.value);
float r = m.fmod(m.pow(2.0, 20.0), 1000.0);
py scaled = helper.scale([r, m.floor(2.7)], 0.5);
println(scaled);
float first = scaled[0];
println(m.round(first));
""", "1500\n17445\ncell2998 (8)\n[288.0, 1.0]\n288.0\n", {"helper.py": HELPER_PY}),
]

C_PY_SQLITE_PROGRAMS = [
    ("c and python: sqlite rows into python", """
import c.m;
import c.libc;
import c.sqlite3;
import py.math;
import py.helper;

class Holder {
    py value;
    c.ptr handle;
    float total;
}

py twice(py v) { return helper.scale(v, 2); }

float root = m.sqrt(16.0);
float back = math.sqrt(root);
println(back);
int three = math.floor(m.cbrt(27.0));
int[] base = [three, libc.abs(-4)];
py xs = helper.scale(base, 3);
println(xs);
Holder h = new Holder();
h.handle = c.box();
h.value = twice(xs);
println(h.value);
println(h.handle != null);
sqlite3.sqlite3_open(":memory:", h.handle);
c.ptr db = c.unbox(h.handle);
sqlite3.sqlite3_exec(db, "CREATE TABLE t (name TEXT, age INTEGER); INSERT INTO t VALUES ('Ada', 36), ('Grace', 85)", null, null, null);
sqlite3.sqlite3_prepare_v2(db, "SELECT name, age FROM t ORDER BY age", -1, h.handle, null);
c.ptr rows = c.unbox(h.handle);
while (sqlite3.sqlite3_step(rows) == sqlite3.SQLITE_ROW) {
    string d = helper.describe(sqlite3.sqlite3_column_text(rows, 0), sqlite3.sqlite3_column_int(rows, 1));
    println(d);
    float hyp = math.hypot(sqlite3.sqlite3_column_double(rows, 1), m.M_PI);
    h.total += hyp;
}
sqlite3.sqlite3_finalize(rows);
sqlite3.sqlite3_close(db);
c.free(h.handle);
println(h.total > 120.0);
println(math.isclose(m.pow(2.0, 0.5), math.sqrt(2.0)));
""", "2.0\n[9, 12]\n[18, 24]\ntrue\nAda (36)\nGrace (85)\ntrue\nTrue\n", {"helper.py": HELPER_PY}),
]
