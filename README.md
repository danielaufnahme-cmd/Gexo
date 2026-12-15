# Gexo

> Gexo was called Geonex until December 2026. Website: <https://getgexo.dev>

> [!NOTE]
> this project is made by me only me danielaufnahme-cmd
> the other account geonixsoftware is my seconde account

Gexo is a programming language designed to combine readability with the structure and performance-oriented design of languages such as Java and C++.

The goal of Gexo is to provide a simple, readable syntax while still being suitable for building real software.

## Project Status

> [!NOTE]
> Why so many commits on Dec 11–12? Gexo has been in development since September 2026 (see the devlog). Much of that work sat
> locally uncommited so i committed it on that day

Gexo is at version `0.0.15`, channel **alpha** (`gexo version` shows what you have). Versions are `X.Y.Z`, each number 0 to 99: `0.0.x` is alpha, `0.x` is beta, `1.x` and up is release. The version is set in one place, `pyproject.toml`.

`gexo run file.gx` compiles a Gexo program to bytecode and runs it on the Gexo Virtual Machine (GVM). The compiler (lexer, parser, AST, semantic analysis, optimizer, code generator) is written in Python. The GVM is written in Rust: a typed register machine that checks every program before it runs (bytecode version 7, with a load-time verifier). By default it translates the program to machine code with a [Cranelift](https://cranelift.dev) JIT. If that is not possible it falls back to a fast interpreter, then to a fully checked one (`GVM_MODE=jit|interp|fast|checked` picks one by hand). `gexo build --native file.gx` makes a standalone executable.

Errors look like those of Rust and Elm: the source line, a caret under the mistake, and a `help:` line. This is true for compile errors and for runtime errors, which also show the calls that led there.

**Try Gexo in your browser: <https://getgexo.dev/playground/>** (the online playground is still being built, so it may not be online yet).

Not implemented yet: self-hosting. It is listed under [Language Design](#language-design) and tracked in [`ROADMAP.md`](ROADMAP.md).

This project is not production-ready yet.

## Speed

The GVM runs programs as machine code, so number-heavy programs run about as fast as Java and C. Whole process, start-up included, best of 7 runs on one pinned core of an AMD Ryzen 9 7900X:

| Benchmark                        | Gexo    | Python 3.14 | C (`gcc -O2`) | Java 17 |
| -------------------------------- | ------- | ----------- | ------------- | ------- |
| `fib(32)`, 7 million calls       | 0.013 s | 0.168 s     | 0.003 s       | 0.033 s |
| 50 million loop rounds           | 0.037 s | 2.121 s     | 0.035 s       | 0.064 s |
| 10 million rounds of float maths | 0.015 s | 1.016 s     | 0.013 s       | 0.055 s |

Gexo here is `gexo run` (the JIT). A program built with `gexo build --native` is about as fast; the interpreter, used only when the JIT cannot run, is still 3 to 12 times faster than Python. `fib` is slower than C because C turns part of the recursion into a loop. More benchmarks and how to measure them: [Gexo compared to Python, Java and C++](docs/compared-to-other-languages.md#speed) and [How it works](docs/how-it-works.md).

## Documentation

- **Documentation:** [`docs/README.md`](docs/README.md) (getting started, tutorial, language reference, command line and internals)
- **Website:** <https://getgexo.dev>
- **Playground:** <https://getgexo.dev/playground/> (in progress)
- **Roadmap:** [`ROADMAP.md`](ROADMAP.md)
- **Changelog:** [`CHANGELOG.md`](CHANGELOG.md)
- **Devlog:** [`docs/devlog/`](docs/devlog/README.md) (what I worked on, day by day)

## Updating

Run `gexo update` for the newest release, `gexo update --beta` for the newest beta, `gexo update --alpha` for the newest published version of any kind, or `gexo update --newest` for the newest code on GitHub. `gexo get <version>` switches to exactly one version and `gexo get --list` lists them. `gexo version` shows what you have and `gexo help` lists every command.

## Current Features

What works today:

- Integer, floating-point, string and boolean values
- Variable declarations with a value (`int age = 14;`) or without (`int x;`, which gets a default value)
- Assignments (`age = 15;`) and compound assignments (`+=` `-=` `*=` `/=`)
- `++` and `--` as statements
- Unary minus (`int z = -5;`)
- Arithmetic operators: `+` `-` `*` `/` `%`
- Comparison operators: `==` `!=` `<` `>` `<=` `>=`
- Logical operators: `&&` `||` `!`
- Operator precedence and parentheses
- `if` / `else if` / `else`
- `while`
- `for` (`for (int i = 0; i < 10; i++)`)
- `break` and `continue`, `const` constants and the `char` type (`'a'`)
- Arrays: `int[] xs = [1, 2, 3];`, `new int[n]`, `xs[i]`, `len(xs)`, `xs.push(v)`, `xs.pop()`, `for (int x : xs)`, arrays of arrays, freed by a garbage collector
- Classes and objects: `class Point { int x; int y; Point(int x, int y) { ... } int sum() { ... } }`, `new Point(1, 2)`, `p.x`, `p.sum()`, `this`, `null`, objects in arrays, fields, globals, parameters and modules (`new shapes.Circle(1.0)`), linked lists and trees; freed by the same garbage collector (see [Classes](docs/reference/classes.md))
- Python imports: `import py.math;`, `import py.numpy as np;`, the `py` type, automatic conversions and `gexo pip install numpy`, in every engine and in native executables (see [Python imports](docs/reference/python-imports.md))
- `print` and `println`
- Function declarations with an explicit return type (including `void`) and typed parameters
- `return` with a value, and `return;` in `void` functions
- Function calls as statements and inside expressions (`add(5, 10);`, `int r = add(5, 10);`)
- `global` variables
- Type checking and semantic checks (undefined names, argument count and types, return types, duplicate declarations)
- Block scope
- Runtime errors (division by zero, integer overflow, too-deep recursion) that show file, line, column, the source line and the calls that led there
- A compiler optimizer: constant folding, inlining of small functions and dead-code removal
- Machine-code execution (Cranelift JIT) and standalone executables (`gexo build --native`)
- `//` and `/* */` comments
- Line and column information for tokens
- Rust/Elm-style compile errors: source line, caret, notes and `help:` suggestions
- `import math;`, `import utils;` (modules and a standard library), and `import gexo.zen;`
- C libraries with no glue code: `import c.sqlite3;`, `import c.m;` read the C header and call the library directly, in every engine and in native executables; `extern "m" double cbrt(double x);` declares one yourself (see [C libraries](docs/reference/c-imports.md))

Example:

```java
int age = 14;
float height = 1.80;
string name = "Daniel";
bool active = true;
```

## Language Design

These are the decisions that have been made for the language so far. Items marked **not implemented yet** are decided but not yet supported.

### Variables

Every variable has a fixed declared type: `int`, `float`, `string`, `bool` or `char` (one character, like `'a'`). `const int MAX = 10;` declares a constant.

A variable does not have to be given a value when it is declared.

```java
int x;          // valid: declared without a value
int y = 5;      // valid
x = 10;         // valid
x = "hello";    // type error: x is an int
```

Gexo does not use Python-style dynamic types. A variable keeps the type it was declared with.

A variable declared without a value gets a default: `0` for `int`, `0.0` for `float`, `""` for `string` and `false` for `bool`.

Values of the wrong type are rejected by type checking.

Each `{ }` block and each `for` loop has its own scope. A block cannot redeclare a name that is already declared in an outer block of the same function (like Java). A local variable may have the same name as a global.

### Functions

Functions have explicit return types. `void` means the function returns nothing.

```java
int add(int a, int b) {
    return a + b;
}

void sayHello() {
    println("Hello");
}
```

A `void` function may use `return;` to exit early. A non-void function must return a value of its return type; this is checked during semantic analysis, not by the parser.

A function call can be used as a statement or inside an expression:

```java
add(5, 10);
int result = add(5, 10);
println(add(5, 10));
return add(5, 10);
```

Semantic analysis checks the return types, the number and types of arguments, that every path of a non-void function returns, and that `return` is only used inside a function. Functions cannot be nested.

### Global variables

Global variables must be marked with `global`. A variable is not global unless it is marked.

```java
global int y = 20;
```

Every global exists from the start of the program with its default value, even one declared inside a function that has not run yet. Its `= value` runs when the declaration is reached.

```java
void setup() {
    global int bonus = 5;
}

println(bonus);   // 0
setup();
println(bonus);   // 5
```

Whether `global` declarations may appear only at the top of a file has not been decided yet.

### Boolean logic

Gexo uses symbols for boolean logic:

```java
if (x == 5 && y > 2) {
    println("valid");
}

if (!done || ready) {
    println("continue");
}
```

`and`, `or` and `not` are not Gexo operators. `&&` and `||` are short-circuit: the right side is not evaluated if the left side already decides the result.

### Conditions

Gexo does not use Python-style truthiness. A condition must be a `bool`.

```java
bool ready = true;
int count = 3;

if (ready) { }   // valid
if (count) { }   // error: count is an int, not a bool
```

Non-boolean conditions are rejected by type checking.

### Classes

Classes are written like Java's: fields, one constructor with the class's name, and methods. Inside a method, fields and other methods can be used by their bare names, or through `this`. Objects are references (`==` means the same object), and a class-typed variable can hold `null`.

```java
class Point {
    int x;
    int y;
    Point(int x, int y) { this.x = x; this.y = y; }
    int sum() { return x + y; }
}
Point p = new Point(1, 2);
println(p.sum());   // 3
println(p);         // Point{x: 1, y: 2}
```

There is no inheritance yet. See [Classes](docs/reference/classes.md).

### Imports

Gexo will support several kinds of imports. Each import ends with a semicolon.

```java
import math;            // Gexo module (no .gx extension needed)
import earnings.json;   // data file
import py.math;         // Python module, through the py namespace
import c.sqlite3;       // C library, through the c namespace
```

Python modules work now: `import py.math;` then `math.sqrt(2.0)`; packages from pip too (`import py.numpy as np;` after `gexo pip install numpy`). Values from Python have the type `py`, and `float r = math.sqrt(2.0);` converts by itself. See [Python imports](docs/reference/python-imports.md). C libraries work too: `import c.m;` then `m.cbrt(27.0)`, read straight from the C header; pointers have the type `c.ptr`. See [C libraries](docs/reference/c-imports.md). Data files (`import earnings.json;`) may be supported later.

- Imports: `import math;` loads a standard module (`math`, `strings`, `files`, `io`), `import utils;` / `import lib.utils;` load your own files, used as `utils.add(1, 2)` (see docs/reference/modules.md and docs/reference/stdlib.md). The hidden `import gexo.zen;` prints the Zen of Gexo, and the `gexo.` name is reserved for official modules.

### Planned for later

These are intentionally not part of the language yet:

- Inheritance, interfaces, static members, access modifiers (`public`, `private`), generics, operator overloading and method overloading for classes
- Interoperability with languages other than Python and C

## Language Goals

Gexo is being designed with the following goals:

- Readable syntax
- Simple language design
- Predictable behavior
- Good performance
- Automatic memory management
- A useful standard library
- Cross-platform support
- Interoperability with existing libraries where practical
- A language and toolchain that can eventually become largely self-hosted

## Example

A basic Gexo program looks like this:

```java
int add(int a, int b) {
    return a + b;
}

int age = 14;
string name = "Daniel";
bool member = true;

if (age >= 13 && member) {
    println("Hello " + name);
}
```

The syntax is still being developed, so examples may change as the language evolves.

## Development

Gexo is currently being developed from the ground up.

The development process, and where each stage lives:

1. Lexer (`compiler/lexer.py`)
2. Parser (`compiler/parser.py`)
3. Abstract Syntax Tree (`compiler/ast_nodes.py`)
4. Semantic analysis and type checking (`compiler/semantic.py`)
5. Code generation to Gexo bytecode, with an optimizer (`compiler/codegen.py`)
6. The Gexo Virtual Machine, GVM: a typed register machine in Rust (`gvm/`), with a load-time verifier, a fast interpreter and a Cranelift JIT. The compiler is written in Python, the GVM in Rust.
7. Standard library (not started)
8. Tooling (the `gexo` command exists; formatter, packages and editor support do not)
9. Self-hosting

Strings are freed as soon as nothing uses them (reference counting). Arrays are freed by a tracing garbage collector in the GVM, in every engine, so cycles (an object that refers back to itself, a doubly linked list) are freed too. Objects use the same heap and collector. See [Arrays](docs/reference/arrays.md) and [Classes](docs/reference/classes.md).

The long-term goal is to write the compiler in Gexo itself, while the GVM stays in a low-level language (like `javac` and the JVM).

The architecture and order of these stages may change as development continues.

## Building

Gexo is still an early development project. To install it, clone the repository and install the `gexo` command:

```sh
git clone https://github.com/danielaufnahme-cmd/Gexo.git && cd Gexo
./install.sh                                              # macOS and Linux
powershell -ExecutionPolicy Bypass -File install.ps1      # Windows
```

You need Python 3.9 or newer, Rust and git. You can also skip the install and run `python gexo.py` from the cloned folder instead of `gexo` (the GVM must be built once with `cargo build --release --manifest-path gvm/Cargo.toml`). See [Getting started](docs/getting-started.md) for details.

To check a Gexo file (lexer, parser and semantic analysis; prints the functions and global variables):

```sh
gexo check path/to/file.gx
```

To compile and run a Gexo file in one step:

```sh
gexo run path/to/file.gx
```

To compile a Gexo file to bytecode first and run it later (like Java's `.class` files):

```sh
gexo build path/to/file.gx    # writes path/to/file.gxb
gexo run path/to/file.gxb     # runs the bytecode on the GVM
```

A `.gxb` file is JSON with a format name and version (currently 5), so a file built by an older version is rejected with a clear message.

To make a standalone executable (needs a C linker, the same one Rust needs):

```sh
gexo build --native path/to/file.gx    # writes path/to/file (file.exe on Windows)
./path/to/file
```

Errors are printed in the Rust/Elm style: `error: ...`, then the file, line and column, the source line with a caret, and a `help:` line. See [Errors](docs/reference/errors.md).

Each compiler file also prints its own stage when run directly on `examples/hello.gx`:

```sh
python compiler/lexer.py       # tokens
python compiler/parser.py      # recognised statements
python compiler/ast_nodes.py   # the syntax tree
python compiler/semantic.py    # semantic check result
python compiler/codegen.py     # bytecode
gvm/target/release/gvm hello.gxb   # runs a built program on the GVM
```

### Tests

```sh
python tests/test_parser.py
python tests/test_semantic.py
python tests/test_codegen.py
python tests/test_gvm.py
python tests/test_errors.py
python tests/test_tools.py
python tests/test_differential.py
python tests/test_py_imports.py
python tests/test_c_imports.py
uv run --with pytest pytest -q
```

## Contributing

Gexo is currently primarily a personal development project, but contributions, ideas, bug reports, and discussions may be welcome as the project develops.

Before contributing major changes, please open an issue to discuss the proposed change.

## License

Gexo is licensed under the MIT License.

See the `LICENSE` file for the complete license text.

## Disclaimer

Gexo is experimental software and is provided for development and educational purposes. It is not currently intended for production use.

## Roadmap

A short summary. See [`ROADMAP.md`](ROADMAP.md) for the full roadmap.

- [x] Initial lexer
- [x] Token types
- [x] Basic value parsing
- [x] Expression parsing
- [x] Assignment parsing
- [x] `if` / `else`
- [x] `while`
- [x] `for`
- [x] Functions
- [x] Function calls
- [x] `global` variables
- [x] Imports (modules, Python modules and C libraries)
- [x] Complete parser
- [x] Abstract Syntax Tree
- [x] Semantic analysis
- [x] Type checking
- [x] Code generation
- [x] Runtime / virtual machine (GVM in Rust, register machine)
- [x] Optimizer
- [x] Machine-code JIT and native executables
- [x] Rust/Elm-style compile and runtime errors
- [x] Versions, `gexo update` and `gexo get`
- [ ] Online playground (in progress)
- [x] `break` and `continue`, `const`, `char`
- [x] Arrays and a garbage collector
- [x] Classes and objects (no inheritance yet)
- [x] Standard library (`math`, `strings`, `files`, `io`)
- [ ] Self-hosting

## About

Gexo is being built as an independent programming language project with the long-term goal of becoming a complete, usable programming language and development ecosystem.
