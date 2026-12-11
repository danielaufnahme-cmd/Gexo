# How it works

What happens between your `.gx` file and the output on screen.

A Gexo program goes through a pipeline of stages. Each stage reads the output of the one before it.

```text
source (.gx)
   |  lexer      compiler/lexer.py
   v
tokens
   |  parser     compiler/parser.py     (node types in compiler/ast_nodes.py)
   v
AST
   |  semantic   compiler/semantic.py
   v
checked AST
   |  codegen    compiler/codegen.py
   v
bytecode  ---- optional: saved as a .gxb file
   |  GVM        gvm/src/main.rs (Rust)
   v
output
```

`gexo.py` ties the stages together. `check` stops after the semantic stage, `build` stops after code generation and writes the bytecode, and `run` goes all the way. See [Command line](cli.md).

We follow this small program through every stage:

```java
int add(int a, int b) {
    return a + b;
}
println(add(2, 3));
```

```text
5
```

## 1. Lexer

The lexer reads characters and groups them into **tokens**: keywords, names, numbers, strings, operators and punctuation. Every token remembers its line and column. Whitespace and comments are dropped.

For the first line, the tokens are:

```text
INT_TYPE    'int'  line 1 col 1
IDENTIFIER  'add'  line 1 col 5
LPAREN      '('    line 1 col 8
INT_TYPE    'int'  line 1 col 9
IDENTIFIER  'a'    line 1 col 13
COMMA       ','    line 1 col 14
...
```

The lexer reports `Syntax error` for unknown characters, unterminated strings and malformed numbers.

## 2. Parser and AST

The parser checks that the tokens follow the grammar and builds an **abstract syntax tree** (AST): a tree of nodes such as a variable declaration, a binary operation or an `if`. The node classes live in `compiler/ast_nodes.py`.

For `int x = 1 + 2;` the parser builds:

```text
VariableDeclaration(
    type='INT_TYPE', name='x',
    value=BinaryOp(left=Literal(1), operator='PLUS', right=Literal(2)))
```

Grammar mistakes, such as a missing semicolon, are `Syntax error`s.

## 3. Semantic analysis

The semantic analyser walks the AST and checks the rules that the grammar cannot: names exist, types match, conditions are `bool`, calls have the right arguments, and non-void functions return on all paths. It also tracks scopes. Problems are `Semantic error`s.

Because this stage runs before anything executes, type mistakes are found before the program starts. That is what makes Gexo statically typed.

## 4. Code generation

The code generator turns the checked AST into **bytecode**: a flat list of small instructions for each function. The top-level statements become a function named `<main>`. The `<` and `>` make sure it can never clash with a Gexo function, because Gexo names can't contain them.

Each function gets numbered **registers** (`r0`, `r1`, ...): first its parameters and variables, then temporaries. The code generator also knows every type, so it picks a typed instruction: `ADD_INT` for two ints, `ADD_FLOAT` for floats, `CONCAT` for strings. For the program above, the generated code is (shown as `python compiler/codegen.py file.gx` prints it):

```text
add(a, b):
  registers: 3 (r0=a, r1=b)
    0: (ADD_INT, [2, 0, 1])          r2 = r0 + r1
    1: (RETURN, 2)                   return r2
<main>():
  registers: 2
    0: (LOAD_CONST, [0, 2])          r0 = 2
    1: (LOAD_CONST, [1, 3])          r1 = 3
    2: (CALL, ['add', 0, 2, 0])      r0 = add(r0, r1)
    3: (PRINTLN, 0)                  println(r0)
    4: (HALT)
```

## 5. The GVM

The Gexo Virtual Machine (GVM) runs bytecode. It is a **register machine** with call frames, like Lua's: an instruction reads and writes numbered registers directly. `LOAD_CONST` puts 2 and 3 into registers 0 and 1. `CALL add` makes those two registers the first registers of `add`, so they already are its parameters `a` and `b`. `ADD_INT` adds two registers into a third, `RETURN` hands the result back into the caller's register 0, and `PRINTLN` prints it.

The GVM raises the `Runtime error`s: division by zero, integer overflow and call depth above 1000.

The compiler is written in Python, the GVM in Rust. `gexo run file.gx` compiles in Python and hands the bytecode to the GVM program `gvm`. Before running, the GVM turns every name into a number (calls point straight at the function), checks every register and jump, and proves that every typed instruction gets the right type. Then its main loop needs no name lookups, no bounds checks and no type checks.

Why it is fast:

- **Registers instead of a stack.** `x = x + 1` is one instruction (`ADD_INT_K [x, x, 1]`) instead of four pushes and pops.
- **Typed instructions.** `ADD_INT` only adds two ints; the GVM never has to find out what kind of `+` it is.
- **Combined instructions** for common pairs: compare-and-jump (`if (i < 10)`), count-and-jump at the end of a `for` loop, maths with a constant (`x * 2`, `s += "ab"`).
- **No copying on calls.** Arguments are computed straight into the registers the called function uses as its parameters.
- **Strings grow in place.** `s += "x"` adds to the end of `s` when nothing else uses that string.

Timing (`python gvm/bench/run.py --python`, AMD Ryzen 9 7900X, best of several runs):

| Benchmark (`gvm/bench/`) | First Rust GVM (stack) | Rust GVM now | Python 3.14 |
|---|---|---|---|
| `fib`: `fib(32)`, 7 million calls | 0.26 s | 0.075 s | 0.17 s |
| `loops`: 50 million loop rounds with `%` and `+` | 2.44 s | 0.33 s | 2.07 s |
| `floats`: 10 million rounds of float maths | 1.32 s | 0.21 s | 1.01 s |
| `strings`: 10 million `s += "ab"` | 0.49 s | 0.076 s | 0.21 s |
| `calls`: 10 million small calls | 0.72 s | 0.12 s | 0.39 s |
| `globals`: 20 million rounds in top-level code | 1.30 s | 0.19 s | 1.56 s |

So the GVM is now 3 to 7 times faster than the first Rust GVM, 2 to 8 times faster than the same program written in Python, and a few hundred times faster than the very first GVM, which was written in Python.

Values are numbers, booleans and strings, and Rust frees a string as soon as nothing uses it, so Gexo needs no garbage collector yet.

Full instruction list, argument formats and translation rules: [Gexo bytecode](language/bytecode.md).

## The .gxb file

`gexo build file.gx` writes `file.gxb`. It is a JSON text file. For `println("Hello, Gexo!");` it contains:

```json
{
 "format": "gxb",
 "version": 4,
 "functions": {
  "<main>": {
   "params": [],
   "locals": [],
   "registers": 1,
   "code": [
    ["LOAD_CONST", [0, "Hello, Gexo!"]],
    ["PRINTLN", 0],
    ["HALT", null]
   ],
   "globals": 0
  }
 }
}
```

(The real file spreads each instruction over several lines. The content is the same.)

| Field | Meaning |
|---|---|
| `format` | always `"gxb"`. Anything else is rejected. |
| `version` | the bytecode version, currently `4`. A different number is rejected. |
| `functions` | maps each function name to its `params`, `locals` (names of the first registers), number of `registers` and its `code`. `<main>` also says how many `globals` it has. |
| `code` | a list of `[instruction, argument]` pairs. The argument is `null` when unused, a register number, or a list. |

`gexo run file.gxb` loads the file and starts the GVM directly. It skips the lexer, parser, semantic check and code generator, so the type check is not repeated. Only run `.gxb` files that you built yourself or trust.

> [!NOTE]
> The bytecode version will change when instructions change. Rebuild old `.gxb` files from source if the GVM says the version does not match.

## Running a single stage

Every stage file can be run by itself and shows its result for `examples/hello.gx`. See [Command line](cli.md#running-one-stage-alone).

Next: [Roadmap and limits](roadmap-and-limits.md)
