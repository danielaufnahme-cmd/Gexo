# Gexo Bytecode

This document defines the bytecode format used by the Gexo compiler (codegen)
and executed by the Gexo Virtual Machine (GVM). It is the contract between
`compiler/codegen.py` and `gvm/src/main.rs`.

## 1. Basic model

- The GVM is a **stack machine**. Instructions take their inputs from the top of
  the operand stack and push their result back onto it.
- An instruction is a pair: `(OP, arg)`.
  - `OP` is the instruction name (a string).
  - `arg` is at most one argument. Use `None` when there is no argument.
  - Examples: `("PUSH", 5)`, `("ADD", None)`, `("CALL", ("factorial", 1))`.
- A program is a dict mapping function names to function objects, plus a `<main>`
  entry for top-level code:

```python
{
    "<main>":    {"params": [],      "code": [ ... ]},
    "factorial": {"params": ["n"],   "code": [ ... ]},
    "greet":     {"params": ["name"],"code": [ ... ]},
}
```

- `params` is the ordered list of parameter names. `code` is the instruction list.
- Top-level statements compile into `<main>`. `<main>` always ends with `HALT`.

## 2. Instruction table

Stack notation: `[..., a, b]` means `b` is on top. `before -> after`.

### Constants and stack

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `PUSH` | value | `[...] -> [..., value]` | Push a constant value (`int`, `float`, `str`, `bool`, or `None`). |
| `POP` | None | `[..., v] -> [...]` | Discard the top value. Used to drop the result of a non-void call used as a statement. |

### Variables

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `LOAD_LOCAL` | name | `[...] -> [..., value]` | Push the value of local variable `name` from the current frame. |
| `STORE_LOCAL` | name | `[..., v] -> [...]` | Pop `v` and store it in local variable `name` in the current frame. |
| `LOAD_GLOBAL` | name | `[...] -> [..., value]` | Push the value of global variable `name`. |
| `STORE_GLOBAL` | name | `[..., v] -> [...]` | Pop `v` and store it in global variable `name`. |

`name` is a string. Codegen decides local vs global (see 4.8).

### Maths

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `ADD` | None | `[..., a, b] -> [..., a+b]` | Add numbers, or concatenate strings when both operands are strings. |
| `SUB` | None | `[..., a, b] -> [..., a-b]` | Subtract. |
| `MUL` | None | `[..., a, b] -> [..., a*b]` | Multiply. |
| `DIV` | None | `[..., a, b] -> [..., a/b]` | Divide. Integer division when both operands are ints (see 4.3). Runtime error on division by zero. |
| `MOD` | None | `[..., a, b] -> [..., a%b]` | Remainder. Same type/div-zero rules as `DIV`. |
| `NEG` | None | `[..., a] -> [..., -a]` | Numeric negation. |

### Comparison

All compare two values and push a bool.

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `EQ` | None | `[..., a, b] -> [..., a==b]` | Equal. |
| `NE` | None | `[..., a, b] -> [..., a!=b]` | Not equal. |
| `LT` | None | `[..., a, b] -> [..., a<b]` | Less than. |
| `GT` | None | `[..., a, b] -> [..., a>b]` | Greater than. |
| `LE` | None | `[..., a, b] -> [..., a<=b]` | Less or equal. |
| `GE` | None | `[..., a, b] -> [..., a>=b]` | Greater or equal. |

### Logic

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `NOT` | None | `[..., a] -> [..., !a]` | Boolean negation. |

`&&` and `||` are compiled with jumps for short-circuit evaluation (see 4.2),
not as instructions.

### Jumps

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `JUMP` | target | `[...] -> [...]` | Set `ip` to `target` (instruction index in the current function). |
| `JUMP_IF_FALSE` | target | `[..., cond] -> [...]` | Pop `cond`; if it is false, set `ip` to `target`. Otherwise continue. |

`target` is an integer index into the current function's `code` list.

### Functions

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `CALL` | `(name, argc)` | `[..., arg1, ..., argN] -> [..., result?]` | Pop `argc` arguments (last argument on top), create a new frame for `name`, bind arguments to parameters in order, and execute. If the callee returns a value, it is pushed on the caller's stack. If the callee is void, nothing is pushed. |
| `RETURN` | has_value | value form: `[..., v] -> (caller stack) [..., v]`; void form: `[...] -> (caller stack) [...]` | End the current function. `has_value` is `True` or `False`. When `True`, pop the return value and push it onto the caller's stack. When `False`, return nothing. |

### Output

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `PRINT` | None | `[..., v] -> [...]` | Pop `v` and write it to stdout with no trailing newline. |
| `PRINTLN` | None | `[...] -> [...]` or `[..., v] -> [...]` | If `arg` is the sentinel `"NO_VALUE"`? No — see below. |

To keep the one-argument rule simple and explicit:

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `PRINT` | None | `[..., v] -> [...]` | Pop and print without newline. |
| `PRINTLN` | None | `[..., v] -> [...]` | Pop and print with newline. |
| `PRINTLN_EMPTY` | None | `[...] -> [...]` | Print a newline only (for `println();`). |

### Stop

| Name | Arg | Stack | Meaning |
|---|---|---|---|
| `HALT` | None | `[...] -> [...]` | Stop execution. Emitted at the end of `<main>`. |

## 3. Translation examples (AST node → bytecode)

Notation: `IP: (OP, arg)`.

### 3.1 Literal / Identifier

```java
5
```
```
0: (PUSH, 5)
```

```java
1.5
```
```
0: (PUSH, 1.5)
```

```java
"hi"
```
```
0: (PUSH, "hi")
```

```java
true
```
```
0: (PUSH, True)
```

```java
x        // when x is a local
```
```
0: (LOAD_LOCAL, "x")
```

```java
total_runs   // when total_runs is global
```
```
0: (LOAD_GLOBAL, "total_runs")
```

### 3.2 BinaryOp

```java
2 + 3 * 4
```
```
0: (PUSH, 2)
1: (PUSH, 3)
2: (PUSH, 4)
3: (MUL, None)
4: (ADD, None)
```
`*` is evaluated before `+` because the parser already builds the correct AST;
codegen just walks it (left, right, op).

### 3.3 UnaryOp

```java
-x
```
```
0: (LOAD_LOCAL, "x")      (or LOAD_GLOBAL)
1: (NEG, None)
```

```java
!b
```
```
0: (LOAD_LOCAL, "b")
1: (NOT, None)
```

### 3.4 VariableDeclaration

```java
int x = 5;
```
```
0: (PUSH, 5)
1: (STORE_LOCAL, "x")     (or STORE_GLOBAL for top-level/global)
```

```java
int x;          // no initializer -> default
```
```
0: (PUSH, 0)
1: (STORE_LOCAL, "x")
```

Defaults (see 4.1): `int -> 0`, `float -> 0.0`, `string -> ""`, `bool -> False`.

```java
global int total_runs = 0;
```
```
0: (PUSH, 0)
1: (STORE_GLOBAL, "total_runs")
```

### 3.5 Assignment

```java
x = 10;
```
```
0: (PUSH, 10)
1: (STORE_LOCAL, "x")
```

```java
x += 3;
```
```
0: (LOAD_LOCAL, "x")
1: (PUSH, 3)
2: (ADD, None)
3: (STORE_LOCAL, "x")
```

`x -= 3` -> LOAD, PUSH, `SUB`, STORE. `x *= 3` -> `MUL`. `x /= 3` -> `DIV`.
The operator is applied as `(current <op> value)`.

### 3.6 Increment

```java
x++;
```
```
0: (LOAD_LOCAL, "x")
1: (PUSH, 1)
2: (ADD, None)
3: (STORE_LOCAL, "x")
```

```java
x--;
```
```
0: (LOAD_LOCAL, "x")
1: (PUSH, 1)
2: (SUB, None)
3: (STORE_LOCAL, "x")
```

### 3.7 Print

```java
print(x);
```
```
0: (LOAD_LOCAL, "x")
1: (PRINT, None)
```

```java
println(x);
```
```
0: (LOAD_LOCAL, "x")
1: (PRINTLN, None)
```

```java
println();
```
```
0: (PRINTLN_EMPTY, None)
```

### 3.8 If / else if / else

```java
if (a > 0) {
    println(a);
}
```
```
0: (LOAD_LOCAL, "a")
1: (PUSH, 0)
2: (GT, None)
3: (JUMP_IF_FALSE, 7)      <- jumps past the body
4: (LOAD_LOCAL, "a")
5: (PRINTLN, None)
6: ... (next statement)     <- target 7 lands here
```
(target 7 is the index of the next instruction after the body; patch after emitting body)

```java
if (a > 0) {
    println(a);
} else {
    println(0);
}
```
```
0: (LOAD_LOCAL, "a")
1: (PUSH, 0)
2: (GT, None)
3: (JUMP_IF_FALSE, 7)      <- to else body
4: (LOAD_LOCAL, "a")
5: (PRINTLN, None)
6: (JUMP, 9)               <- skip else body
7: (PUSH, 0)               <- else body starts
8: (PRINTLN, None)
9: ... (next)
```

```java
if (a < 0) {
    println("neg");
} else if (a == 0) {
    println("zero");
} else {
    println("pos");
}
```
`else if` is represented as an `else` body containing a nested `If` (which is
how the parser already represents it), so it compiles naturally by the same rules:

```
0:  (LOAD_LOCAL, "a")
1:  (PUSH, 0)
2:  (LT, None)
3:  (JUMP_IF_FALSE, 7)
4:  (PUSH, "neg")
5:  (PRINTLN, None)
6:  (JUMP, 17)             <- skip rest
7:  (LOAD_LOCAL, "a")      <- else-if condition
8:  (PUSH, 0)
9:  (EQ, None)
10: (JUMP_IF_FALSE, 14)
11: (PUSH, "zero")
12: (PRINTLN, None)
13: (JUMP, 17)
14: (PUSH, "pos")          <- else body
15: (PRINTLN, None)
16: ...                    (no jump needed, falls through)
17: (next)
```

### 3.9 While

```java
while (n > 0) {
    n--;
}
```
```
0: (LOAD_LOCAL, "n")       <- condition_start
1: (PUSH, 0)
2: (GT, None)
3: (JUMP_IF_FALSE, 9)      <- exit loop
4: (LOAD_LOCAL, "n")       <- body
5: (PUSH, 1)
6: (SUB, None)
7: (STORE_LOCAL, "n")
8: (JUMP, 0)               <- back to condition
9: ... (next)
```

### 3.10 For

```java
for (int i = 0; i < 3; i++) {
    println(i);
}
```
Desugar shape: init, then loop (condition -> body -> update -> jump back).

```
0:  (PUSH, 0)              <- init: int i = 0
1:  (STORE_LOCAL, "i")
2:  (LOAD_LOCAL, "i")      <- condition_start
3:  (PUSH, 3)
4:  (LT, None)
5:  (JUMP_IF_FALSE, 13)    <- exit
6:  (LOAD_LOCAL, "i")      <- body
7:  (PRINTLN, None)
8:  (LOAD_LOCAL, "i")      <- update: i++
9:  (PUSH, 1)
10: (ADD, None)
11: (STORE_LOCAL, "i")
12: (JUMP, 2)              <- back to condition
13: ... (next)
```

The `for` init variable (`i`) is scoped to the loop (codegen pushes a scope, like
semantic does).

### 3.11 FunctionDef

```java
int add(int a, int b) {
    return a + b;
}
```
Becomes a function entry (not emitted into `<main>`):

```python
"add": {
  "params": ["a", "b"],
  "code": [
    (LOAD_LOCAL, "a"),    # 0
    (LOAD_LOCAL, "b"),    # 1
    (ADD, None),          # 2
    (RETURN, True),       # 3
  ]
}
```

Parameters are bound to locals by `CALL` (see 4.6). No extra STORE instructions
are emitted for parameters.

```java
void greet(string name) {
    println(name);
}
```
```python
"greet": {
  "params": ["name"],
  "code": [
    (LOAD_LOCAL, "name"),   # 0
    (PRINTLN, None),        # 1
    (RETURN, False),        # 2  <- implicit return added by codegen
  ]
}
```

### 3.12 FunctionCall

As an expression:

```java
int x = add(2, 3);
```
```
0: (PUSH, 2)
1: (PUSH, 3)
2: (CALL, ("add", 2))
3: (STORE_LOCAL, "x")
```

Arguments are evaluated left-to-right and pushed in order; `CALL` pops them
right-to-left, so it must reverse to bind correctly (see 4.6).

As a statement (non-void result discarded):

```java
add(2, 3);
```
```
0: (PUSH, 2)
1: (PUSH, 3)
2: (CALL, ("add", 2))
3: (POP, None)             <- discard unused return value
```

As a statement (void, nothing to discard):

```java
greet("hi");
```
```
0: (PUSH, "hi")
1: (CALL, ("greet", 1))    <- no POP, void returns nothing
```

### 3.13 Return

```java
return 5;
```
```
0: (PUSH, 5)
1: (RETURN, True)
```

```java
return;
```
```
0: (RETURN, False)
```

Implicit return at end of a void function (or end of `<main>`): codegen emits
`(RETURN, False)` for void functions and `(HALT, None)` for `<main>`.

## 4. Decisions

### 4.1 Default values for uninitialized declarations

`int x;` declares `x` with a default value:
- `INT_TYPE` -> `0`
- `FLOAT_TYPE` -> `0.0`
- `STRING_TYPE` -> `""`
- `BOOL_TYPE` -> `False`

Codegen emits a `PUSH` of the default followed by `STORE_*`.

### 4.2 Short-circuit `&&` / `||`

`&&` and `||` must NOT evaluate the right side when the result is already known.

`a && b`:
```
<code for a>
JUMP_IF_FALSE, end_false
<code for b>
JUMP, end
end_false:
PUSH False
end:
```

Stack result: the value of `b` when `a` is true, else `False`.

`a || b`:
```
<code for a>
JUMP_IF_FALSE, eval_b
PUSH True
JUMP, end
eval_b:
<code for b>
end:
```

Stack result: `True` when `a` is true, else the value of `b`.

(Concrete targets are filled by backpatching. The structure above is the rule.)

### 4.3 Division and modulo

- If **both** operands are `int` (Python `int`, not bool): use integer division
  that rounds **toward zero**, like Java.
  - `7 / 2 = 3`, `-7 / 2 = -3`, `7 / -2 = -3`, `-7 / -2 = 3`.
  - Implement as: `abs(a) // abs(b)` then apply sign, or `int(a / b)` in Python.
- If either operand is a float: use float division (`3.0` / `2.0` = `1.5`).
- Modulo follows the same sign rule as division (remainder has the sign of the
  dividend, toward-zero): `-7 % 2 = -1`, `7 % -2 = 1`.
  - Implement as `a - int(a / b) * b` for ints to keep toward-zero semantics.
- Division or modulo by zero is a **runtime error** (see 4.4).

### 4.4 Division by zero

The GVM raises `GVMError("Division by zero")`. The CLI catches `GVMError` and
prints `Runtime error: Division by zero` (matching the style of other errors).

(Instruction-level line numbers are a future improvement; not required for alpha.)

### 4.5 Printing format

- `bool`: print `true` / `false` (lowercase), not Python's `True`/`False`.
- `int`: print the decimal value (`5`).
- `float`: print Python's default float string for now (`1.5`, `3.0` prints as
  `3.0` in Gexo examples we control; use `str()` on the Python float but
  normalize so whole-number floats keep a `.0` is acceptable — simplest rule:
  use `str(value)` and if it looks like an int-like float from a float literal
  context, Python already gives `3.5`; for `3.0` Python gives `3.0`. Accept
  Python `str(float)` output).
- `string`: print the string contents as-is.
- `print` writes with no trailing newline; `println` appends a newline.
- `println()` with no argument prints just a newline.

### 4.6 CALL argument order

- Codegen evaluates arguments left-to-right, emitting each argument's code then
  leaving its value on the stack. For `f(a, b, c)` the stack ends as
  `[..., a, b, c]` (`c` on top).
- `CALL ("f", 3)` pops 3 values. Since the stack is LIFO, it pops `c`, then
  `b`, then `a`, then **reverses** them to bind `a->param1, b->param2, c->param3`.
- The callee's frame locals are initialized with its parameter names bound to
  those values.

### 4.7 Void functions and return

- A `void` function returns with `(RETURN, False)`, which pushes nothing.
- If control reaches the end of a void function body without an explicit
  `return;`, codegen emits an implicit `(RETURN, False)`.
- A non-void function's explicit `return value;` emits the value then
  `(RETURN, True)`.
- `<main>` ends with `(HALT, None)` (not RETURN).

### 4.8 Local vs global resolution

- Codegen tracks scopes the same way semantic does:
  - a scope stack of local name sets, plus a set of known globals.
  - entering a function pushes a scope containing its parameter names.
  - a `VariableDeclaration` with `is_global` or at top level (no function scope)
    names a global; otherwise a local in the current scope.
  - `for` init declares a name in a loop scope (pushed/popped around the loop).
- When emitting a name reference/assignment:
  - if the name is found in any local scope (innermost wins) -> `LOAD_LOCAL` /
    `STORE_LOCAL`.
  - else -> `LOAD_GLOBAL` / `STORE_GLOBAL`.
- This matches the resolver behavior of the semantic analyzer.
- Every global exists from the start of the program with its default value
  (`0`, `0.0`, `""`, `false`), even one declared inside a function that has not
  run yet. The `= value` part runs when the declaration is reached. Example:
  `void setup() { global int bonus = 5; } println(bonus); setup(); println(bonus);`
  prints `0` then `5`.
- A block cannot redeclare a name already declared in an outer block of the same
  function; a local may share a name with a global.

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
factorial(params=["n"]):
  0: (LOAD_LOCAL, "n")
  1: (PUSH, 1)
  2: (LE, None)
  3: (JUMP_IF_FALSE, 7)
  4: (PUSH, 1)
  5: (RETURN, True)
  6: (JUMP, 14)                  # skip else
  7: (LOAD_LOCAL, "n")           # else body
  8: (LOAD_LOCAL, "n")
  9: (PUSH, 1)
 10: (SUB, None)
 11: (CALL, ("factorial", 1))
 12: (MUL, None)
 13: (RETURN, True)
 14: (RETURN, False)              # implicit end-of-function safety (unreachable here)
```

Note: instruction 6 is harmless/unreachable because both branches return; codegen
may or may not emit it depending on structure. Either is acceptable as long as
behavior is correct. The important parts are the condition, both returns, and the
recursive CALL.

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

Bytecode (one valid lowering):
```
run_demo(params=["limit"]):
  0:  (PUSH, 0)                  # int sum = 0
  1:  (STORE_LOCAL, "sum")
  2:  (PUSH, 1)                  # for init i = 1
  3:  (STORE_LOCAL, "i")
  4:  (LOAD_LOCAL, "i")          # for i condition
  5:  (LOAD_LOCAL, "limit")
  6:  (LE, None)
  7:  (JUMP_IF_FALSE, 47)        # exit outer for
  8:  (PUSH, 1)                  #   for init j = 1
  9:  (STORE_LOCAL, "j")
 10:  (LOAD_LOCAL, "j")          #   for j condition
 11:  (LOAD_LOCAL, "i")
 12:  (LE, None)
 13:  (JUMP_IF_FALSE, 37)        #   exit inner for
 14:  (LOAD_LOCAL, "j")          #     if (is_even(j))
 15:  (CALL, ("is_even", 1))
 16:  (JUMP_IF_FALSE, 24)        #     -> else
 17:  (LOAD_LOCAL, "sum")        #     sum += j
 18:  (LOAD_LOCAL, "j")
 19:  (ADD, None)
 20:  (STORE_LOCAL, "sum")
 21:  (JUMP, 28)                 #     skip else
 24:  (LOAD_LOCAL, "sum")        #     else: sum -= 1  (index shown as 24; contiguous in real emit)
 25:  (PUSH, 1)
 26:  (SUB, None)
 27:  (STORE_LOCAL, "sum")
 28:  (LOAD_LOCAL, "j")          #   j++
 29:  (PUSH, 1)
 30:  (ADD, None)
 31:  (STORE_LOCAL, "j")
 32:  (JUMP, 10)                 #   back to j condition
 37:  (LOAD_GLOBAL, "total_runs")#   total_runs++  (after inner for)
 38:  (PUSH, 1)
 39:  (ADD, None)
 40:  (STORE_GLOBAL, "total_runs")
 41:  (LOAD_LOCAL, "i")          # i++
 42:  (PUSH, 1)
 43:  (ADD, None)
 44:  (STORE_LOCAL, "i")
 45:  (JUMP, 4)                  # back to i condition
 47:  (PUSH, 100)                # int value = 100
 48:  (STORE_LOCAL, "value")
 49:  (LOAD_LOCAL, "value")      # value *= 2
 50:  (PUSH, 2)
 51:  (MUL, None)
 52:  (STORE_LOCAL, "value")
 53:  (LOAD_LOCAL, "value")      # value /= 4
 54:  (PUSH, 4)
 55:  (DIV, None)
 56:  (STORE_LOCAL, "value")
 57:  (LOAD_LOCAL, "value")      # value -= 10
 58:  (PUSH, 10)
 59:  (SUB, None)
 60:  (STORE_LOCAL, "value")
 61:  (PUSH, 3)                  # int countdown = 3
 62:  (STORE_LOCAL, "countdown")
 63:  (LOAD_LOCAL, "countdown")  # while condition: countdown > 0 && active
 64:  (PUSH, 0)
 65:  (GT, None)
 66:  (JUMP_IF_FALSE, 70)        # && short-circuit false -> push False / jump past
 67:  (LOAD_GLOBAL, "active")
 68:  (JUMP, 71)
 70:  (PUSH, False)              # (short-circuit result false)
 71:  (JUMP_IF_FALSE, 84)        # while exit (condition false)
 72:  (LOAD_LOCAL, "countdown")  # countdown--
 73:  (PUSH, 1)
 74:  (SUB, None)
 75:  (STORE_LOCAL, "countdown")
 76:  (LOAD_GLOBAL, "total_runs")# total_runs++
 77:  (PUSH, 1)
 78:  (ADD, None)
 79:  (STORE_GLOBAL, "total_runs")
 80:  (JUMP, 63)                 # back to while condition
 84:  (LOAD_GLOBAL, "total_score") # total_score += bonus_rate * sum
 85:  (LOAD_GLOBAL, "bonus_rate")
 86:  (LOAD_LOCAL, "sum")
 87:  (MUL, None)
 88:  (ADD, None)
 89:  (STORE_GLOBAL, "total_score")
 90:  (PUSH, "sum: ")            # print("sum: ")
 91:  (PRINT, None)
 92:  (LOAD_LOCAL, "sum")        # println(sum)
 93:  (PRINTLN, None)
 94:  (PUSH, "value: ")          # print("value: ")
 95:  (PRINT, None)
 96:  (LOAD_LOCAL, "value")      # println(value)
 97:  (PRINTLN, None)
 98:  (RETURN, False)            # implicit void return
```

Notes:
- The indices above show the structure; real codegen emits contiguous indices
  (the gaps at 22-23, 33-36, 46, 69, 81-83 in this hand layout are just shorthand
  in the text — an actual emitter would produce sequential numbers). The
  important property is that every jump target points at the correct instruction.
- `is_even(j)` is a call used as an expression (its bool result stays on the
  stack for `JUMP_IF_FALSE`).
- `total_runs` / `total_score` / `bonus_rate` / `active` are globals;
  `sum`/`i`/`j`/`value`/`countdown`/`limit` are locals.

This matches the step-2 "done when" condition: `factorial` and `run_demo` can be
translated by hand using this table.
