# Changelog

All notable changes to Gexo are documented in this file.

The format is based on Keep a Changelog. Versions are `X.Y.Z`, each number 0 to 99: `0.0.x` is alpha, `0.x` is beta, `1.x` and up is release. The version is set in `pyproject.toml`.

## [Unreleased]

### Added

* `break;` and `continue;` in `while` and `for` loops. They affect the innermost loop; `continue` in a `for` loop still runs the update. Outside a loop they are a compile error (``break` outside of a loop``).
* Constants: `const int MAX = 10;` at the top level, in functions, or `global const` inside a function. A constant needs a value; changing it with `=`, `+=` or `++` is a compile error that points at the declaration. A constant with a literal value is folded into the code that uses it.
* The `char` type: one Unicode character in single quotes (`'a'`, `'😀'`), with the escapes `'\n'`, `'\t'`, `'\r'`, `'\0'`, `'\\'`, `'\''` and `'\"'`. Chars print as the character, compare with `==`, `!=`, `<`, `<=`, `>`, `>=`, and join a string with `+` (either side). `int(c)` gives the code, `char(n)` the character (`invalid character code` at run time if `n` is not a Unicode code point).
* Modules: `import utils;` loads `utils.gx` next to the file, `import lib.utils;` loads `lib/utils.gx`; use them as `utils.add(1, 2)` and `utils.count`. Each module runs once, at its first import; import cycles are an error; errors name the module's file, also at runtime. `gexo build` (and `--native`) still makes one self-contained file. See docs/reference/modules.md.
* A standard library: `math`, `strings`, `files` and `io` (`import math;`), see docs/reference/stdlib.md. Works the same in every GVM mode, in native executables and (except files and input) in the playground.
* Python imports: `import py.math;`, `import py.json;`, `import py.numpy as np;` and `.py` files next to the program. Values from Python have the new type `py` (`None` is `null`): attributes (`math.pi`), calls (`math.sqrt(2.0)`, `obj.method(x)`, a `py` variable `f(x)`), `p[i]`, `len(p)`, `for (py x : p)`, `==` and printing (`str(p)`). Gexo values go into Python by themselves (int, float, bool, char, string, arrays as lists, `null`); `int(p)`, `float(p)`, `string(p)`, `bool(p)` and `py(x)` convert by hand, and declarations, assignments, arguments and `return` convert by themselves (`float r = math.sqrt(2.0);`). Python exceptions are runtime errors (`Python error: ValueError: ...`) with the place. Works in every engine and in `gexo build --native` executables; libpython is loaded while the program runs (never linked), only by programs that import Python; unreachable Python values are freed by the garbage collector. A missing package is a compile error with the help `install it with: gexo pip install numpy`. The playground says `Python imports are not available in the playground`. See [Python imports](docs/reference/python-imports.md).
* `gexo pip install <package>` (any pip command): pip of the Python that runs Gexo.
* Other unknown imports say which module is missing.
* `gexo run` passes its standard input to the program (for `io.read_line()`).
* Arrays: `int[]`, `float[]`, `bool[]`, `string[]`, `char[]` and arrays of arrays (`int[][]`); literals `[1, 2, 3]` and `[]`, `new int[n]`, `xs[i]`, `xs[i] = v`, `xs[i] += v`, `xs[i]++`, `len(xs)`, `xs.push(v)`, `xs.pop()` and for-each loops `for (int x : xs)`. Arrays are references (`==` means the same array) and print like `[1, 2, 3]` (`["a", "b"]` for strings). See [Arrays](docs/reference/arrays.md).
* Out-of-bounds indexes, `pop()` on an empty array and negative sizes are runtime errors with the place and a help line, in every engine.
* A garbage collector (tracing mark and sweep) for arrays in the interpreters, the JIT and native executables (shadow stack); `GVM_GC_STATS=1` prints its counters.
* Classes and objects: `class Point { int x; int y; Point(int x, int y) { ... } int sum() { ... } }`, `new Point(1, 2)`, fields (`p.x`, `p.x = 5`, `p.x += 1`, `p.x++`), methods (`p.sum()`), `this`, bare field and method names inside methods, field initializers (`int y = 3;`), and `null` for class-typed values. Objects are references (`==` means the same object) and print like `Point{x: 1, y: 2}`. Class types work for variables, globals, parameters, results, array elements (`Point[]`, `new Point[n]` gives nulls) and fields, so linked lists and trees work. Classes of a module are used as `shapes.Circle` and `new shapes.Circle(1.0)`. Using a field or method of `null` is the runtime error `null object` (with the place and a help line) in every engine. Objects share the arrays' heap and garbage collector, so cycles between objects are freed. No inheritance, interfaces, static members, access modifiers, generics or overloading yet. See [Classes](docs/reference/classes.md).
* C libraries: `import c.sqlite3;`, `import c.m;`, `import c.libc;` or any other `import c.NAME;` finds the library and reads its header (with `cc -E` and a small C declaration reader), so every function and `#define` number constant can be called without glue code (`sqlite3.sqlite3_open(...)`, `m.M_PI`). Without a C compiler, shipped bindings in `std/c/` cover `m`, `libc` and `sqlite3`. `extern "lib" <C declaration>;` and `extern "lib" { ... }` declare functions by hand. C integers are `int` (arguments that do not fit the C type are a runtime error), `float`/`double` are `float`, `const char *` parameters take a `string` (a temporary NUL-terminated copy), `char *` results are copied into a `string` (`NULL` is `""`), and other pointers are the new type `c.ptr` with `null`. `c.box()`, `c.unbox(p)`, `c.free(p)` and `c.string_at(p)` handle out-parameters. Works in the checked and fast interpreters, the JIT and native executables, which load the library with `dlopen` / `LoadLibrary` at the first call (no link-time dependency, no libffi). A missing library is a compile error with the install command for Arch, Debian/Ubuntu, Fedora, macOS or Windows; unknown functions get "did you mean"; variadic functions, structs by value, `long double` and more than 8 parameters are clear errors. Not available in the playground. See [C libraries](docs/reference/c-imports.md).
* Bytecode version 7: the Python instructions (`PY_IMPORT`, `PY_GETATTR`, `PY_CALL`, `PY_CALL_METHOD`, `PY_GETITEM`, `PY_FROM`, `PY_TO`, `PY_LIST`, `PY_LEN`, `PY_EQ`) and the top-level `"python"` section; the `C_CALL` instruction and the `"c_functions"` table. Rebuild old `.gxb` files.
* Bytecode version 6, one version for all of the above: `INT_TO_CHAR` and `CHAR_TO_STRING` (a char is its code point in a register), `BUILTIN`, line-table entries that name a module's file (`"file"`), the `ARR_*` instructions, and the `OBJ_*` instructions with an optional `"classes"` table. Rebuild old `.gxb` files.

### Changed

* `break`, `continue`, `const`, `char`, `new`, `class`, `this` and `null` are keywords now and cannot be names.
* `arr.length` is now a compile error from the type checker ("arrays have no field `length`", help: `len(xs)`) instead of the parser.
* `'text'` in single quotes is now the error "a char literal holds only one character" (with the same help: use double quotes for text). `int(...)` and other type names followed by `(` are conversions: only `int(char)` and `char(int)` exist so far, the rest is a compile error.

## [0.0.1] - alpha (not published yet)

The first working alpha, December 2026: `gexo run file.gx` compiles to bytecode and runs it on the GVM. (Earlier notes called it `0.1.0-alpha`; the version is now `0.0.1`.)

* Renamed the language from Geonex to Gexo (`gexo.py`, `.gx`, `.gxb`)

### Changed since the first working alpha

* The GVM is a Rust program (`gvm/`), about 50 times faster than the first, Python-based GVM, which is retired. `int` is now 64 bits and overflow is a runtime error.
* The GVM is a register machine with typed and combined instructions (bytecode version 4): 3-7x faster than the first Rust GVM. Proven-typed programs run with untagged 8-byte registers and cheaper calls.
* The compiler has an optimizer: it folds constants, inlines small functions and removes dead code. A `void` function that ends in an `if` no longer fails with "Instruction pointer out of range".
* The GVM runs programs as machine code (a Cranelift JIT, 4-6x faster than its interpreter on number-heavy code), falls back to the fast interpreter and then to the checked one (`GVM_MODE=jit|interp|fast|checked`), and checks every program when it loads (a load-time verifier).
* `gexo build --native file.gx` makes a standalone executable (needs a C linker).
* Compile errors look like Rust and Elm errors: file, line and column, the source line with a caret, notes and `help:` suggestions.
* Runtime errors show where they happened the same way: the source line with the mistake underlined, a help line and the calls that led there (bytecode version 5 adds line tables; rebuild old `.gxb` files). Without the source: `Runtime error: division by zero at prog.gx:7:17`. Messages are lower case (`division by zero`, `integer overflow`, `maximum call depth exceeded`).
* Floats print exactly like Python's `repr` (ties round half to even).
* The GVM is also a Rust library (`gvm::run_bytecode`) that builds for WebAssembly (`--no-default-features`), for the browser playground.
* `gexo update [--beta|--alpha|--newest]`, `gexo get <version>`, `gexo get --list` and `gexo version`; the version rules above.
* Hidden extras: `import gexo.zen;` prints the Zen of Gexo (other imports are still errors; `gexo.` names are kept for official modules), `gexo coffee` and `gexo --origin`.

### Planned

* Online playground (in progress)
* `break` and `continue`
* Arrays, with a garbage collector for arrays and objects
* Standard library
* Imports
* `const`, `char`, objects / classes
* Self-hosting

### Added in the first working alpha

* `gexo` command and one-step setup scripts: `./install.sh` (macOS, Linux) and `install.ps1` (Windows)

* Initial Gexo lexer
* Token system
* Integer values
* Floating-point values
* String values
* Boolean values
* Basic variable declarations
* Basic operators
* Syntax error reporting
* Line and column information for tokens
* `//` and `/* */` comments
* Initial parser
* Expressions with operator precedence and parentheses
* Logical operators `&&`, `||` and `!`
* Assignments
* `if` / `else if` / `else`
* `while`
* `for`
* `print` / `println`
* Function declarations with explicit return types and typed parameters
* `return` with a value
* Function calls as statements
* `int x;` without a value (defaults `0`, `0.0`, `""`, `false`)
* `+=`, `-=`, `*=`, `/=` and `++` / `--` as statements
* Unary minus (`int z = -5;`)
* `void` functions and `return;`
* Function calls inside expressions
* `global` variables
* Abstract Syntax Tree (`compiler/ast_nodes.py`) with tree printing
* Semantic analysis: type checking, undefined variables and functions, argument count and types, return types, all paths return, `return` outside a function, nested functions, duplicate declarations
* Block scope: each `{ }` and each `for` loop has its own scope
* Code generator: AST to GVM bytecode (`compiler/codegen.py`)
* Gexo Virtual Machine, a stack machine with call frames, written in Python (`gvm/gvm.py`; since replaced by the Rust register machine above)
* Command line: `python gexo.py check file.gx` and `python gexo.py run file.gx`
* Runtime errors for division by zero and too-deep recursion
* Short-circuit `&&` and `||`
* Tests: `tests/test_parser.py`, `tests/test_semantic.py`, `tests/test_codegen.py`, `tests/test_gvm.py` and pytest

### Language decisions

Documented in `README.md` and `ROADMAP.md`:

* Variables can be declared without a value (`int x;`)
* A variable keeps its declared type; assigning a value of another type is a type error
* Functions can return `void`, and `void` functions may use `return;`
* Global variables must be marked with `global`; every global exists from the start of the program with its default value, and its `= value` runs when the declaration is reached
* A block cannot redeclare a name already declared in an outer block of the same function (like Java); a local may share a name with a global
* Boolean logic uses `&&`, `||` and `!`; `and`, `or` and `not` were removed from the lexer
* Conditions must be `bool`; there is no truthiness
* Integer division rounds toward zero like Java (`-7 / 2 = -3`, `-7 % 2 = -1`)
* Booleans print as `true` / `false`
* Function arguments must be separated by commas
* Imports end with a semicolon: `import math;`, `import earnings.json;`, `import py.math;` (not implemented yet)
* `const`, arrays, `char`, objects/classes and other-language interoperability are planned for later

### Fixed in the first working alpha

* `int x;` (declaration without a value) was rejected
* `y += 5;` and `y++;` were rejected as statements
* `void` functions and `return;` were rejected
* A function call inside an expression failed (`int x = add(5, 10);`); `examples/hello.gx` now parses
* `add(5 6);` was accepted without a comma
* A file ending right after a type (`int`) crashed with a Python `IndexError` instead of a syntax error
* The lexer read `examples/hello.gx` whenever it was imported

## Version History

Gexo is at `0.0.15` (alpha). It has not reached a beta or an official release yet.
