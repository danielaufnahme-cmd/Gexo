"""Checks the rendered compile-time error messages (position, caret, help)."""

import os
import subprocess
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from compiler.diagnostics import closest_name, render
from compiler.lexer import lex
from compiler.parser import Parser
from compiler.semantic import SemanticAnalyzer, SemanticError

passed = 0
failed = 0


def compile_error(source):
    try:
        program = Parser(lex(source)).parse_program()
        SemanticAnalyzer().analyze(program)
    except (SyntaxError, SemanticError) as error:
        return error
    raise AssertionError("expected a compile error, but the program compiled")


def rendered(source):
    error = compile_error(source)
    assert hasattr(error, "diagnostic"), f"no diagnostic on {error!r}"
    return error, render(error.diagnostic, source, "t.gx", color=False)


def caret(text, marker="^"):
    """(column, length, label) of the first underline made of `marker`."""
    for line in text.splitlines():
        if "|" not in line:
            continue
        body = line.split("|", 1)[1][1:]
        stripped = body.lstrip(" ")
        if stripped.startswith(marker):
            column = len(body) - len(stripped) + 1
            length = len(stripped) - len(stripped.lstrip(marker))
            return column, length, stripped[length:].strip()
    raise AssertionError(f"no {marker!r} underline in:\n{text}")


def check_case(source, message, where, length, label=None, help=None, note=None):
    error, text = rendered(source)
    assert text.startswith(f"error: {message}"), f"header:\n{text}"
    line, column = where
    assert f"--> t.gx:{line}:{column}\n" in text, f"location:\n{text}"
    assert f"at line {line}, column {column}" in str(error), str(error)
    got_column, got_length, got_label = caret(text)
    assert got_column == column, f"caret column {got_column} != {column}:\n{text}"
    assert got_length == length, f"caret length {got_length} != {length}:\n{text}"
    if label is not None:
        assert label in got_label, f"label {got_label!r}:\n{text}"
    if help is not None:
        assert "\nhelp: " in text and help in text.split("\nhelp: ", 1)[1], f"help:\n{text}"
    if note is not None:
        note_text, note_line, note_column = note
        assert f"note: {note_text}" in text, f"note:\n{text}"
        assert f"--> t.gx:{note_line}:{note_column}\n" in text, f"note location:\n{text}"
    return text


# name, source, message start, (line, column), caret length, label, help, note
CASES = [
    # ---- lexer
    ("two dots in a number", "float x = 1.2.3;", "a number can only contain one `.`", (1, 14), 1, "second `.`", "remove the extra `.`", None),
    ("number ends with dot", "float x = 5.;", "a number cannot end with `.`", (1, 11), 2, None, "write `5.0` for a float or `5` for an int", None),
    ("unterminated comment", "int x = 1;\n/* open\n", "unterminated comment", (2, 1), 2, "never closed", "add `*/`", None),
    ("unterminated string", 'string s = "hello;\n', "unterminated string", (1, 12), 7, 'no closing `"`', 'add a closing `"`', None),
    ("unknown character", "int x = 5 @ 2;", "unexpected character '@'", (1, 11), 1, None, "remove it", None),
    ("single & means &&", "bool a = true & false;", "unexpected character '&'", (1, 15), 1, None, 'for "and" write `&&`', None),
    ("single quotes", "string s = 'hi';", "a char literal holds only one character", (1, 12), 4, None, 'for text, use double quotes: write `"hi"`', None),
    ("empty char", "char c = '';", "empty char literal", (1, 10), 2, None, "`' '` for a space", None),
    ("unknown char escape", "char c = '\\q';", "unknown escape `\\q` in a char literal", (1, 11), 2, "not a known escape", "`\\n`", None),
    ("unterminated char", "char c = 'a;\n", "unterminated char literal", (1, 10), 3, "never closed", None, None),
    ("hash comment", "# note\n", "unexpected character '#'", (1, 1), 1, None, "comments start with `//`", None),
    ("python colon after if", "int x = 1;\nif x > 0:\n", "unexpected character ':'", (2, 9), 1, None, "Gexo uses braces instead of `:`", None),
    ("python for loop", "for i in range(3):\n", "unexpected character ':'", (1, 18), 1, None, "Gexo for-loops look like", None),
    # ---- parser
    ("missing semicolon points after previous token", "int count = 5\nprintln(count);\n", "missing `;` at the end of the statement", (1, 14), 1, "add `;` here", "every statement in Gexo ends with `;`", None),
    ("missing semicolon before }", 'void f() {\n    println("hi")\n}\n', "missing `;`", (2, 18), 1, "add `;` here", None, None),
    ("two values without operator", "int x = 5 6;", "expected `;`, found `6`", (1, 11), 1, None, "put an operator such as `+`", None),
    ("unmatched )", "println(1));", "unmatched `)`", (1, 11), 1, None, "remove it", None),
    ("missing ) with note on (", "println((1 + 2);", "missing `)`", (1, 16), 1, "add `)` here", None, ("to close this `(`", 1, 8)),
    ("missing comma in call", "int f(int a, int b) { return a; }\nprintln(f(1 2));", "expected `,` or `)` in the argument list, found `2`", (2, 13), 1, None, "separate the items", None),
    ("trailing comma", "int f(int a) { return a; }\nprintln(f(1, ));", "expected a value after `,`", (2, 14), 1, None, "remove the last `,`", None),
    ("unclosed block with alignment note", "void main() {\n    if (true) {\n        println(1);\n\n    println(2);\n}\n", "unclosed block", (1, 13), 1, "never closed", "add `}`", ("this `{` might be the one missing its `}`", 2, 15)),
    ("if without braces", "int x = 1;\nif (x > 0)\n    println(x);\n", "expected `{` to start the body of this `if`", (2, 11), 1, None, "Gexo always puts a body in braces", None),
    ("if without parentheses", "int x = 1;\nif x > 0 {\n}\n", "`if` needs parentheses around its condition", (2, 4), 1, None, "write `if (x > 0) {`", None),
    ("= instead of == in if", "int x = 1;\nif (x = 5) {\n}\n", "`=` assigns a value; to compare in a condition, use `==`", (2, 7), 1, "this assigns", "write `if (x == 5)`", None),
    ("= instead of == in while", "int x = 1;\nwhile (x = 5) {\n}\n", "`=` assigns a value", (2, 10), 1, None, "write `while (x == 5)`", None),
    ("=< instead of <=", "int x = 1;\nif (x =< 5) {\n}\n", "Gexo writes `=<` as `<=`", (2, 7), 2, None, None, None),
    ("=== instead of ==", "int x = 1;\nif (x === 1) {\n}\n", "Gexo has no `===` operator", (2, 7), 3, None, "write `==`", None),
    ("and instead of &&", "bool a = true;\nif (a and a) {\n}\n", "Gexo writes `and` as `&&`", (2, 7), 3, None, "replace `and` with `&&`", None),
    ("or instead of ||", "bool a = true;\nbool b = a or a;", "Gexo writes `or` as `||`", (2, 12), 2, None, "replace `or` with `||`", None),
    ("not instead of !", "bool a = true;\nif (not a) {\n}\n", "Gexo writes `not` as `!`", (2, 5), 3, None, "write `!a`", None),
    ("elif", "int x = 1;\nif (x > 0) {\n} elif (x < 0) {\n}\n", "Gexo writes `elif` as `else if`", (3, 3), 4, None, "write `} else if (...) {`", None),
    ("def", "def add(a, b) {\n}\n", "Gexo has no `def` keyword", (1, 1), 3, None, "write `void add(...) {`", None),
    ("var", "var x = 5;", "Gexo has no `var`", (1, 1), 3, None, "write for example `int x = 0;`", None),
    ("foreign type name", "double x = 1.5;", "Gexo has no type `double`", (1, 1), 6, None, "write `float x`", None),
    ("parameter without type", "int add(a, b) {\n    return 1;\n}\n", "parameter `a` needs a type", (1, 9), 1, None, "for example `int a`", None),
    ("void parameter", "int f(void) {\n    return 1;\n}\n", "a parameter cannot be `void`", (1, 7), 4, None, "leave the parentheses empty", None),
    ("missing comma in parameters", "int f(int a int b) {\n    return a;\n}\n", "expected `,` or `)` in the parameter list, found `int`", (1, 13), 3, None, None, None),
    ("void variable", "void x = 5;", "a variable cannot have the type `void`", (1, 1), 4, None, None, None),
    ("global without type", "global x = 5;", "expected a type after `global`, found `x`", (1, 8), 1, None, "`global int x = ...;`", None),
    ("reserved word as name", "int if = 3;", "`if` is a reserved word", (1, 5), 2, None, "pick another name", None),
    ("name starting with digit", "int 5x = 3;", "a name cannot start with a digit", (1, 5), 1, None, None, None),
    ("== in declaration", "int x == 5;", "`==` compares values; to give a variable a value, use `=`", (1, 7), 2, None, "write `int x = ...;`", None),
    ("== as assignment", "int x = 1;\nx == 5;", "`==` compares values; to assign, use `=`", (2, 3), 2, None, "write `x = ...;`", None),
    ("missing = in declaration", "int x 5;", "expected `=` between `x` and `5`", (1, 7), 1, None, "write `int x = 5;`", None),
    ("declaration missing ;", "int x\nprintln(1);", "missing `;` after `x`", (1, 6), 1, None, None, None),
    ("function without parameter list", "void main {\n}\n", "the function `main` needs a parameter list", (1, 11), 1, None, "write `void main() {`", None),
    ("bare name", "int foo = 1;\nfoo;", "`foo` on its own is not a statement", (2, 1), 3, None, "call it (`foo();`)", None),
    ("bare value", "5;", "a value on its own is not a statement", (1, 1), 1, None, None, None),
    ("else without if", "else {\n}\n", "`else` without a matching `if`", (1, 1), 4, None, None, None),
    ("stray }", "void f() {\n}\n}\n", "unexpected `}`", (3, 1), 1, None, None, None),
    ("++ before the name", "int i = 0;\n++i;", "Gexo writes `++` after the name", (2, 1), 2, None, "write `i++;`", None),
    ("extra ;", "int x = 1;;", "unexpected `;`", (1, 11), 1, None, "remove the extra `;`", None),
    ("print without value", "print();", "`print` needs a value to print", (1, 7), 1, None, "`println();` for an empty line", None),
    ("println without parentheses", 'println "hi";', "`println` is called like a function", (1, 9), 4, None, 'write `println("hi");`', None),
    ("for without start", "for (; true; ) {\n}\n", "a for-loop needs a start", (1, 6), 1, None, None, None),
    ("for without update", "for (int i = 0; i < 3;) {\n}\n", "a for-loop needs an update", (1, 23), 1, None, None, None),
    ("float without leading digit", "float f = .5;", "a float needs a digit before the `.`", (1, 11), 2, None, "write `0.5`", None),
    ("break outside a loop", "int x = 1;\nbreak;\n", "`break` outside of a loop", (2, 1), 5, "not inside a loop", "only works inside a `while` or `for` loop", None),
    ("continue in a function, outside a loop", "void f() {\n    continue;\n}\n", "`continue` outside of a loop", (2, 5), 8, "not inside a loop", "to leave `f`, use `return`", None),
    ("break in a function called from a loop", "void f() {\n    break;\n}\nwhile (true) {\n    f();\n}\n", "`break` outside of a loop", (2, 5), 5, None, None, None),
    ("break with a value", "while (true) {\n    break 1;\n}\n", "expected `;` after `break`, found `1`", (2, 11), 1, None, "`break` takes no value", None),
    ("assign to a constant", "const int MAX = 10;\nMAX = 5;\n", "cannot assign to `MAX`, because it is a constant", (2, 1), 3, "a constant cannot change", "declare it without `const`", ("`MAX` is declared as a constant here", 1, 11)),
    ("++ on a constant", "void f() {\n    const int n = 1;\n    n++;\n}\n", "cannot use `++` on `n`, because it is a constant", (3, 5), 1, None, None, ("`n` is declared as a constant here", 2, 15)),
    ("+= on a global constant in a function", "global const string S = \"a\";\nvoid f() {\n    S += \"b\";\n}\n", "cannot use `+=` on `S`, because it is a constant", (3, 5), 1, None, None, ("`S` is declared as a constant here", 1, 21)),
    ("constant without a value", "const int MAX;", "the constant `MAX` needs a value", (1, 11), 3, "no value given", "`const int MAX = ...;`", None),
    ("constant without a type", "const MAX = 10;", "expected a type after `const`, found `MAX`", (1, 7), 3, None, "`const int MAX = ...;`", None),
    ("const after global", "const global int X = 1;", "`global` comes before `const`", (1, 7), 6, None, "`global const int NAME = ...;`", None),
    ("char plus int", "char c = 'a';\nchar d = c + 1;\n", "mismatched types: cannot add a char and an int", (2, 10), 5, "char + int", "`char(int(c) + 1)`", None),
    ("char plus char", "char a = 'a';\nstring s = a + 'b';\n", "mismatched types: cannot add a char and a char", (2, 12), 7, None, "`\"\" + a + 'b'`", None),
    ("double quotes for a char", 'char c = "x";', "mismatched types: `c` is declared as char, but the value is a string", (1, 10), 3, None, "a char uses single quotes: `'x'`", None),
    ("char where an int is needed", "char c = 'a';\nint n = c;\n", "mismatched types: `n` is declared as int, but the value is a char", (2, 9), 1, None, "write `int(c)`", None),
    ("int where a char is needed", "int n = 65;\nchar c = n;\n", "mismatched types: `c` is declared as char, but the value is an int", (2, 10), 1, None, "write `char(n)`", None),
    ("char compared with an int", "char c = 'a';\nbool b = c < 100;\n", "cannot compare a char and an int with `<`", (2, 10), 7, None, "use `int(c)`", None),
    ("string() of a char", "char c = 'a';\nstring s = string(c);\n", "cannot convert a char to a string with `string(...)`", (2, 12), 9, "string(char) does not exist", '`"" + c`', None),
    ("import without a name", 'import "math";', "expected a module name after `import`", (1, 8), 6, None, "import math;", None),
    ("include", "include math;", "Gexo has no `include`", (1, 1), 7, None, "write `import name;`", None),
    ("python module not installed", "import py.no_such_module_xyz;", "cannot find the Python module `no_such_module_xyz`", (1, 8), 21, "not installed", "install it with: gexo pip install no_such_module_xyz", None),
    ("python module with another pip name", "import py.yaml_missing_xyz;\nimport py.cv2;", "cannot find the Python module", (1, 8), 19, None, "gexo pip install yaml_missing_xyz", None),
    ("python import without a module", "import py;", "`import py;` needs the name of a Python module", (1, 8), 2, "no module named", "import py.math;", None),
    ("python import alias twice", "import py.math;\nimport py.json as math;", "two imports are both called `math`", (2, 19), 4, None, "with `as`", None),
    ("python math on a py value", "import py.math;\nfloat x = math.pi * 2.0;", "`*` does not work on py values", (2, 11), 13, "py * float", "`float(math.pi)`", None),
    ("python value joined to a string", 'import py.math;\nprintln("pi: " + math.pi);', "`+` does not work on py values", (2, 9), 16, None, "`string(math.pi)`", None),
    ("python item assignment", 'import py.os;\npy e = os.environ;\ne["A"] = "b";', "Gexo cannot assign to a part of a py value yet", (3, 1), 6, None, '`e.__setitem__("A", value)`', None),
    ("python value to a char", "import py.math;\nchar c = char(math.pi);", "cannot convert a py value to a char", (2, 10), 13, None, "`float(p)`", None),
    ("object handed to python", "import py.json;\nclass P { int x; }\nprintln(json.dumps(new P()));", "cannot hand a P to Python", (3, 20), 7, None, None, None),
    ("python items as a char", "import py.math;\nfor (char c : math.pi) { }", "the items of a py value cannot be a char", (2, 11), 1, None, "for (py c : math.pi)", None),
    ("module not found", "import no_such_module_here;", "cannot find module `no_such_module_here`", (1, 8), 19, "not found", None, None),
    ("standard module misspelled", "import maths;", "cannot find module `maths`", (1, 8), 5, None, "did you mean the standard module `math`?", None),
    ("module not imported", "println(math.PI);", "cannot find module `math`", (1, 9), 4, "not imported", "add `import math;`", None),
    ("unknown module function", "import math;\nprintln(math.sqr(2.0));", "the module `math` has no function `sqr`", (2, 9), 8, None, "did you mean `math.sqrt`?", None),
    ("unknown module variable", "import math;\nprintln(math.TAU);", "the module `math` has no variable `TAU`", (2, 9), 8, None, None, None),
    ("module function without its module", "import math;\nprintln(sqrt(2.0));", "cannot find function `sqrt`", (2, 9), 4, None, "did you mean `math.sqrt`?", None),
    ("module function as a variable", "import math;\nprintln(math.sqrt);", "`math.sqrt` is a function, not a variable", (2, 9), 9, None, None, None),
    ("wrong type for a builtin", 'import math;\nprintln(math.sqrt(2));', "mismatched types: `math.sqrt` expects a float for `x`, but got an int", (2, 19), 1, None, "write `2.0`", None),
    ("assign to a module variable", "import math;\nmath.PI = 3.0;", "`math.PI` belongs to the module `math` and cannot be changed from here", (2, 1), 7, None, None, None),
    ("import after other code", "println(1);\nimport math;", "`import` must come before the rest of the file", (2, 8), 4, None, "move this line up", None),
    ("same module imported twice", "import math;\nimport math;", "`math` is imported twice", (2, 8), 4, None, None, None),
    ("builtin outside the standard library", "builtin int f(int x);", "`builtin` functions can only be declared in the standard library", (1, 1), 7, None, None, None),
    ("method call on a variable", 'string s = "a";\nprintln(s.len());', "`s` is a variable, and Gexo has no `.` member access", (2, 9), 1, None, "strings.len(s)", None),
    ("import of another gexo module", "import gexo.math;", "there is no official module `gexo.math`; the only one so far is `gexo.zen`", (1, 8), 9, "not an official module", None, None),
    ("import gexo alone", "import gexo;", "there is no official module `gexo`", (1, 8), 4, None, None, None),
    ("import inside a block", "void f() {\n    import gexo.zen;\n}\n", "`import` only works at the top level of the file", (2, 5), 6, "inside a block", None, None),
    ("import gexo.zen without ;", "import gexo.zen\nprintln(1);", "missing `;`", (1, 16), 1, None, None, None),
    ("console.log", 'console.log("hi");', "`console` is not part of Gexo", (1, 1), 7, None, "write `println(...);`", None),
    ("int() of a float", "int x = int(5.5);", "cannot convert a float to an int with `int(...)`", (1, 9), 8, "int(float) does not exist", "between int and float", None),
    ("type used as a value", "int x = int;", "`int` is a type and cannot be used as a value", (1, 9), 3, None, None, None),
    ("value missing at end of file", "int x =", "expected a value after `=`, found end of file", (1, 8), 1, None, None, None),
    ("name missing at end of file", "int", "expected a name after `int`, found end of file", (1, 4), 1, None, None, None),
    ("return without ;", "void f() {\n    return\n}\n", "missing `;` after `return`", (2, 11), 1, None, None, None),
    # ---- semantic
    ("type mismatch on assignment (example from the brief)", 'int count = 0;\nvoid f() {\n    count = "five";\n}\n', "mismatched types: cannot assign a string to `count`, which is an int", (3, 13), 6, "this is a string", "use an int value, for example `count = 5;`", ("`count` is declared as int here", 1, 5)),
    ("type mismatch on declaration", 'int x = "hi";', "mismatched types: `x` is declared as int, but the value is a string", (1, 9), 4, "this is a string", "use an int value, for example `int x = 5;`", None),
    ("int where float is needed", "float price = 5;", "mismatched types: `price` is declared as float, but the value is an int", (1, 15), 1, None, "write `5.0` to make it a float", None),
    ("number in quotes", 'int x = 1;\nbool b = x == "5";', "mismatched types: cannot compare an int with a string using `==`", (2, 10), 8, "int == string", "remove the quotes: `5`", None),
    ("number into string", "string s = 5;", "mismatched types", (1, 12), 1, None, 'put it in quotes: `"5"`', None),
    ("unknown variable, did you mean", "int total = 10;\nprintln(totl);", "cannot find variable `totl` in this scope", (2, 9), 4, "not found", "did you mean `total`?", None),
    ("True with capital T", "bool b = True;", "cannot find variable `True`", (1, 10), 4, None, "booleans are lowercase: `true`", None),
    ("null", "int x = null;", "mismatched types: `x` is declared as int, but the value is `null`", (1, 9), 4, "this is `null`", "it can only be stored where a class type such as `Point` is expected", None),
    ("used before declared", "void f() {\n    println(y);\n    int y = 2;\n}\n", "variable `y` is used before it is declared", (2, 13), 1, None, "move the declaration above this line", ("`y` is declared here, later", 3, 9)),
    ("used after its block ended", "void f() {\n    if (true) {\n        int inner = 1;\n    }\n    println(inner);\n}\n", "cannot find variable `inner`", (5, 13), 5, None, "declare `inner` before that block", ("`inner` was declared here, inside a block that has already ended", 3, 13)),
    ("local of another function", "void a() {\n    int secret = 1;\n}\nvoid b() {\n    println(secret);\n}\n", "cannot find variable `secret`", (5, 13), 6, None, "variables are local to their function", ("a `secret` exists in the function `a`", 2, 9)),
    ("assigning an undeclared variable", "count = 5;", "cannot find variable `count`", (1, 1), 5, None, "to create a new variable, give it a type: `int count = 5;`", None),
    ("function used as a variable", "int f() {\n    return 1;\n}\nint x = f;", "`f` is a function, not a variable", (4, 9), 1, None, "call it with parentheses: `f(...)`", None),
    ("variable called as a function", "int x = 1;\nx();", "`x` is a variable, not a function", (2, 1), 1, None, None, None),
    ("unknown function, did you mean", "int square(int n) {\n    return n * n;\n}\nprintln(sqare(3));", "cannot find function `sqare`", (4, 9), 5, "not found", "did you mean `square`?", None),
    ("printf suggests print", 'printf("x");', "cannot find function `printf`", (1, 1), 6, None, "did you mean `print`?", None),
    ("not() call", "bool a = true;\nbool b = not(a);", "Gexo writes `not` as `!`", (2, 10), 3, None, None, None),
    ("wrong argument count shows signature", "int add(int a, int b) {\n    return a + b;\n}\nprintln(add(1));", "`add` expects 2 arguments, but 1 was given", (4, 9), 6, "1 given here", "call it like `add(a, b)`", ("`add` is defined here", 1, 1)),
    ("wrong argument type", "int add(int a, int b) {\n    return a + b;\n}\nprintln(add(1, true));", "mismatched types: `add` expects an int for `b`, but got a bool", (4, 16), 4, "this is a bool", None, ("parameter `b` is declared as int here", 1, 20)),
    ("void call used as value", 'void hello() {\n    println("hi");\n}\nint x = hello();', "`hello` returns nothing (void), so it cannot be used as a value", (4, 9), 7, None, "`hello();`", ("`hello` is defined here", 1, 1)),
    ("! on int", "bool b = !5;", "`!` needs a bool, but this is an int", (1, 11), 1, None, "`5 != 0`", None),
    ("- on string", 'int x = -"s";', "`-` needs an int or a float, but this is a string", (1, 10), 3, None, None, None),
    ("string + int", 'int age = 30;\nprintln("Age: " + age);', "mismatched types: cannot add a string and an int", (2, 9), 13, "string + int", 'print the parts one after another: `print("Age: "); println(age);`', None),
    ("string - string", 'string s = "a" - "b";', "mismatched types: cannot subtract a string from a string", (1, 12), 9, None, "the only math on strings is `+`", None),
    ("< on strings", 'bool b = "a" < "b";', "cannot compare a string and a string with `<`", (1, 10), 9, None, "`<` compares numbers and chars only", None),
    ("&& on int", "int x = 1;\nbool b = x && true;", "`&&` needs a bool on both sides, but the left side is an int", (2, 10), 1, None, "`x != 0`", None),
    ("if condition not bool", "int n = 3;\nif (n) {\n}\n", "the `if` condition must be a bool, but this is an int", (2, 5), 1, "this is an int", "`if (n != 0)`", None),
    ("while condition not bool", 'string s = "x";\nwhile (s) {\n}\n', "the `while` condition must be a bool, but this is a string", (2, 8), 1, None, '`while (s != "")`', None),
    ("for condition not bool", "for (int i = 0; i + 1; i++) {\n}\n", "the `for` condition must be a bool, but this is an int", (1, 17), 5, None, None, None),
    ("+= with mixed types", "int x = 1;\nx += 1.5;", "mismatched types: cannot add a float to `x` with `+=`, because `x` is an int", (2, 6), 3, None, "write `1`", ("`x` is declared as int here", 1, 5)),
    ("-= on string", 'string s = "a";\ns -= "b";', "`-=` only works on numbers, but `s` is a string", (2, 3), 2, None, None, None),
    ("++ on string", 'string s = "a";\ns++;', "`++` only works on int and float, but `s` is a string", (2, 1), 3, None, None, None),
    ("redeclared in same scope", "int a = 1;\nint a = 2;", "variable `a` is already declared", (2, 5), 1, "declared again here", "leave out the type: `a = ...;`", ("first declared here", 1, 5)),
    ("redeclared in inner block", "void f() {\n    int a = 1;\n    if (true) {\n        int a = 2;\n    }\n}\n", "variable `a` is already declared", (4, 13), 1, None, "a block cannot reuse a name from an outer block", ("first declared here", 2, 9)),
    ("redeclared parameter", "void f(int a) {\n    int a = 2;\n}\n", "variable `a` is already declared", (2, 9), 1, None, None, ("`a` is a parameter of `f`", 1, 12)),
    ("duplicate function", "void f() {\n}\nvoid f() {\n}\n", "function `f` is already defined", (3, 6), 1, None, "Gexo has no overloading", ("first defined here", 1, 6)),
    ("duplicate parameter", "void f(int a, int a) {\n}\n", "duplicate parameter `a` in `f`", (1, 19), 1, None, None, ("first used here", 1, 12)),
    ("nested function", "void outer() {\n    void inner() {\n    }\n}\n", "functions cannot be defined inside other functions", (2, 10), 5, None, "move `inner` out of `outer`", ("inside `outer`, defined here", 1, 6)),
    ("return outside a function", "return 5;", "`return` outside of a function", (1, 1), 6, None, None, None),
    ("void function returns a value", "void f() {\n    return 5;\n}\n", "`f` returns nothing (void), so `return` cannot give a value", (2, 12), 1, None, "change the return type of `f` to int", ("`f` is defined here", 1, 1)),
    ("empty return in int function", "int f() {\n    return;\n}\n", "`f` must return an int, but this `return` has no value", (2, 5), 6, None, "write `return 5;`", None),
    ("missing return", "int sign(int x) {\n    if (x > 0) {\n        return 1;\n    }\n}\n", "function `sign` must return a value on all paths", (1, 5), 4, "must return an int", "this `if` has no `else`", ("the function can reach its end here without a `return`", 5, 1)),
    ("return type mismatch", 'int f() {\n    return "x";\n}\n', "mismatched types: `f` returns an int, but this is a string", (2, 12), 3, None, None, ("the return type is set here", 1, 1)),
    # ---- arrays
    ("array element type", "int[] xs = [1];\nxs[0] = 2.5;\n", "mismatched types: cannot assign a float to `xs[0]`, which is an int", (2, 9), 3, "this is a float", None, None),
    ("mixed array literal", "int[] xs = [1, true];\n", "mismatched types: the elements of this array are int, but element 2 is a bool", (1, 16), 4, "this is a bool", None, None),
    ("empty array without a type", "println([]);\n", "cannot tell the type of an empty array `[]` here", (1, 9), 2, "type unknown", "int[] values = [];", None),
    ("index of an int", "int n = 3;\nprintln(n[0]);\n", "`[...]` needs an array, but `n` is an int", (2, 9), 1, "this is an int", "new int[size]", None),
    ("float index", "int[] xs = [1];\nprintln(xs[0.5]);\n", "an array index must be an int, but this is a float", (2, 12), 3, None, None, None),
    ("length property", "int[] xs = [1];\nprintln(xs.length);\n", "arrays have no field `length`", (2, 12), 6, "not found", "the length of an array is `len(xs)`", None),
    ("unknown array method", "int[] xs = [1];\nxs.append(2);\n", "arrays have no method `append`", (2, 4), 6, "unknown method", None, None),
    ("push needs the element type", 'string[] xs = [];\nxs.push(5);\n', "mismatched types: `xs` holds string values, but this is an int", (2, 9), 1, None, None, None),
    ("sized inner array", "int[][] g = new int[2][3];\n", "only the first size of a nested array can be given", (1, 23), 1, None, "new int[n][]", None),
    ("for-each element type", "string[] xs = [];\nfor (int x : xs) {\n}\n", "mismatched types: `xs` holds string values, but `x` is declared as int", (2, 10), 1, None, "for (string x : xs)", None),
    ("colon outside a for-each", "int[] xs = [1];\nint y = xs[0]:\n", "unexpected character ':'", (2, 14), 1, None, None, None),
    # Classes.
    ("unknown field", "class P { int x; }\nP p = new P();\nprintln(p.y);\n", "the class `P` has no field `y`", (3, 11), 1, "unknown field", "did you mean `x`?", None),
    ("unknown method", "class P { int x; int get() { return x; } }\nP p = new P();\np.put();\n", "the class `P` has no method `put`", (3, 3), 3, None, "the methods of `P` are `get`", None),
    ("constructor arguments", "class P { int x; P(int x) { this.x = x; } }\nP p = new P();\n", "the constructor of `P` expects 1 argument, but 0 were given", (2, 7), 7, None, "new P(x)", None),
    ("unknown class type", "Pointt p = null;\n", "unknown type `Pointt`", (1, 1), 6, None, "class Pointt", None),
    ("class used as an object", "class P { int x; }\nprintln(P.x);\n", "`P` is a class, not an object", (2, 9), 1, "a class", "new P(...)", None),
    ("this outside a class", "println(this);\n", "`this` can only be used inside a method or a constructor", (1, 9), 4, None, None, None),
    ("this cannot change", "class A { void f() { this = null; } }\n", "`this` cannot be changed", (1, 22), 4, None, "this.x = 1;", None),
    ("extends", "class A { }\nclass B extends A { }\n", "classes cannot extend other classes yet", (2, 9), 7, None, "inheritance", None),
    ("nested class", "void f() {\n    class A { }\n}\n", "a class can only be declared at the top level of a file", (2, 5), 5, None, None, None),
    ("method without return type", "class A {\n    foo() { }\n}\n", "the method `foo` needs a return type", (2, 5), 3, None, "void foo(...)", None),
    ("constructor returning a value", "class A { A() { return 1; } }\n", "a constructor cannot return a value", (1, 24), 1, None, "return;", None),
]

# ---- C functions (compiler/c_imports.py, c_extern.py, c_semantic.py)
CASES += [
    ("C: missing library", "import c.gexo_surely_missing;\n", "cannot find the C library `gexo_surely_missing`", (1, 8), 21,
     "not installed", "install it with `", None),
    ("C: misspelled function", "import c.m;\nfloat x = m.coss(1.0);\n", "the module `m` has no function `coss`", (2, 11), 6,
     "not found", "did you mean `m.cos`?", None),
    ("C: short name", "import c.sqlite3;\nsqlite3.open(\":memory:\", null);\n", "the module `sqlite3` has no function `open`",
     (2, 1), 12, None, "did you mean `sqlite3.sqlite3_open`? C functions keep their full C names", None),
    ("C: variadic call", "import c.libc;\nlibc.printf(\"x\");\n", "Gexo cannot call the C function `printf`", (2, 1), 11,
     "not supported", "a small C wrapper function", None),
    ("C: variadic extern", 'extern "c" int printf(const char *f, ...);\n', "variadic C functions (with `...`) cannot be called",
     (1, 38), 1, "not supported yet", None, None),
    ("C: unsupported type", 'extern "m" long double cosl(long double x);\n', "unsupported C type: `long double`", (1, 12), 4,
     "cannot be used here", "Gexo passes", None),
    ("C: wrong argument", "import c.m;\nfloat x = m.cos(1);\n", "mismatched types: `c.m.cos` expects a float for `x`",
     (2, 17), 1, "this is an int", None, None),
    ("C: c.ptr from an int", "import c.libc;\nlibc.free(5);\n", "mismatched types", (2, 11), 1, None,
     "a `c.ptr` is a C pointer", None),
    ("C: print a c.ptr", "import c;\nprintln(c.box());\n", "a `c.ptr` cannot be printed", (2, 9), 7, "this is a C pointer",
     "== null", None),
    ("C: missing extern library", 'extern "gexo_surely_missing" int f(int x);\n', "cannot find the C library", (1, 8), 21,
     "not installed", None, None),
    ("C: missing extern function", 'extern "m" double gexo_no_cos(double x);\nfloat y = gexo_no_cos(1.0);\n',
     "the C library `m` has no function `gexo_no_cos`", (2, 11), 11, "not in the library", None, None),
]


def make_case_test(case):
    name, source, message, where, length, label, help, note = case

    def run():
        check_case(source, message, where, length, label, help, note)

    run.__name__ = name
    return run


def test_all_cases():
    problems = []
    for case in CASES:
        try:
            make_case_test(case)()
        except AssertionError as error:
            problems.append(f"{case[0]}: {error}")
    assert not problems, "\n\n".join(problems)


def test_tabs_keep_caret_aligned():
    source = 'void f() {\n\tint x = "a";\n}\n'
    _, text = rendered(source)
    assert '2 |     int x = "a";' in text, text
    column, length, _ = caret(text)
    assert (column, length) == (13, 3), (column, length, text)


def test_multiline_expression_underlines_first_line():
    _, text = rendered('int x = 1 +\n    "two";\n')
    assert "1 | int x = 1 +" in text, text
    column, length, _ = caret(text)
    assert (column, length) == (9, 3), (column, length, text)


def test_one_line_str_keeps_old_shape():
    error = compile_error("println(missing);")
    assert str(error) == "cannot find variable `missing` in this scope at line 1, column 9"


def test_closest_name():
    assert closest_name("totl", ["total", "count"]) == "total"
    assert closest_name("x", ["count"]) is None
    assert closest_name("Total", ["total"]) == "total"


def test_color_only_when_asked():
    error = compile_error('int x = "a";')
    plain = render(error.diagnostic, 'int x = "a";', "t.gx", color=False)
    colored = render(error.diagnostic, 'int x = "a";', "t.gx", color=True)
    assert "\033[" not in plain
    assert "\033[1;31merror" in colored


def run_cli(source, env=None):
    with tempfile.NamedTemporaryFile("w", suffix=".gx", delete=False) as tmp:
        tmp.write(source)
        path = tmp.name
    try:
        return subprocess.run(
            [sys.executable, "gexo.py", "check", path],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            env=env,
        ), path
    finally:
        os.remove(path)


def test_cli_prints_rendered_error():
    result, path = run_cli('int count = 0;\ncount = "five";\n')
    assert result.returncode == 1, result
    assert "Traceback" not in result.stderr, result.stderr
    out = result.stdout
    assert out.startswith("error: mismatched types: cannot assign a string to `count`"), out
    assert f"--> {path}:2:9" in out, out
    assert '2 | count = "five";' in out, out
    assert "^^^^^^ this is a string" in out, out
    assert "\033[" not in out, "no colour when stdout is not a terminal"


def test_cli_syntax_error_and_no_color_env():
    env = dict(os.environ, NO_COLOR="1")
    result, _ = run_cli("int x = 5\nprintln(x);\n", env)
    assert result.returncode == 1
    assert result.stdout.startswith("error: missing `;` at the end of the statement"), result.stdout
    assert "\033[" not in result.stdout


def test_runtime_error_rendering():
    from compiler.diagnostics import format_runtime_error

    with tempfile.NamedTemporaryFile("w", suffix=".gx", delete=False) as tmp:
        tmp.write("int f(int count) {\n    return 10 / count;\n}\nprintln(f(0));\n")
        path = tmp.name
    try:
        info = {"error": "division by zero", "file": path, "line": 2, "col": 17, "len": 5,
                "label": "this is 0", "help": "check that `count` is not 0 before dividing",
                "stack": [{"function": "main", "line": 4, "col": 9, "len": 4, "repeat": 1},
                          {"function": "g", "line": 9, "col": 1, "len": 3, "repeat": 3}], "more": 2}
        text = format_runtime_error(info, color=False)
        assert text == (
            "error: division by zero\n"
            f" --> {path}:2:17\n"
            "  |\n"
            "2 |     return 10 / count;\n"
            "  |                 ^^^^^ this is 0\n"
            "  |\n"
            "help: check that `count` is not 0 before dividing\n"
            f"note: called from `main` at {path}:4:9\n"
            f"note: called from `g` at {path}:9:1 (3 times)\n"
            "note: ... and 2 more calls"
        ), text
        # No source to show: one located line.
        info["file"] = path + ".missing"
        text = format_runtime_error(info, color=False)
        assert text == f"Runtime error: division by zero at {path}.missing:2:17", text
        # No place at all: the old one-line message.
        assert format_runtime_error({"error": "boom", "line": None}) == "Runtime error: boom"
        # No file name: line and column in words.
        info["file"] = None
        assert format_runtime_error(info, color=False) == "Runtime error: division by zero at line 2, column 17"
    finally:
        os.remove(path)


def test_array_runtime_errors_in_every_engine():
    """Array errors look like the other runtime errors (place, caret, help),
    whichever engine runs the program."""
    source = "int[] xs = [1, 2, 3];\nint i = 3;\nprintln(xs[i]);\n"
    with tempfile.NamedTemporaryFile("w", suffix=".gx", delete=False) as tmp:
        tmp.write(source)
        path = tmp.name
    try:
        for mode in ("checked", "fast", "jit"):
            result = subprocess.run([sys.executable, "gexo.py", "run", path], cwd=ROOT_DIR,
                                    capture_output=True, text=True,
                                    env=dict(os.environ, GVM_MODE=mode))
            out = result.stdout + result.stderr
            assert result.returncode == 1, (mode, out)
            assert out.startswith("error: index 3 is out of bounds for length 3"), (mode, out)
            assert f"--> {path}:3:9" in out, (mode, out)
            assert "^^^^^ this index is out of bounds" in out, (mode, out)
            assert "help: the array has 3 elements: valid indexes are 0 to 2" in out, (mode, out)
    finally:
        os.remove(path)


def test_null_object_errors_in_every_engine():
    """A field or method of null: the error underlines the null object."""
    source = ("class Node {\n    int value;\n    Node next;\n    int second() { return next.value; }\n}\n"
              "Node n = new Node();\nprintln(n.second());\n")
    with tempfile.NamedTemporaryFile("w", suffix=".gx", delete=False) as tmp:
        tmp.write(source)
        path = tmp.name
    try:
        for mode in ("checked", "fast", "jit"):
            result = subprocess.run([sys.executable, "gexo.py", "run", path], cwd=ROOT_DIR,
                                    capture_output=True, text=True,
                                    env=dict(os.environ, GVM_MODE=mode))
            out = result.stdout + result.stderr
            assert result.returncode == 1, (mode, out)
            assert out.startswith("error: null object"), (mode, out)
            assert f"--> {path}:4:27" in out, (mode, out)
            assert "^^^^ this object is null" in out, (mode, out)
            assert "help: set it to an object first (`new ...`), or check `!= null` before using it" in out, (mode, out)
            assert f"note: called from `main` at {path}:7:9" in out, (mode, out)
    finally:
        os.remove(path)


def test_python_errors_in_every_engine():
    """A Python exception is a runtime error at the Python call, in every
    engine and in an executable."""
    source = 'import py.json;\nvoid parse(string text) {\n    py value = json.loads(text);\n}\nparse("{oops");\n'
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "t.gx")
        with open(path, "w") as f:
            f.write(source)
        for mode in ("checked", "fast", "jit"):
            result = subprocess.run([sys.executable, "gexo.py", "run", path], cwd=ROOT_DIR,
                                    capture_output=True, text=True,
                                    env=dict(os.environ, GVM_MODE=mode))
            out = result.stdout + result.stderr
            assert result.returncode == 1, (mode, out)
            assert out.startswith("error: Python error: JSONDecodeError: Expecting property name"), (mode, out)
            assert f"--> {path}:3:16" in out, (mode, out)
            assert "^ Python raised an exception here" in out, (mode, out)
            assert f"note: called from `main` at {path}:5:1" in out, (mode, out)
        # Python cannot be loaded: a clean error, not a crash.
        result = subprocess.run([sys.executable, "gexo.py", "run", path], cwd=ROOT_DIR,
                                capture_output=True, text=True,
                                env=dict(os.environ, GEXO_PYTHON_LIB=os.path.join(folder, "nothing.so")))
        out = result.stdout + result.stderr
        assert result.returncode == 1, out
        assert out.startswith("error: Python is not available: cannot load the Python library"), out
        assert "help: Gexo loads the Python that built the program" in out, out


def test_missing_library_names_the_command_for_each_system():
    source = "import c.sqlite3_gexo_missing;\n"
    want = {
        "arch": "sudo pacman -S sqlite3_gexo_missing", "debian": "sudo apt install libsqlite3_gexo_missing-dev",
        "fedora": "sudo dnf install sqlite3_gexo_missing-devel", "macos": "brew install sqlite3_gexo_missing",
        "windows": "`sqlite3_gexo_missing.dll`",
    }
    old = os.environ.get("GEXO_OS")
    try:
        for system, command in want.items():
            os.environ["GEXO_OS"] = system
            _, text = rendered(source)
            help = text.split("\nhelp: ", 1)[1]
            assert command in help, (system, text)
    finally:
        if old is None:
            os.environ.pop("GEXO_OS", None)
        else:
            os.environ["GEXO_OS"] = old
    # The known packages have their real names.
    from compiler import c_imports
    assert c_imports.package_name("sqlite3", "arch") == "sqlite"
    assert c_imports.package_name("sqlite3", "debian") == "libsqlite3-dev"
    assert c_imports.package_name("sqlite3", "fedora") == "sqlite-devel"
    assert c_imports.package_name("sqlite3", "macos") == "sqlite"


def test_c_runtime_errors_in_every_engine():
    source = "import c.libc;\nint big = 5000000000;\nprintln(libc.abs(big));\n"
    with tempfile.NamedTemporaryFile("w", suffix=".gx", delete=False) as tmp:
        tmp.write(source)
        path = tmp.name
    try:
        for mode in ("checked", "fast", "jit"):
            result = subprocess.run([sys.executable, "gexo.py", "run", path], cwd=ROOT_DIR,
                                    capture_output=True, text=True, env=dict(os.environ, GVM_MODE=mode))
            out = result.stdout + result.stderr
            assert result.returncode == 1, (mode, out)
            assert out.startswith("error: 5000000000 does not fit in the C type `int`"), (mode, out)
            assert f"--> {path}:3:9" in out and "^^^^^^^^^^^^^ this number does not fit the C parameter" in out, (mode, out)
            assert "help: check the value before the call" in out, (mode, out)
    finally:
        os.remove(path)


TESTS = [
    test_python_errors_in_every_engine,
    test_missing_library_names_the_command_for_each_system,
    test_c_runtime_errors_in_every_engine,
    test_null_object_errors_in_every_engine,
    test_array_runtime_errors_in_every_engine,
    test_runtime_error_rendering,
    test_tabs_keep_caret_aligned,
    test_multiline_expression_underlines_first_line,
    test_one_line_str_keeps_old_shape,
    test_closest_name,
    test_color_only_when_asked,
    test_cli_prints_rendered_error,
    test_cli_syntax_error_and_no_color_env,
]


def check(name, fn):
    global passed, failed
    try:
        fn()
        passed += 1
        print(f"PASS: {name}")
    except Exception as error:
        failed += 1
        print(f"FAIL: {name} -> {type(error).__name__}: {error}")


if __name__ == "__main__":
    for case in CASES:
        check(case[0], make_case_test(case))
    for test in TESTS:
        check(test.__name__, test)

    print(f"\nResults: {passed} passed, {failed} failed")
    if failed > 0:
        sys.exit(1)
