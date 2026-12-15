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
   |  codegen    compiler/codegen.py     (with the optimizer)
   v
bytecode  ---- optional: saved as a .gxb file
   |  GVM        gvm/src/ (Rust): verifier, then machine code (JIT)
   v                              or the interpreter
output
```

`gexo.py` (the `gexo` command) ties the stages together. `check` stops after the semantic stage, `build` stops after code generation and writes the bytecode, and `run` goes all the way. See [Command line](cli.md).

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

Each function gets numbered **registers** (`r0`, `r1`, ...): first its parameters and variables, then temporaries. The code generator also knows every type, so it picks a typed instruction: `ADD_INT` for two ints, `ADD_FLOAT` for floats, `CONCAT` for strings. After generating the code, the **optimizer** (also in `compiler/codegen.py`) improves it without changing what the program does: it computes constant expressions at compile time (constant folding), copies the body of small functions into the places that call them (inlining), and removes code that can never run or whose result is never used (dead code). For the program above it goes further than you might expect: `add(2, 3)` is inlined and folded, so the compiled program just prints 5. The generated code is (shown as `python compiler/codegen.py file.gx` prints it):

```text
add(a, b):
  registers: 3 (r0=a, r1=b)
    0: (ADD_INT, [2, 0, 1])
    1: (RETURN, 2)

<main>():
  registers: 3
    0: (LOAD_CONST, [2, 5])
    1: (PRINTLN, 2)
    2: (HALT)
```

`add` is still there, because other code (or a `.gxb` file) could call it. Without the optimizer, `<main>` would load 2 and 3 into registers, `CALL add` and print the result. The compiler can also skip the optimizer (`CodeGenerator(optimize=False)`, used by tests that check the plain translation).

## 5. The GVM

The Gexo Virtual Machine (GVM) runs bytecode. It is a **register machine** with call frames, like Lua's: an instruction reads and writes numbered registers directly. `LOAD_CONST` puts a value into a register and `PRINTLN` prints one. When a call is not inlined, `CALL add` makes the argument registers the first registers of `add`, so they already are its parameters `a` and `b`. `ADD_INT` adds two registers into a third and `RETURN` hands the result back into a register of the caller.

The GVM raises the `Runtime error`s: division by zero, integer overflow and call depth above 1000. The compiler gives each function a line table (which source line and column every instruction that can fail came from), so the error says where it happened, in every engine:

```text
error: division by zero
 --> prog.gx:2:20
  |
2 |     return total / count;
  |                    ^^^^^ this is 0
  |
help: check that `count` is not 0 before dividing
note: called from `main` at prog.gx:7:9
```

`gexo run` gets the error from the GVM as one JSON line and shows it like a compile error. Run without `gexo` (a `.gxb` file, or an executable from `gexo build --native`), the GVM prints one line: `Runtime error: division by zero at prog.gx:2:20`.

The GVM is also a library (`gvm/src/lib.rs`): `gvm::run_bytecode(json, &mut out)` runs a program with the interpreter and returns a runtime error with its place, without touching files or the process. Built with `--no-default-features` it compiles to WebAssembly (`wasm32-unknown-unknown`).

The compiler is written in Python, the GVM in Rust. `gexo run file.gx` compiles in Python and hands the bytecode to the GVM program `gvm`. Before running, the GVM turns every name into a number (calls point straight at the function), checks every register and jump, and proves that every typed instruction gets the right type. Then its main loop needs no name lookups, no bounds checks and no type checks.

Why it is fast:

- **Registers instead of a stack.** `x = x + 1` is one instruction (`ADD_INT_K [x, x, 1]`) instead of four pushes and pops.
- **Typed instructions.** `ADD_INT` only adds two ints; the GVM never has to find out what kind of `+` it is.
- **Combined instructions** for common pairs: compare-and-jump (`if (i < 10)`), count-and-jump at the end of a `for` loop, maths with a constant (`x * 2`, `s += "ab"`).
- **No copying on calls.** Arguments are computed straight into the registers the called function uses as its parameters.
- **Strings grow in place.** `s += "x"` adds to the end of `s` when nothing else uses that string.

Timing of the interpreter (`GVM_MODE=interp taskset -c 22 python gvm/bench/run.py --mode interp --python`, AMD Ryzen 9 7900X, one pinned core, best of 7 runs; the two older columns were measured when those versions were current):

| Benchmark (`gvm/bench/`) | First Rust GVM (stack) | Register GVM, tagged values | Interpreter now | Python 3.14 |
|---|---|---|---|---|
| `fib`: `fib(32)`, 7 million calls | 0.26 s | 0.073 s | 0.052 s | 0.168 s |
| `loops`: 50 million loop rounds with `%` and `+` | 2.44 s | 0.31 s | 0.194 s | 2.121 s |
| `floats`: 10 million rounds of float maths | 1.32 s | 0.21 s | 0.083 s | 1.016 s |
| `strings`: 10 million `s += "ab"` | 0.49 s | 0.065 s | 0.066 s | 0.201 s |
| `calls`: 10 million small calls | 0.72 s | 0.12 s | 0.038 s | 0.386 s |
| `globals`: 20 million rounds in top-level code | 1.30 s | 0.19 s | 0.119 s | 1.555 s |

"Now": registers are untagged 8-byte words in the fast loop, calls save less, and the compiler folds constants and inlines small functions (`calls` has no calls left at all). So the interpreter is now 5 to 19 times faster than the first Rust GVM, 3 to 13 times faster than the same program written in Python, and a few hundred times faster than the very first GVM, which was written in Python.

Numbers and booleans live in the registers. Strings are reference counted: a string is freed as soon as nothing uses it. Arrays and objects live on a heap and are freed by a garbage collector (below).

### Arrays and the garbage collector

An array register holds a reference to an array; copying the register shares the array. All engines use the same kind of collector: a tracing **mark and sweep** collector, chosen over reference counting because objects make cycles (a node that points back at its list), which reference counting never frees. The collector does not move arrays.

- **When.** Only at the start of an instruction that makes or grows an array (`ARR_NEW`, `ARR_LIT`, `ARR_PUSH`), and only once the arrays made since the last collection add up to more than the live arrays after it (at least 4 MB). So the memory in use stays within about twice what the program really keeps, and a loop that makes a throw-away array every round does not grow.
- **Roots** (where the collector starts looking) differ per engine:
  - The checked interpreter keeps arrays as handles (indexes into a table of arrays) inside tagged values; the roots are all registers of all running functions.
  - The fast interpreter has untagged registers. The verifier knows which registers can ever hold an array in each function; those registers of every running function's window are the roots. A register that holds an int now but an array at another point is scanned too: a number that happens to be a valid handle only keeps an array alive a little longer (a *conservative* root), and anything else is ignored.
  - Compiled code (the JIT and native executables) uses a **shadow stack**. A function whose registers can hold arrays reserves a small frame on the machine stack (a link to the caller's frame and one slot per array register) and links it in on entry and out on return. Every time the machine code writes an array register, it also stores the pointer into the register's slot. The globals' array slots are roots too. The collector walks the frames from the innermost one, so it sees every array that a running function may still use, without scanning the machine stack.
- **Marking** follows arrays inside arrays, and the object and array fields of objects, with an explicit work list (no recursion), so deep nesting cannot overflow the stack. Sweeping frees every unmarked array and object; the strings in a `string[]` or in an object's `string` fields are released with it.
- **Objects** are heap values like arrays: one 8-byte slot per field, plus a pointer to (or, in the interpreters, the index of) the object's class. `null` is one shared value that is never freed (slot 0 in the interpreters, a static object in compiled code). Reading or writing a field in machine code is inline: one compare of the object's class pointer with the expected class (which also catches `null`), then a load or store. Only `new` and printing call the runtime. A method is a function whose first parameter is the object.
- **Elements** are 8-byte words (ints, floats, bools, references); a `string[]` holds string references. Reading or writing an element in machine code is inline: a check of the element type, an unsigned bounds check (so a negative index fails too) and a load or store. Only allocation, `push`, `pop` and printing call the runtime.

`GVM_GC_STATS=1 gvm prog.gxb` prints the number of collections and the most bytes of arrays and objects alive at once to stderr.

### Machine code (JIT)

By default the GVM does not interpret a program at all. Once it has proven every register's type, it translates the bytecode into machine code with [Cranelift](https://cranelift.dev) (the code generator of Wasmtime) and runs that:

- One native function per Gexo function, called with the machine's normal calling convention. Registers become CPU registers where possible, not slots in memory.
- Every typed instruction becomes a few machine instructions. `ADD_INT` is an add plus a jump on overflow, `x % 7` a multiply and a shift.
- Integer overflow, division by zero and the 1000-call depth limit are still checked, with exactly the same messages and places. A runtime error prints everything the program printed so far, then the error.
- Printing, strings and errors live in a small runtime library (`gvm/runtime/`) that the machine code calls. The interpreter prints floats with the same code, so all engines print the same.

Compiling takes about half a millisecond for these programs, so there is no warm-up: the whole program is compiled before it starts. If a program cannot be compiled (only hand-written `.gxb` files whose types cannot be proven), the GVM runs it in its interpreter, without a message. `GVM_MODE` picks an engine by hand; see [Command line](cli.md#run).

`gexo build --native file.gx` uses the same translation, writes the machine code to an object file and links it with the runtime into a standalone executable, using the system's C linker.

Timing, whole process (start-up included), AMD Ryzen 9 7900X, one pinned core (`taskset -c 22`), best of 7 runs. C and Java run the same algorithm, written by hand in those languages:

| Benchmark (`gvm/bench/`) | GVM, machine code (default) | Native executable | GVM interpreter (`GVM_MODE=interp`) | Python 3.14 | C (`gcc -O2`) | Java 17 |
|---|---|---|---|---|---|---|
| `fib`: `fib(32)`, 7 million calls | 0.013 s | 0.012 s | 0.052 s | 0.168 s | 0.003 s | 0.033 s |
| `loops`: 50 million loop rounds | 0.037 s | 0.030 s | 0.194 s | 2.121 s | 0.035 s | 0.064 s |
| `floats`: 10 million rounds of float maths | 0.015 s | 0.014 s | 0.083 s | 1.016 s | 0.013 s | 0.055 s |
| `strings`: 10 million `s += "ab"` | 0.053 s | 0.038 s | 0.066 s | 0.201 s | | |
| `calls`: 10 million small calls | 0.006 s | 0.006 s | 0.038 s | 0.386 s | | |
| `globals`: 20 million rounds in top-level code | 0.020 s | 0.020 s | 0.119 s | 1.555 s | | |
| `arrays`: a sieve to 5 million, 5 million `push`/`pop`, 2 million small arrays | 0.175 s | | 0.270 s | 0.922 s | | |
| `objects`: 20 million method calls on vectors, 20 binary trees of 20000 keys, 6 million objects in cycles | 0.32 s | | 0.90 s | 3.2 s | | |

So machine code is 4 to 6 times faster than the interpreter on number-heavy code and 13 to 68 times faster than Python. On loops and float maths it is within about 15% of C. The rest of that gap is the overflow check after each int operation, which C does not do. `fib` is 4 times slower than C because C turns the recursion partly into a loop, but still faster than Java. Strings gain less: most of their time is spent copying bytes and allocating memory, which the runtime does the same way as the interpreter.

The cost is size and build time: with the JIT the `gvm` binary is about 6.5 MB (5.6 MB stripped) instead of 0.6 MB, and a clean `cargo build --release` takes about 55 s instead of 4 s. `cargo build --release --no-default-features` builds the interpreter alone.

Full instruction list, argument formats and translation rules: [Gexo bytecode](language/bytecode.md).

## The .gxb file

`gexo build file.gx` writes `file.gxb`. It is a JSON text file. For `println("Hello, Gexo!");` it contains:

```json
{
 "format": "gxb",
 "version": 7,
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
   "globals": 0,
   "lines": []
  }
 },
 "source": "hello.gx"
}
```

(The real file spreads each instruction over several lines. The content is the same.)

| Field | Meaning |
|---|---|
| `format` | always `"gxb"`. Anything else is rejected. |
| `version` | the bytecode version, currently `5`. A different number is rejected. |
| `functions` | maps each function name to its `params`, `locals` (names of the first registers), number of `registers` and its `code`. `<main>` also says how many `globals` it has. |
| `code` | a list of `[instruction, argument]` pairs. The argument is `null` when unused, a register number, or a list. |
| `lines` | the line table: which source line and column each instruction that can fail came from. It is how runtime errors know their place. |
| `source` | the name of the source file, used in runtime errors. |

`gexo run file.gxb` loads the file and starts the GVM directly. It skips the lexer, parser, semantic check and code generator. The GVM still runs its load-time verifier (registers, jumps and types are checked before anything runs), but only run `.gxb` files that you built yourself or trust.

> [!NOTE]
> The bytecode version will change when instructions change. Rebuild old `.gxb` files from source if the GVM says the version does not match.

## Running a single stage

Every stage file can be run by itself and shows its result for `examples/hello.gx`. See [Command line](cli.md#running-one-stage-alone).

Next: [Roadmap and limits](roadmap-and-limits.md)
