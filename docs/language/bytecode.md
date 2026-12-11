# Gexo Bytecode

This document defines the bytecode format used by the Gexo compiler (codegen)
and executed by the Gexo Virtual Machine (GVM). It is the contract between
`compiler/codegen.py` and `gvm/src/main.rs`. This is **bytecode version 4**.

## 1. Basic model

- The GVM is a **register machine** (like Lua's VM). Every function has a
  fixed number of numbered registers: `r0`, `r1`, `r2`, ... An instruction
  names the registers it reads and writes, so `x = y + z` is one instruction,
  `ADD_INT [x, y, z]`. There is no operand stack.
- Registers are numbered in this order:
  1. the parameters (`r0` is the first parameter),
  2. the local variables, one register per name,
  3. temporaries for the parts of an expression.
- In `<main>` the first registers are the **global variables**. Functions read
  and write globals with `GET_GLOBAL` / `SET_GLOBAL`.
- Instructions are **typed**. The compiler knows the type of every expression
  (Gexo is statically typed), so it picks `ADD_INT`, `ADD_FLOAT` or `CONCAT`
  for `+`. The GVM never has to work out which kind of `+` it is.
- An instruction is a pair: `[OP, arg]`.
  - `OP` is the instruction name (a string).
  - `arg` is `null`, one value, or a list. Registers are plain numbers.
  - Examples: `["ADD_INT", [3, 0, 1]]`, `["PRINTLN", 2]`, `["HALT", null]`.
- A `.gxb` file is JSON:

```json
{
  "format": "gxb",
  "version": 4,
  "functions": {
    "<main>":    {"params": [], "locals": ["x"], "globals": 1, "registers": 2, "code": [...]},
    "factorial": {"params": ["n"], "locals": ["n"], "registers": 2, "code": [...]}
  }
}
```

- `params`: the parameter names, in order.
- `locals`: the names of the first registers (parameters first). Only used for
  error messages and the disassembler.
- `registers`: how many registers the function needs. Every register number in
  `code` must be smaller.
- `globals` (only in `<main>`): how many globals there are. They are the first
  `globals` names in `<main>`'s `locals`.
- `code`: the instruction list. Jump targets are indexes into it.
- Top-level statements compile into `<main>`. `<main>` always ends with `HALT`.
- A file with another `version` is refused: `'x.gxb' has bytecode version 3,
  but this GVM runs version 4; build it again`.

Look at the bytecode of a program with:

```sh
gexo build tiny.gx
python -c "import gexo; from compiler.codegen import disassemble; print(disassemble(gexo.load_bytecode('tiny.gxb')))"
```

or `python compiler/codegen.py file.gx`.

## 2. Instruction table

Notation: `d` is the register written, `a`, `b`, `s` registers read, `k` a
constant written into the instruction, `t` a jump target.

### Moving values

| Name | Arg | Meaning |
|---|---|---|
| `MOVE` | `[d, s]` | `d = s` |
| `LOAD_CONST` | `[d, value]` | `d = value` (an int, float, string, bool or `null`) |
| `GET_GLOBAL` | `[d, name]` | `d = global name`. Error `Undefined global variable` if it has no value. |
| `SET_GLOBAL` | `[name, s]` | `global name = s` |

### Int maths

All int results are checked: a result outside the 64-bit range stops the
program with `Integer overflow (the number is too big for an int)`.

| Name | Arg | Meaning |
|---|---|---|
| `ADD_INT`, `SUB_INT`, `MUL_INT` | `[d, a, b]` | `d = a + b`, `a - b`, `a * b` |
| `DIV_INT`, `MOD_INT` | `[d, a, b]` | `d = a / b`, `a % b`, rounding toward zero (see 4.3). `Division by zero` if `b` is 0. |
| `ADD_INT_K`, `SUB_INT_K`, `MUL_INT_K`, `DIV_INT_K`, `MOD_INT_K` | `[d, a, k]` | The same with a constant right side: `x + 1` is `ADD_INT_K [x, x, 1]`. |
| `NEG_INT` | `[d, s]` | `d = -s` |

### Float maths

| Name | Arg | Meaning |
|---|---|---|
| `ADD_FLOAT`, `SUB_FLOAT`, `MUL_FLOAT`, `DIV_FLOAT`, `MOD_FLOAT` | `[d, a, b]` | Float maths. `DIV_FLOAT` and `MOD_FLOAT` stop with `Division by zero` if `b` is 0.0. `MOD_FLOAT` takes the sign of `b` (see 4.3). |
| `ADD_FLOAT_K`, `SUB_FLOAT_K`, `MUL_FLOAT_K`, `DIV_FLOAT_K` | `[d, a, k]` | The same with a constant right side. |
| `RSUB_FLOAT_K`, `RDIV_FLOAT_K` | `[d, a, k]` | Constant on the left: `d = k - a`, `d = k / a`. |
| `NEG_FLOAT` | `[d, s]` | `d = -s` |
| `INT_TO_FLOAT` | `[d, s]` | `d = s` as a float. Used where an int meets a float: `i * 2.5`. |

### Strings

| Name | Arg | Meaning |
|---|---|---|
| `CONCAT` | `[d, a, b]` | `d = a + b` |
| `CONCAT_K` | `[d, a, "text"]` | `d = a + "text"` |

When `d` and `a` are the same register (`s += "x"`), the GVM adds to the end of
the string in place if nothing else uses that string. That makes building a
string in a loop fast.

### Comparison and logic

All of these write a bool into `d`. There is no `GT` or `GE`: `a > b` is
compiled as `b < a`, and `a >= b` as `b <= a`.

| Name | Arg | Meaning |
|---|---|---|
| `LT_INT`, `LE_INT`, `EQ_INT`, `NE_INT` | `[d, a, b]` | Compare two ints. |
| `LT_FLOAT`, `LE_FLOAT`, `EQ_FLOAT`, `NE_FLOAT` | `[d, a, b]` | Compare two floats. Any comparison with `nan` is false (`!=` is true). |
| `EQ`, `NE` | `[d, a, b]` | Compare two strings or two bools. |
| `NOT` | `[d, s]` | `d = !s` |

`&&` and `||` are compiled with jumps, not instructions (see 4.2).

### Jumps

| Name | Arg | Meaning |
|---|---|---|
| `JUMP` | `t` | Go to instruction `t`. |
| `JUMP_IF_TRUE`, `JUMP_IF_FALSE` | `[a, t]` | Go to `t` if the bool `a` is true / false. |
| `JUMP_IF_LT_INT`, `JUMP_IF_LE_INT`, `JUMP_IF_EQ_INT`, `JUMP_IF_NE_INT` | `[a, b, t]` | Compare two ints and jump if it is true. `if (x < y)` needs no bool register. |
| `JUMP_IF_LT_INT_K`, `JUMP_IF_LE_INT_K`, `JUMP_IF_GT_INT_K`, `JUMP_IF_GE_INT_K`, `JUMP_IF_EQ_INT_K`, `JUMP_IF_NE_INT_K` | `[a, k, t]` | Compare an int with a constant and jump if it is true. |
| `INC_JUMP_IF_LT_INT_K`, `INC_JUMP_IF_LE_INT_K` | `[a, k, t]` | `a += 1`, then jump if `a < k` (or `a <= k`). The end of `for (...; i < 10; i++)`. |
| `DEC_JUMP_IF_GT_INT_K`, `DEC_JUMP_IF_GE_INT_K` | `[a, k, t]` | `a -= 1`, then jump if `a > k` (or `a >= k`). |
| `INC_JUMP_IF_LT_INT`, `INC_JUMP_IF_LE_INT`, `DEC_JUMP_IF_GT_INT`, `DEC_JUMP_IF_GE_INT` | `[a, b, t]` | The same with a register as the limit: `i < n`. |

`t` may be the length of the code list (the end). The GVM refuses anything
further: `Invalid jump target`.

### Functions

| Name | Arg | Meaning |
|---|---|---|
| `CALL` | `[name, first, argc, d]` | Call `name`. Its `argc` arguments are already in registers `first`, `first+1`, ... Those registers become the called function's `r0`, `r1`, ... (no copying). The result goes into `d`; `d` is `null` to throw it away or for a `void` function. |
| `RETURN` | `s` or `null` | End the function and hand `s` to the caller. `null`: return nothing (`void`). |

A call more than 1000 frames deep stops with `Maximum call depth exceeded`.

### Output and stop

| Name | Arg | Meaning |
|---|---|---|
| `PRINT` | `s` | Print `s` with no newline. |
| `PRINTLN` | `s` | Print `s` and a newline. |
| `PRINTLN_EMPTY` | `null` | Print a newline (for `println();`). |
| `HALT` | `null` | Stop. Emitted at the end of `<main>`. |
| `ERROR` | `"message"` | Stop with `Runtime error: message`. Used for an int literal that is too big: `int x = 9223372036854775808;`. |

## 3. Translation examples (AST node → bytecode)

These are real output of the compiler, shown as the disassembler prints them:
`index: (OP, arg)`. The `registers:` line names the variable registers.

### 3.1 Literal / Identifier

A local variable is used where it is, with no instruction. A constant is
loaded into a temporary register only when it is needed as a value.

```java
void f(int a) { int y = a; println(y); println(5); println("hi"); }
```
```
f(a):
  registers: 3 (r0=a, r1=y)
    0: (MOVE, [1, 0])            # y = a
    1: (PRINTLN, 1)              # println(y)
    2: (LOAD_CONST, [2, 5])      # temporary r2 = 5
    3: (PRINTLN, 2)
    4: (LOAD_CONST, [2, 'hi'])   # r2 is free again, reused
    5: (PRINTLN, 2)
    6: (RETURN)
```

A global, inside a function:
```
    0: (GET_GLOBAL, [0, 'x'])
    1: (PRINTLN, 0)
```

### 3.2 BinaryOp

```java
void f(int a, int b, float c) { int s = a + b * 2; float t = c - a; bool g = a > b; }
```
```
f(a, b, c):
  registers: 7 (r0=a, r1=b, r2=c, r3=s, r4=t, r5=g)
    0: (MUL_INT_K, [6, 1, 2])    # r6 = b * 2
    1: (ADD_INT, [3, 0, 6])      # s = a + r6
    2: (INT_TO_FLOAT, [6, 0])    # r6 = a as a float
    3: (SUB_FLOAT, [4, 2, 6])    # t = c - r6
    4: (LT_INT, [5, 1, 0])       # g = b < a
    5: (RETURN)
```

The result goes straight into the variable: no temporary, no store.

### 3.3 UnaryOp

```java
void f(int a, float c) { int n = -a; float m = -c; bool z = !(a < 3); }
```
```
    0: (NEG_INT, [2, 0])
    1: (NEG_FLOAT, [3, 1])
    2: (LOAD_CONST, [5, 3])
    3: (LT_INT, [5, 0, 5])
    4: (NOT, [4, 5])
```

`-5` and `-2.5` written in the source are constants, not `NEG`.

### 3.4 VariableDeclaration

```java
void f(int a) { int y; float z = 2.5; global int g = a; }
```
```
    0: (LOAD_CONST, [1, 0])      # int y;  gets the default 0
    1: (LOAD_CONST, [2, 2.5])
    2: (SET_GLOBAL, ['g', 0])
```

### 3.5 Assignment and compound assignment

`x op= e` is compiled as `x = x op e`.

```java
void f(int a) { a = a + 1; a += 5; a *= a; }
```
```
    0: (ADD_INT_K, [0, 0, 1])
    1: (ADD_INT_K, [0, 0, 5])
    2: (MUL_INT, [0, 0, 0])
```

### 3.6 Increment

`x++` is `x = x + 1`, `x--` is `x = x - 1`. For a float, the `1` is `1.0`.

```
    0: (SUB_INT_K, [0, 0, 1])      # int a; a--;
    0: (ADD_FLOAT_K, [0, 0, 1.0])  # float a; a++;
```

### 3.7 Print

```
    0: (PRINT, 2)          # print(value in r2)
    0: (PRINTLN, 2)        # println(value in r2)
    0: (PRINTLN_EMPTY)     # println();
```

### 3.8 If / else if / else

The condition jumps to the `else` part when it is false. An int comparison is
one compare-and-jump instruction (`x > 0` is false when `x <= 0`).

```java
void f(int x) { if (x > 0) { println("pos"); } else if (x == 0) { println("zero"); } else { println("neg"); } }
```
```
f(x):
  registers: 2 (r0=x)
    0: (JUMP_IF_LE_INT_K, [0, 0, 4])   # not x > 0: go to else
    1: (LOAD_CONST, [1, 'pos'])
    2: (PRINTLN, 1)
    3: (JUMP, 10)
    4: (JUMP_IF_NE_INT_K, [0, 0, 8])   # not x == 0: go to the last else
    5: (LOAD_CONST, [1, 'zero'])
    6: (PRINTLN, 1)
    7: (JUMP, 10)
    8: (LOAD_CONST, [1, 'neg'])
    9: (PRINTLN, 1)
   10: (RETURN)
```

### 3.9 While

The test is at the bottom, so each round of the loop runs only one jump.

```java
void f(int n) { while (n > 0 && n != 5) { n -= 2; } }
```
```
f(n):
  registers: 1 (r0=n)
    0: (JUMP, 2)                       # go to the test first
    1: (SUB_INT_K, [0, 0, 2])          # body
    2: (JUMP_IF_LE_INT_K, [0, 0, 4])   # n > 0 is false: leave
    3: (JUMP_IF_NE_INT_K, [0, 5, 1])   # n != 5 is true: back to the body
    4: (RETURN)
```

### 3.10 For

A counting loop (`i++` or `i--` tested against a constant or a variable) ends
with one instruction that counts and jumps. Other loops are like `while`.

```java
void f(int n) {
    for (int i = 0; i < n; i++) { println(i); }
    for (int j = 0; j < 10; j += 3) { println(j); }
}
```
```
f(n):
  registers: 3 (r0=n, r1=i, r2=j)
    0: (LOAD_CONST, [1, 0])               # i = 0
    1: (JUMP_IF_LE_INT, [0, 1, 4])        # not i < n (n <= i): skip the loop
    2: (PRINTLN, 1)                       # body
    3: (INC_JUMP_IF_LT_INT, [1, 0, 2])    # i++; if i < n go to the body
    4: (LOAD_CONST, [2, 0])               # j = 0
    5: (JUMP, 8)
    6: (PRINTLN, 2)
    7: (ADD_INT_K, [2, 2, 3])             # j += 3
    8: (JUMP_IF_LT_INT_K, [2, 10, 6])
    9: (RETURN)
```

### 3.11 FunctionDef

A function's parameters are its first registers. A `void` function that can
reach its end gets a `RETURN` with no value there.

### 3.12 FunctionCall

The arguments are computed into the registers just above everything in use.
`CALL` makes them the called function's first registers.

```java
int add(int a, int b) { return a + b; }
void show() { println(add(1, add(2, 3))); add(4, 5); }
```
```
add(a, b):
  registers: 3 (r0=a, r1=b)
    0: (ADD_INT, [2, 0, 1])
    1: (RETURN, 2)

show():
  registers: 4
    0: (LOAD_CONST, [0, 1])              # first argument of the outer add
    1: (LOAD_CONST, [2, 2])              # arguments of the inner add ...
    2: (LOAD_CONST, [3, 3])
    3: (CALL, ['add', 2, 2, 1])          # ... its result is the second outer argument
    4: (CALL, ['add', 0, 2, 0])
    5: (PRINTLN, 0)
    6: (LOAD_CONST, [0, 4])
    7: (LOAD_CONST, [1, 5])
    8: (CALL, ['add', 0, 2, 0])          # result not used
    9: (RETURN)
```

### 3.13 Return

`return x;` is `(RETURN, register of x)`; `return;` is `(RETURN)`.

## 4. Decisions

### 4.1 Default values for uninitialized declarations

`int x;` declares `x` with a default value:
- `INT_TYPE` -> `0`
- `FLOAT_TYPE` -> `0.0`
- `STRING_TYPE` -> `""`
- `BOOL_TYPE` -> `false`

Codegen emits a `LOAD_CONST` of the default.

### 4.2 Short-circuit `&&` / `||`

`&&` and `||` never evaluate the right side when the result is already known.
In an `if`, `while` or `for` test they become jumps only:
`a && b` jumps to the `else` part as soon as one side is false.

As a value (`bool c = a || b;`) the jumps load `true` or `false`:

```
    0: (JUMP_IF_TRUE, [0, 2])     # a is true: result true
    1: (JUMP_IF_FALSE, [1, 4])    # b is false: result false
    2: (LOAD_CONST, [2, True])
    3: (JUMP, 5)
    4: (LOAD_CONST, [2, False])
```

### 4.3 Division and modulo

- Int `/` rounds **toward zero**, like Java: `7 / 2 = 3`, `-7 / 2 = -3`.
- Int `%` has the sign of the left side: `-7 % 2 = -1`, `7 % -2 = 1`.
  The smallest int `% -1` is `0`; the smallest int `/ -1` is an integer overflow.
- If either side is a float, the int side is turned into a float first
  (`INT_TO_FLOAT`) and float maths is used: `3 / 2.0 = 1.5`.
- Float `%` takes the sign of the right side, like Python: `-7.5 % 2.0 = 0.5`.
- Division or modulo by zero is a runtime error (4.4).

### 4.4 Division by zero

The GVM stops with `Runtime error: Division by zero`. A division by a constant
zero (`x / 0`) becomes a failing instruction when the file is loaded, so it
still only fails if the program gets there.

### 4.5 Printing format

- `bool`: `true` / `false`.
- `int`: the decimal value (`5`).
- `float`: like Python: always a decimal point (`3.0`, `0.1`), the shortest
  digits that read back as the same number (`0.30000000000000004`), and an
  exponent for very big or small numbers (`1e+17`, `1e-05`). Also `inf`,
  `-inf`, `nan`.
- `string`: the text as it is.
- `print` writes no newline; `println` adds one; `println()` prints just a newline.

### 4.6 Calls

- Arguments are computed left to right, each straight into its argument
  register.
- The called function starts with its parameters set and all its other
  registers empty.
- A call statement of a non-void function still names a result register; the
  value is just never used.

### 4.7 Void functions and return

- A `void` function returns with `(RETURN)`.
- If control can reach the end of a void function, codegen adds `(RETURN)`.
- `<main>` ends with `(HALT)`.

### 4.8 Local vs global resolution

- Codegen tracks scopes the same way the semantic check does: a scope per
  function (its parameters), per block and per `for` loop.
- A name found in a local scope is that local's register. Otherwise it is a
  global: in `<main>` its register, in a function `GET_GLOBAL` / `SET_GLOBAL`.
- A declaration's own value is computed before the new name exists:
  `int x = x + 1;` inside a function reads the global `x`.
- Every global exists from the start of the program with its default value
  (`0`, `0.0`, `""`, `false`), even one declared inside a function that has not
  run yet. The `= value` part runs when the declaration is reached. Example:
  `void setup() { global int bonus = 5; } println(bonus); setup(); println(bonus);`
  prints `0` then `5`.
- In `<main>`, when a global is the left side of an operator and the right side
  calls a function, the global is copied first: the function could change it,
  and the left side must be read first. `g + f()` reads `g` before `f` runs.
- Two locals with the same name in different blocks share a register.

### 4.9 What the GVM checks when it loads a file

Before running, the GVM checks every instruction: register numbers below
`registers`, jump targets inside the code, `CALL` names an existing function
with the right number of arguments, `GET_GLOBAL`/`SET_GLOBAL` name a global.
A bad instruction becomes one that stops the program with a `Runtime error`
when it is reached (`Invalid register`, `Invalid jump target`,
`Unknown function 'x'`, `Function 'f' expected 1 argument(s), got 2`,
`Unknown instruction: X`).

Then it checks the types (`gvm/src/verify.rs`): it follows every path through
the program and works out which types each register can hold. If every typed
instruction is sure to get its type (always true for code from the compiler),
the GVM runs a main loop without type checks. A hand-written file that might
give `ADD_INT` a string still runs, with checks, and stops with
`Runtime error: Operator 'ADD_INT' cannot be applied to string and int`.

## 5. Worked end-to-end: `factorial` and `run_demo` (from `examples/hello.gx`)

### factorial

Source:
```java
int factorial(int n) {
    if (n <= 1) {
        return 1;
    } else {
        return n * factorial(n - 1);
    }
}
```

Bytecode:
```
factorial(n):
  registers: 2 (r0=n)
    0: (JUMP_IF_GT_INT_K, [0, 1, 4])        # not n <= 1: go to else
    1: (LOAD_CONST, [1, 1])
    2: (RETURN, 1)                          # return 1
    3: (JUMP, 8)                            # (never reached: both parts return)
    4: (SUB_INT_K, [1, 0, 1])               # r1 = n - 1, the argument
    5: (CALL, ['factorial', 1, 1, 1])       # r1 = factorial(r1)
    6: (MUL_INT, [1, 0, 1])                 # r1 = n * r1
    7: (RETURN, 1)
```

### run_demo

Source:
```java
void run_demo(int limit) {
    int sum = 0;

    for (int i = 1; i <= limit; i++) {
        for (int j = 1; j <= i; j++) {
            if (is_even(j)) {
                sum += j;
            } else {
                sum -= 1;
            }
        }
        total_runs++;
    }

    int value = 100;
    value *= 2;
    value /= 4;
    value -= 10;

    int countdown = 3;
    while (countdown > 0 && active) {
        countdown--;
        total_runs++;
    }

    total_score += bonus_rate * sum;

    print("sum: ");
    println(sum);
    print("value: ");
    println(value);
}
```

Bytecode:
```
run_demo(limit):
  registers: 9 (r0=limit, r1=sum, r2=i, r3=j, r4=value, r5=countdown)
    0: (LOAD_CONST, [1, 0])                 # int sum = 0
    1: (LOAD_CONST, [2, 1])                 # i = 1
    2: (JUMP_IF_LT_INT, [0, 2, 16])         # limit < i: skip the loop
    3: (LOAD_CONST, [3, 1])                 # j = 1
    4: (JUMP_IF_LT_INT, [2, 3, 12])         # i < j: skip the inner loop
    5: (MOVE, [6, 3])                       # argument: j
    6: (CALL, ['is_even', 6, 1, 6])
    7: (JUMP_IF_FALSE, [6, 10])
    8: (ADD_INT, [1, 1, 3])                 # sum += j
    9: (JUMP, 11)
   10: (SUB_INT_K, [1, 1, 1])               # sum -= 1
   11: (INC_JUMP_IF_LE_INT, [3, 2, 5])      # j++; if j <= i go to 5
   12: (GET_GLOBAL, [6, 'total_runs'])      # total_runs++
   13: (ADD_INT_K, [6, 6, 1])
   14: (SET_GLOBAL, ['total_runs', 6])
   15: (INC_JUMP_IF_LE_INT, [2, 0, 3])      # i++; if i <= limit go to 3
   16: (LOAD_CONST, [4, 100])               # int value = 100
   17: (MUL_INT_K, [4, 4, 2])
   18: (DIV_INT_K, [4, 4, 4])
   19: (SUB_INT_K, [4, 4, 10])
   20: (LOAD_CONST, [5, 3])                 # int countdown = 3
   21: (JUMP, 26)                           # to the while test
   22: (SUB_INT_K, [5, 5, 1])               # countdown--
   23: (GET_GLOBAL, [6, 'total_runs'])      # total_runs++
   24: (ADD_INT_K, [6, 6, 1])
   25: (SET_GLOBAL, ['total_runs', 6])
   26: (JUMP_IF_LE_INT_K, [5, 0, 29])       # countdown > 0 is false: leave
   27: (GET_GLOBAL, [6, 'active'])
   28: (JUMP_IF_TRUE, [6, 22])              # active: back to the body
   29: (GET_GLOBAL, [6, 'total_score'])     # total_score += bonus_rate * sum
   30: (GET_GLOBAL, [7, 'bonus_rate'])
   31: (INT_TO_FLOAT, [8, 1])
   32: (MUL_FLOAT, [7, 7, 8])
   33: (ADD_FLOAT, [6, 6, 7])
   34: (SET_GLOBAL, ['total_score', 6])
   35: (LOAD_CONST, [6, 'sum: '])
   36: (PRINT, 6)
   37: (PRINTLN, 1)
   38: (LOAD_CONST, [6, 'value: '])
   39: (PRINT, 6)
   40: (PRINTLN, 4)
   41: (RETURN)
```

Notes:
- `total_runs`, `total_score`, `bonus_rate` and `active` are globals, so the
  function uses `GET_GLOBAL` / `SET_GLOBAL`. `sum`, `i`, `j`, `value`,
  `countdown` and `limit` are registers.
- `is_even(j)` is a call used as an expression: its bool result lands in `r6`
  for `JUMP_IF_FALSE`.
- The old stack bytecode (version 3) needed 88 instructions for `run_demo`;
  this needs 42, and each one does more.
