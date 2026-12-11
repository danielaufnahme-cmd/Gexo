# Gexo

> Gexo was called Geonex until December 2026. Website: https://getgexo.dev

> [!NOTE]
> this project is made by me only me danielaufnahme-cmd
> the other account geonixsoftware is my seconde account

Gexo is a programming language designed to combine the readability of Python with the structure and performance-oriented design of languages such as Java and C++.

The goal of Gexo is to provide a simple, readable syntax while still being suitable for building real software.

## Project Status

Gexo has reached a working alpha (`0.1.0-alpha`).

`gexo run file.gx` compiles a Gexo program to bytecode and runs it on the Gexo Virtual Machine (GVM). The lexer, parser, AST, semantic analysis, code generator and GVM all exist. The compiler is written in Python and the GVM in Rust.

Not implemented yet: imports, a standard library, arrays, `const`, `char`, objects / classes, and self-hosting. They are listed under [Language Design](#language-design) and tracked in [`ROADMAP.md`](ROADMAP.md).

This project is not production-ready yet.

## Documentation

* **Documentation:** [`docs/README.md`](docs/README.md) (getting started, tutorial, language reference, command line and internals)
* **Devlog:** [`docs/devlog/`](docs/devlog/README.md) (what I worked on, day by day)

## Updating

Run `gexo update` for the newest release, or `gexo update --beta` for the newest development version. `gexo version` shows what you have and `gexo help` lists every command.

## Current Features

What works today:

* Integer, floating-point, string and boolean values
* Variable declarations with a value (`int age = 14;`) or without (`int x;`, which gets a default value)
* Assignments (`age = 15;`) and compound assignments (`+=` `-=` `*=` `/=`)
* `++` and `--` as statements
* Unary minus (`int z = -5;`)
* Arithmetic operators: `+` `-` `*` `/` `%`
* Comparison operators: `==` `!=` `<` `>` `<=` `>=`
* Logical operators: `&&` `||` `!`
* Operator precedence and parentheses
* `if` / `else if` / `else`
* `while`
* `for` (`for (int i = 0; i < 10; i++)`)
* `print` and `println`
* Function declarations with an explicit return type (including `void`) and typed parameters
* `return` with a value, and `return;` in `void` functions
* Function calls as statements and inside expressions (`add(5, 10);`, `int r = add(5, 10);`)
* `global` variables
* Type checking and semantic checks (undefined names, argument count and types, return types, duplicate declarations)
* Block scope
* Runtime errors for division by zero and too-deep recursion
* `//` and `/* */` comments
* Line and column information for tokens
* Syntax error reporting with line and column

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

Every variable has a fixed declared type: `int`, `float`, `string` or `bool`.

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

### Imports

Gexo will support several kinds of imports. Each import ends with a semicolon.

```java
import math;            // Gexo module (no .gx extension needed)
import earnings.json;   // data file
import py.math;         // Python module, through the py namespace
```

More data formats (and Python libraries such as `py.numpy` or `py.pandas`) may be supported later. How Python code is run from Gexo has not been decided yet.

* Imports: **not implemented yet**

### Planned for later

These are intentionally not part of the language yet:

* `const`
* Arrays
* `char`
* Objects / classes (the keyword has not been chosen)
* Interoperability with languages other than Python

## Language Goals

Gexo is being designed with the following goals:

* Readable syntax
* Simple language design
* Predictable behavior
* Good performance
* Automatic memory management
* A useful standard library
* Cross-platform support
* Interoperability with existing libraries where practical
* A language and toolchain that can eventually become largely self-hosted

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
5. Code generation to Gexo bytecode (`compiler/codegen.py`) and the Gexo Virtual Machine, GVM, a typed register machine (`gvm/src/main.rs`). The compiler is written in Python, the GVM in Rust.
6. Standard library
7. Tooling
8. Self-hosting

Garbage collection is not needed yet: values are numbers, booleans and strings, and Rust frees each string when nothing uses it anymore. A garbage collector is planned for when arrays and classes arrive.

The long-term goal is to write the compiler in Gexo itself, while the GVM stays in a low-level language (like `javac` and the JVM).

The architecture and order of these stages may change as development continues.

## Building

Gexo is still an early development project. To install it, clone the repository and install the `gexo` command:

```sh
git clone https://github.com/danielaufnahme-cmd/Gexo.git && cd Gexo
./install.sh                                              # macOS and Linux
powershell -ExecutionPolicy Bypass -File install.ps1      # Windows
```

You can also skip the install and run `python gexo.py` from the cloned folder instead of `gexo`. See [Getting started](docs/getting-started.md) for details.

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

A `.gxb` file is JSON with a format name and version, so a file built by an older version is rejected with a clear message.

Errors are printed as `Syntax error: ...`, `Semantic error: ...` or `Runtime error: ...`.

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

* [x] Initial lexer
* [x] Token types
* [x] Basic value parsing
* [x] Expression parsing
* [x] Assignment parsing
* [x] `if` / `else`
* [x] `while`
* [x] `for`
* [x] Functions
* [x] Function calls
* [x] `global` variables
* [ ] Imports
* [x] Complete parser
* [x] Abstract Syntax Tree
* [x] Semantic analysis
* [x] Type checking
* [x] Code generation
* [x] Runtime / virtual machine (Python version)
* [ ] Standard library
* [ ] Self-hosting

## About

Gexo is being built as an independent programming language project with the long-term goal of becoming a complete, usable programming language and development ecosystem.
