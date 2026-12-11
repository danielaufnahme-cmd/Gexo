# Changelog

All notable changes to Gexo will be documented in this file.

The format is based on Keep a Changelog.

## [Unreleased]

### Changed

* GVM is now a register machine with typed and combined instructions (bytecode version 4): 3-7x faster than the first Rust GVM; rebuild old `.gxb` files.

### Planned

* Imports
* Standard library
* Arrays, `const`, `char`, objects / classes
* Saving bytecode to a file
* GVM in C or Rust, with a mark-and-sweep garbage collector
* Self-hosting

## [0.1.0-alpha] - 2026-12-11

First working alpha: `python gexo.py run file.gx` compiles to bytecode and runs it on the GVM.

* Renamed the language from Geonex to Gexo (`gexo.py`, `.gx`, `.gxb`)

### Added

* The GVM is rewritten in Rust (`gvm/`), about 50 times faster; the Python GVM is retired. `int` is now 64 bits and overflow is a runtime error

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
* Gexo Virtual Machine, a stack machine with call frames (`gvm/gvm.py`)
* Command line: `python gexo.py check file.gx` and `python gexo.py run file.gx`
* Runtime errors for division by zero and too-deep recursion
* Short-circuit `&&` and `||`
* Tests: `tests/test_parser.py`, `tests/test_semantic.py`, `tests/test_codegen.py`, `tests/test_gvm.py` and pytest

### Changed

Language decisions documented in `README.md` and `ROADMAP.md`:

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

### Fixed

* `int x;` (declaration without a value) was rejected
* `y += 5;` and `y++;` were rejected as statements
* `void` functions and `return;` were rejected
* A function call inside an expression failed (`int x = add(5, 10);`); `examples/hello.gx` now parses
* `add(5 6);` was accepted without a comma
* A file ending right after a type (`int`) crashed with a Python `IndexError` instead of a syntax error
* The lexer read `examples/hello.gx` whenever it was imported

## Version History

Gexo has reached a first alpha (`0.1.0-alpha`). It has not reached an official release yet.
