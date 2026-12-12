# Changelog

All notable changes to Gexo are documented in this file.

The format is based on Keep a Changelog. Versions are `X.Y.Z`, each number 0 to 99: `0.0.x` is alpha, `0.x` is beta, `1.x` and up is release. The version is set in `pyproject.toml`.

## [0.0.1] - alpha (not published yet)

The first working alpha, December 2026: `gexo run file.gx` compiles to bytecode and runs it on the GVM. (Earlier notes called it `0.1.0-alpha`; the version is now `0.0.1`.)

* Renamed the language from Geonex to Gexo (`gexo.py`, `.gx`, `.gxb`)

### Changed since the first working alpha

* `break;` and `continue;` in `while` and `for` loops. They affect the innermost loop; `continue` in a `for` loop still runs the update. Outside a loop they are a compile error (``break` outside of a loop``). `break` and `continue` are keywords now and cannot be names.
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

Gexo is at `0.0.1` (alpha). It has not reached a beta or an official release yet.
