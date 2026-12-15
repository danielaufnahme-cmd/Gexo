# Python imports

A Gexo program can use Python modules: the standard library (`math`,
`json`, `random`, ...), packages from pip (`numpy`, ...) and `.py` files
next to the program.

```java
import py.math;
import py.json;
import py.numpy as np;

float root = math.sqrt(2.0);
println(root);                      // 1.4142135623730951
println(math.pi);                   // 3.141592653589793
println(json.dumps([1, 2, 3]));     // [1, 2, 3]
py grid = np.zeros(3);
println(grid);                      // [0. 0. 0.]
```

It works the same in every engine: `gexo run` (machine code), the
interpreters (`GVM_MODE=interp|fast|checked`) and executables made with
`gexo build --native`.

## Importing

- `import py.name;` imports the Python module `name`, used as `name`.
- `import py.a.b;` imports `a.b` (Python's `import a.b`), used as `b`.
- `import py.numpy as np;` gives it another name.
- Python imports come first in a file, like other imports.
- The module must be installed for the Python that runs `gexo`. If it is
  not, the program does not compile:

  ```text
  error: cannot find the Python module `numpy`
   --> main.gx:1:8
    |
  1 | import py.numpy as np;
    |        ^^^^^^^^ not installed
    |
  help: install it with: gexo pip install numpy
  ```

- `gexo pip install <package>` runs pip of that Python
  (`python -m pip install <package>`), so the package lands where Gexo looks.
  Any pip command works: `gexo pip list`, `gexo pip uninstall numpy`.
- A `helper.py` next to the program is found as `import py.helper;`.

## The type `py`

Every value that comes from Python has the type `py`: a reference to a
Python object. Python's `None` is Gexo's `null`.

```java
py text = json.dumps([1, 2]);
py nothing = null;              // None, for Python
```

What you can do with a `py` value:

| Gexo | Python |
|---|---|
| `math.pi` | `math.pi` (an attribute) |
| `math.sqrt(2.0)`, `text.upper()` | a call of a function or method |
| `f(x)`, where `f` is a `py` variable | `f(x)` |
| `p[i]`, `d["key"]` | `p[i]`, `d["key"]` |
| `len(p)` | `len(p)` |
| `for (py x : p) { ... }` | `for x in p: ...` (`p` is read into a list first) |
| `p == q`, `p != 5` | `p == q` turned into a bool |
| `p == null` | `p is None` |
| `println(p)` | `print(p)` (it prints `str(p)`) |

`py` works everywhere a type does: variables, globals, parameters, return
types, fields of classes and arrays (`py[]`). A `py` variable without a
value is `null`.

Not yet: math and `+` on `py` values (convert first, see below), changing
a part of a Python value (`p[i] = v`, `p.name = v`; call
`p.__setitem__(i, v)` or `p.__setattr__("name", v)` instead), keyword
arguments, and Python names that are Gexo keywords after a `.` (`b.print`,
`b.int`; use `builtins.getattr(b, "print")`).

## Gexo values into Python

Arguments of Python calls, and values stored in a `py` variable, turn into
Python values by themselves:

| Gexo | Python |
|---|---|
| `int` | `int` |
| `float` | `float` |
| `bool` | `bool` |
| `char` | a string of one character |
| `string` | `str` |
| an array (`int[]`, `string[][]`, `py[]`, ...) | a new `list` (a copy) |
| `null` | `None` |
| a `py` value | the same object |

`py(x)` does it by hand: `py five = py(5);`. Objects of Gexo classes cannot
go to Python.

## Python values into Gexo

`int(p)`, `float(p)`, `string(p)` and `bool(p)` turn a `py` value into a
Gexo value, the way Python's `int(p)`, `float(p)`, `str(p)` and `bool(p)`
do. Where the type is clear it happens by itself: in declarations,
assignments, arguments of Gexo functions and `return`:

```java
float root = math.sqrt(2.0);   // the same as float(math.sqrt(2.0))
int down = math.floor(2.5);    // 2
string s = math.pi;            // "3.141592653589793"
```

This is the friendlier choice: Python functions have no declared types, so
the Gexo side says what it wants. It is not done inside math and `+`:
`math.pi * 2.0` is an error with the help `float(math.pi)`, so a number from
Python never silently becomes a string or the other way round.

If Python cannot convert the value, it is a runtime error with Python's
message:

```text
error: Python error: ValueError: invalid literal for int() with base 10: 'abc'
```

## Errors

A Python exception stops the program like any runtime error, with the place
of the Python call and the calls that led there:

```text
error: Python error: ValueError: math domain error
 --> main.gx:4:12
  |
4 |     return math.sqrt(x);
  |            ^^^^^^^^^^^^ Python raised an exception here
```

If Python cannot be loaded when the program runs (for example an executable
copied to a computer without that Python), the first Python call stops the
program with `Python is not available: ...` and a help line.

## Which Python

Gexo uses the Python that runs `gexo` (the compiler). When a program is
compiled, the bytecode records that Python's library (`libpython`), its
home folder and its module path (`sys.path`, with the program's folder
first). The GVM loads that library while the program runs, at its first
Python instruction; it is not linked into the GVM or into executables.
Programs without `py.` imports never load Python and run exactly as fast as
before.

- `GEXO_PYTHON_LIB=/path/to/libpython3.13.so` makes the GVM load another
  library (both when compiling and when running).
- If the recorded library is missing, the GVM tries the library of the same
  Python version by its usual name (`libpython3.13.so.1.0`,
  `python313.dll`, ...).
- The Python needs a shared library (`--enable-shared`; the python.org,
  Homebrew, Windows, distribution and `uv` Pythons have one). A Python
  without one is a compile error with a help line.
- Python's `print` and Gexo's `println` write to the same output, in order.

## Memory and speed

A `py` value holds one reference to its Python object. When nothing in the
program reaches the value any more, the garbage collector frees it and
Python gets its reference back, in every engine. Each Python value counts
as 1 KB for the collector, so a loop that makes many of them collects
often and memory stays bounded.

Crossing into Python costs about 25 to 100 ns per operation with
`gexo run` (an attribute read, a call with a float in and out; numbers from
`gvm/bench/py_calls.gx`), plus about 10 ms once to start Python. The work
done inside Python runs at Python's speed.

## The playground

The browser playground has no Python. `import py.math;` there is the
compile error `Python imports are not available in the playground`.
