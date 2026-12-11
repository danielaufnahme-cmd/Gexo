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

For the program above, the generated code is (shown in a simplified form; `RETURN` really carries a flag, `True` when it returns a value, and `CALL` carries the pair `('add', 2)`):

```text
add(a, b):
    0: LOAD_LOCAL a
    1: LOAD_LOCAL b
    2: ADD
    3: RETURN
<main>():
    0: PUSH 2
    1: PUSH 3
    2: CALL add, 2
    3: PRINTLN
    4: HALT
```

## 5. The GVM

The Gexo Virtual Machine (GVM) runs bytecode. It is a **stack machine** with call frames: instructions take their inputs from a stack and push their result back. `PUSH 2`, `PUSH 3` puts both numbers on the stack. `CALL add, 2` makes a new frame, moves two values into the parameters `a` and `b`, and runs `add`. `ADD` takes the top two values and pushes their sum. `RETURN` returns to the caller with the result on the stack, and `PRINTLN` prints it.

The GVM raises the `Runtime error`s: division by zero and call depth above 1000.

The compiler is written in Python, the GVM in Rust. `gexo run file.gx` compiles in Python and hands the bytecode to the GVM program `gvm`. Before running, the GVM turns every name into a number: variables become numbered slots and calls point straight at the function, so the main loop never looks up a name. That makes it about 50 times faster than the first GVM, which was written in Python.

Values are numbers, booleans and strings, and Rust frees a string as soon as nothing uses it, so Gexo needs no garbage collector yet.

Full instruction list, argument formats and translation rules: [Gexo bytecode](language/bytecode.md).

## The .gxb file

`gexo build file.gx` writes `file.gxb`. It is a JSON text file. For `println("Hello, Gexo!");` it contains:

```json
{
 "format": "gxb",
 "version": 2,
 "functions": {
  "<main>": {
   "params": [],
   "code": [
    ["PUSH", "Hello, Gexo!"],
    ["PRINTLN", null],
    ["HALT", null]
   ]
  }
 }
}
```

(The real file spreads each instruction over several lines. The content is the same.)

| Field | Meaning |
|---|---|
| `format` | always `"gxb"`. Anything else is rejected. |
| `version` | the bytecode version, currently `1`. A different number is rejected. |
| `functions` | maps each function name to its `params` and its `code`. |
| `code` | a list of `[instruction, argument]` pairs. The argument is `null` when unused. |

`gexo run file.gxb` loads the file and starts the GVM directly. It skips the lexer, parser, semantic check and code generator, so the type check is not repeated. Only run `.gxb` files that you built yourself or trust.

> [!NOTE]
> The bytecode version will change when instructions change. Rebuild old `.gxb` files from source if the GVM says the version does not match.

## Running a single stage

Every stage file can be run by itself and shows its result for `examples/hello.gx`. See [Command line](cli.md#running-one-stage-alone).

Next: [Roadmap and limits](roadmap-and-limits.md)
