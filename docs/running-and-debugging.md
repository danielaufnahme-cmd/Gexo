# Running and debugging

How to run a Gexo program, and what to do when it doesn't work.

## Running a program

Save your program in a file that ends in `.gx`, then run it from the repository root:

```sh
gexo run average.gx
```

`run` checks the program, compiles it to bytecode and runs it on the GVM in one step.

To compile once and run the result later, use `build`, then `run` the `.gxb` file:

```sh
gexo build average.gx    # writes average.gxb
gexo run average.gxb
```

See [Command line](cli.md) for every command.

## Check first

`check` finds mistakes without running anything. It is the fastest way to see if a program is valid:

```sh
gexo check average.gx
```

```text
Semantic check passed
functions: {}
global variables: {'total': 'INT_TYPE', 'count': 'INT_TYPE'}
```

It also lists every function and global variable with its type. That is useful when you are not sure what type something has.

## Reading an error

Errors look like the ones of Rust and Elm. Each starts with `error:` and the problem, then the place (`file:line:column`), the source line with `^` under the mistake, and often a `note:` and a `help:`:

```text
error: missing `;` at the end of the statement
 --> prog.gx:3:15
  |
3 |     total += i
  |               ^ add `;` here
  |
help: every statement in Gexo ends with `;`
```

There are three kinds. All use the same shape:

| Kind | When | What to look for |
|---|---|---|
| syntax error | the code is not valid Gexo | a missing `;`, `)` or `}` |
| semantic error | the code is valid, but breaks a rule | a typo in a name, a wrong type, a missing `return` |
| runtime error | the program was running | dividing by zero, integer overflow, endless recursion |

Syntax and semantic errors are found before anything runs. All of them are listed in [Errors](reference/errors.md).

### Syntax errors

```java
int total = 0;
for (int i = 1; i <= 4; i++) {
    total += i
}
```

```text
error: missing `;` at the end of the statement
 --> prog.gx:3:15
  |
3 |     total += i
  |               ^ add `;` here
  |
help: every statement in Gexo ends with `;`
```

The caret points right after the last token of the statement, where the `;` belongs. For other mistakes, such as a missing `}` or `)`, the error is reported where the compiler noticed something was wrong, which can be just after the real mistake. Look at the line before it too, and at the `note:` lines, which point at the `(` or `{` that was never closed.

### Semantic errors

```java
int total = 0;
totl = 5;
```

```text
error: cannot find variable `totl` in this scope
 --> prog.gx:2:1
  |
2 | totl = 5;
  | ^^^^ not found
  |
help: did you mean `total`?
```

"Cannot find variable" almost always means a typo, or a variable used outside the block it was declared in. See [Globals and scope](reference/globals-and-scope.md).

### Runtime errors

```java
int count = 0;
println(10 / count);
```

```text
error: division by zero
 --> prog.gx:2:14
  |
2 | println(10 / count);
  |              ^^^^^ this is 0
  |
help: check that `count` is not 0 before dividing
```

A runtime error shows the line and underlines the mistake, like a compile error. Output the program printed before the error is kept. When the error happens inside a function, `note: called from ...` lines list the calls that led there, so you can see which call passed the bad value:

```java
int average(int total, int count) {
    return total / count;
}

println(average(10, 0));
```

```text
error: division by zero
 --> prog.gx:2:20
  |
2 |     return total / count;
  |                    ^^^^^ this is 0
  |
help: check that `count` is not 0 before dividing
note: called from `main` at prog.gx:5:9
```

If the source file is not there any more (for example when you run a `.gxb` file you moved), or when the program is an executable from `gexo build --native`, the error is one line with its place: `Runtime error: division by zero at prog.gx:2:20`.

## Debugging with println

Gexo has no debugger yet. The simplest way to see what your program does is to print values while it runs.

This program should print the average of 1, 2, 3 and 4, which is 2.5:

```java
int total = 0;
int count = 0;

for (int i = 1; i <= 4; i++) {
    total += i;
    count++;
}

println(total / count);
```

```text
2
```

To find out why, print the values inside the loop:

```java
int total = 0;
int count = 0;

for (int i = 1; i <= 4; i++) {
    total += i;
    count++;
    print("i = ");
    print(i);
    print(", total = ");
    println(total);
}

println(total / count);
```

```text
i = 1, total = 1
i = 2, total = 3
i = 3, total = 6
i = 4, total = 10
2
```

The loop is fine: `total` is 10 and `count` is 4. The problem is the last line. Both values are `int`, so `/` is integer division and `10 / 4` is `2`. Multiply by `1.0` to get a `float`:

```java
println(total * 1.0 / count);
```

```text
2.5
```

When you have found the bug, remove the extra `print` lines again.

Tips:

- `print` takes one value, so print a label and a value with two calls: `print("x = "); println(x);`.
- To see where a program stops, print a line before and after the part you suspect: `println("before loop");`.
- Make the program smaller. Delete or comment out (`//`) parts until the problem goes away. The last thing you removed is where to look.

## Looking at the bytecode

If you work on the compiler itself, you can see the bytecode a program compiles to. Build it, then print the `.gxb` file as a readable list:

```sh
gexo build tiny.gx
python -c "import gexo; from compiler.codegen import disassemble; print(disassemble(gexo.load_bytecode('tiny.gxb')))"
```

For this program:

```java
int x = 2 + 3;
println(x);
```

```text
<main>():
  registers: 2 (r0=x)
    0: (LOAD_CONST, (0, 5))
    1: (PRINTLN, 0)
    2: (HALT)
```

The GVM is a register machine: `r0` is the variable `x`. The compiler works out `2 + 3` itself, so `LOAD_CONST 0, 5` just means "r0 = 5". See [Gexo bytecode](language/bytecode.md) for every instruction, and its section 4.10 for what the compiler optimizes.

Each stage of the compiler can also be run on its own to see its output. See [Running one stage alone](cli.md#running-one-stage-alone).

Next: [How it works](how-it-works.md)
