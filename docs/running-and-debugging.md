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

Every error starts with its kind, then the problem, then where it is:

```text
Syntax error: Expected SEMICOLON, but got RBRACE at line 4, column 1
```

There are three kinds:

| Kind | When | What to look for |
|---|---|---|
| `Syntax error` | the code is not valid Gexo | a missing `;`, `)` or `}` |
| `Semantic error` | the code is valid, but breaks a rule | a typo in a name, a wrong type, a missing `return` |
| `Runtime error` | the program was running | dividing by zero, endless recursion |

### Syntax errors

```java
int total = 0;
for (int i = 1; i <= 4; i++) {
    total += i
}
```

```text
Syntax error: Expected SEMICOLON, but got RBRACE at line 4, column 1
```

The error points at line 4, but the mistake is the missing `;` at the end of line 3. A syntax error is reported where the compiler noticed something was wrong, which is often just after the real mistake. Look at the line before it too.

### Semantic errors

```java
int total = 0;
totl = 5;
```

```text
Semantic error: Variable 'totl' does not exist at line 2, column 1
```

"Does not exist" almost always means a typo, or a variable used outside the block it was declared in. See [Globals and scope](reference/globals-and-scope.md).

### Runtime errors

```java
int count = 0;
println(10 / count);
```

```text
Runtime error: Division by zero
```

> [!NOTE]
> Runtime errors do not show a line number yet. Use `println` to find where the program stops (see below).

All error messages are listed in [Errors](reference/errors.md).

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
    0: (LOAD_CONST, (0, 0))
    1: (LOAD_CONST, (1, 2))
    2: (ADD_INT_K, (0, 1, 3))
    3: (PRINTLN, 0)
    4: (HALT)
```

The GVM is a register machine: `r0` is the variable `x`, `r1` is a temporary. The first line sets the global `x` to its default value before the program starts. `ADD_INT_K 0, 1, 3` means "r0 = r1 + 3, as whole numbers". See [Gexo bytecode](language/bytecode.md) for every instruction.

Each stage of the compiler can also be run on its own to see its output. See [Running one stage alone](cli.md#running-one-stage-alone).

Next: [How it works](how-it-works.md)
