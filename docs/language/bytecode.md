# Gexo Bytecode

This document defines the bytecode format used by the Gexo compiler (codegen)
and executed by the Gexo Virtual Machine (GVM). It is the contract between
`compiler/codegen.py` and the GVM (`gvm/src/lib.rs`). This is **bytecode version 7**
(version 6 added `char`, modules and the standard library, and arrays;
version 7 added the Python instructions, `PY_*`, and the `"python"` section, and C functions: `C_CALL` and `"c_functions"`).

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
  "version": 7,
  "source": "prog.gx",
  "classes": {"Point": {"fields": [["x", "int"], ["y", "int"]]}},
  "functions": {
    "<main>":    {"params": [], "locals": ["x"], "globals": 1, "registers": 2, "code": [...], "lines": [...]},
    "factorial": {"params": ["n"], "locals": ["n"], "registers": 2, "code": [...], "lines": [...]}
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
- `lines` (optional): the line table, see 1.1.
- `source` (optional, top level): the `.gx` file the bytecode was built
  from, as it was given to `gexo`. Runtime errors name it.
- `classes` (optional, top level): the program's classes, see
  [Objects](#objects).
- `python` (optional, top level): the Python the program's `py.` imports
  use, see [Python](#python).
- `c_functions` (optional, top level): the C functions the program calls,
  see [C functions](#c-functions).
- Top-level statements compile into `<main>`. `<main>` always ends with `HALT`.
- A file with another `version` is refused: `'x.gxb' has bytecode version 5,
  but this GVM runs version 7; build it again`.

### 1.1 The line table

Every instruction that can fail while running (int maths, `/` and `%`,
`NEG_INT`, counting jumps, `CALL`, `ERROR`) has an entry in its function's
`lines`, so a runtime error can say where it happened:

```json
"lines": [[pc, line, column, length], [pc, line, column, length, extra], ...]
```

- `pc`: the instruction's index in `code`; `line`, `column` (both from 1)
  and `length` (in characters): the source it came from. For maths that is
  the whole expression (`a * b`, `count += i`), for a call the call
  (`f(x)`), for a counting loop its update (`i++`), for `ERROR` the literal.
- `extra` (optional) is an object:
  - `"zero": [line, column, length, "name"]`: the right side of a `/` or `%`,
    shown for a division by zero. `name` is the variable's name if the right
    side is a plain variable, else `""`.
  - `"inlined": [["function", line, column, length], ...]`: the optimizer
    copied this instruction in from a called function (4.10); these are the
    calls it went through, innermost first, with the function the call is in.
    A call in an imported module's file has a fifth item, that file
    (`["function", line, column, length, "lib/utils.gx"]`).
  - `"file": "lib/utils.gx"`: the instruction comes from an imported module
    (`import lib.utils;`), so `line` and `column` are in that file. Standard
    library files are named `<std>/math.gx`. Without `"file"`: the main
    file, the document's `"source"`.

The table survives the optimizer: an instruction that is changed or moved
keeps its entry. Entries past the end of `code` are ignored.

A runtime error is reported with the place of the failing instruction (the
divisor for a division by zero), a help line, and the calls waiting below it
(each real frame's `CALL` entry, plus the `inlined` calls). `gvm` prints one
line, `Runtime error: division by zero at prog.gx:7:17` (`at line 7,
column 17` without a `source`). `gvm --json-errors` writes the error as one
JSON line on stderr instead, which `gexo run` shows with the source line:

```json
{"error": "division by zero", "file": "prog.gx", "line": 7, "col": 17, "len": 5,
 "label": "this is 0", "help": "check that `count` is not 0 before dividing",
 "stack": [{"function": "main", "line": 12, "col": 5, "len": 9, "repeat": 1}], "more": 0}
```

`stack` is innermost first; calls repeated in a row (recursion) are folded
into one entry with `repeat`, and after 10 entries the rest is only counted
in `more`. Native code (the JIT and executables) reports the same: the
failing instruction's site goes to the runtime's error helper, and every
call records its site in a small table indexed by call depth.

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
program with `integer overflow`.

| Name | Arg | Meaning |
|---|---|---|
| `ADD_INT`, `SUB_INT`, `MUL_INT` | `[d, a, b]` | `d = a + b`, `a - b`, `a * b` |
| `DIV_INT`, `MOD_INT` | `[d, a, b]` | `d = a / b`, `a % b`, rounding toward zero (see 4.3). `division by zero` if `b` is 0. |
| `ADD_INT_K`, `SUB_INT_K`, `MUL_INT_K`, `DIV_INT_K`, `MOD_INT_K` | `[d, a, k]` | The same with a constant right side: `x + 1` is `ADD_INT_K [x, x, 1]`. |
| `NEG_INT` | `[d, s]` | `d = -s` |

### Float maths

| Name | Arg | Meaning |
|---|---|---|
| `ADD_FLOAT`, `SUB_FLOAT`, `MUL_FLOAT`, `DIV_FLOAT`, `MOD_FLOAT` | `[d, a, b]` | Float maths. `DIV_FLOAT` and `MOD_FLOAT` stop with `division by zero` if `b` is 0.0. `MOD_FLOAT` takes the sign of `b` (see 4.3). |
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

### Chars

A `char` is an int in a register: its Unicode code point. `'a'` is
`LOAD_CONST [d, 97]`, `int(c)` is just the same register, and chars compare
with the int instructions (`LT_INT`, `JUMP_IF_EQ_INT_K`, ...). Two
instructions are only for chars:

| Name | Arg | Meaning |
|---|---|---|
| `INT_TO_CHAR` | `[d, s]` | `d = s`, for `char(n)`. Stops with `invalid character code` unless `s` is a Unicode scalar value (0 to 0x10FFFF, not 0xD800 to 0xDFFF). |
| `CHAR_TO_STRING` | `[d, s]` | `d` = the one-character string of the char `s`. Used to print a char and to join it to a string (`"a" + c`). Stops with `invalid character code` for a bad code (only hand-written bytecode can have one). |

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
| `BUILTIN` | `[name, first, argc, d]` | Call the standard library function `name` (like `"strings.upper"`) that the GVM provides. Arguments in registers `first ..`, like `CALL`; the result goes into `d` (`null` to throw it away; must be `null` for a function that returns nothing). The names, argument and result types are listed in `gvm/src/builtins.rs`; the loader refuses an unknown name or a wrong argument count, and `verify` checks the argument types. |

A call more than 1000 frames deep stops with `maximum call depth exceeded`.

`BUILTIN` comes from a `builtin` declaration in a standard library file
(`std/*.gx`, see [the standard library](../reference/stdlib.md)): user
programs cannot declare their own.

### C functions

| Name | Arg | Meaning |
|---|---|---|
| `C_CALL` | `[name, first, argc, d]` | Call the C function `name` from the `"c_functions"` table, with arguments in registers `first ..` and the result in `d`, exactly like `BUILTIN`. |

The table names each C function the program calls (`import c.NAME;` and
`extern`, see [C libraries](../reference/c-imports.md)):

```json
"c_functions": {
  "c.m.cos": {"symbol": "cos", "library": "m", "params": ["f64"], "result": "f64"},
  "c.sqlite3.sqlite3_open": {"symbol": "sqlite3_open", "library": "sqlite3",
                             "files": ["libsqlite3.so.0"], "params": ["str", "ptr"], "result": "i32"}
}
```

- `symbol`: the C name; `library`: the library's short name; `files`
  (optional): the library files the compiler found, tried first. The GVM
  then tries the usual names for the system (`libNAME.so`,
  `libNAME.dylib`, `NAME.dll`, ...); `c` and `m` are always found.
- `params` (at most 8) and `result` are C kinds: `i8 u8 i16 u16 i32 u32 i64
  u64 long ulong` (Gexo `int`; `long` is 32 bits on Windows), `f32 f64`
  (`float`), `bool`, `str` (a `string`: a NUL-terminated copy as a
  parameter, a copied `char *` as a result, `NULL` gives `""`), `ptr` (an
  address in an int register; `c.ptr` in Gexo) and `void` (results only).
- The library is loaded and the symbol looked up at the first call of the
  function, with `dlopen`/`dlsym` (`LoadLibrary`/`GetProcAddress` on
  Windows), in the interpreters, the JIT and native executables alike. A
  missing library or symbol is a runtime error at that call.
- An int argument that does not fit its C kind, a `u64` result above the
  int range and a string with `'\0'` are runtime errors.
- The loader refuses an unknown kind, a `void` parameter, more than 8
  parameters, and a `C_CALL` with an unknown name or the wrong argument
  count; `verify` checks the argument types like for `BUILTIN`.
- Calling is done without libffi: the interpreters call the address through
  a fixed register signature of the platform's C calling convention, the
  JIT and native code with the exact signature.

### Arrays

A register can hold a reference to an array on the GVM's heap. Copying the
register (`MOVE`, a call argument, `RETURN`, a global) shares the array.
`elemtype` is the element type as Gexo writes it: `"int"`, `"float"`,
`"bool"`, `"string"`, or an array type such as `"int[]"` or `"string[][]"`.
A Gexo `char[]` is an `"int"` array here (a char is its code point); the
compiler prints it as `['a', 'b']` itself, with `CHAR_TO_STRING` and
`CONCAT`.

| Name | Arg | Meaning |
|---|---|---|
| `ARR_NEW` | `[d, "elemtype", n]` | `d` = a new array of `n` zero values (`0`, `0.0`, `false`, `""`; for an array type, a new empty array each). Fails if `n` is negative or above 2^28. |
| `ARR_LIT` | `[d, "elemtype", first, count]` | `d` = a new array of registers `first` .. `first+count-1`. `count` 0 makes an empty array (also the default value of an array variable). |
| `ARR_GET_INT`, `ARR_GET_FLOAT`, `ARR_GET_BOOL`, `ARR_GET_STR`, `ARR_GET_ARR` | `[d, a, i]` | `d = a[i]`. The suffix is the element type. |
| `ARR_SET` | `[a, i, s]` | `a[i] = s` |
| `ARR_LEN` | `[d, a]` | `d = len(a)` (an int). |
| `ARR_PUSH` | `[a, s]` | Add `s` at the end of `a`. |
| `ARR_POP_INT`, `ARR_POP_FLOAT`, `ARR_POP_BOOL`, `ARR_POP_STR`, `ARR_POP_ARR` | `[d, a]` | Remove the last element of `a` into `d`. |

Runtime errors: `index 5 is out of bounds for length 3` (a negative index
too), `pop() on an empty array`, `negative array size -2`, `array size N is
too big (at most 268435456)`. The verifier checks that `a` is an array and
`i` and `n` are ints; it does not track element types. Every engine checks at
run time that a value read or written has the array's element type (only
hand-written bytecode can get that wrong): `array element type mismatch in
ARR_SET`.

`EQ` and `NE` also compare two arrays: equal means the same array. `PRINT`
and `PRINTLN` print arrays as `[1, 2]`, strings inside in double quotes:
`["a", "b"]`. An array inside itself (only possible in hand-written
bytecode) prints as `[...]`.

Arrays are freed by a tracing garbage collector (mark and sweep), so arrays
that refer to each other in a circle are freed too. See
[How it works](../how-it-works.md#arrays-and-the-garbage-collector).

### Objects

A register can also hold a reference to an object (an instance of a class)
or `null`. Objects live on the same heap as arrays, are shared the same way
when a register is copied, and are freed by the same collector.

The top-level `"classes"` table lists every class with its fields in order:
`{"Point": {"fields": [["x", "int"], ["next", "Point"], ["tags", "string[]"]]}}`.
A field's type is written as in Gexo: `"int"`, `"char"`, `"float"`, `"bool"`,
`"string"`, a class name, or an array of any of these. A class of a module
has the module's prefix (`"lib.shapes.Circle"`); it prints with the last
part only. A class name can also be an array element type (`ARR_NEW [d,
"Point", n]` makes `n` nulls; `ARR_LIT [d, "Point", ...]`).

| Name | Arg | Meaning |
|---|---|---|
| `OBJ_NEW` | `[d, "Class"]` | `d` = a new object with every field at its zero value: `0`, `0.0`, `false`, `""`, and `null` for a class or array field. |
| `OBJ_NULL` | `[d]` | `d` = `null`. |
| `OBJ_GET_INT`, `OBJ_GET_FLOAT`, `OBJ_GET_BOOL`, `OBJ_GET_STR`, `OBJ_GET_REF` | `[d, o, "Class", field]` | `d = o.field`, `field` the field's index in the class. The suffix must be the field's type (`REF` for a class or array field; `INT` for `char`). |
| `OBJ_SET` | `[o, "Class", field, s]` | `o.field = s` |
| `OBJ_CHECK` | `[o, "Class"]` | Nothing, but fails like `OBJ_GET_*` unless `o` is an object of `Class` (before a method call). |

Every engine checks that `o` is an object of the named class; if not, the
program stops with `null object` (when it is `null`) or `object type mismatch
in OBJ_GET_INT` (an array or another class: only hand-written bytecode). The
loader refuses an unknown class, a field index out of range or a wrong
`OBJ_GET_*` suffix. For the verifier, an object is the same type as an array
(a reference).

The compiler turns a method into a function named `Class.method` whose first
parameter (`r0`) is the object (`this`); `p.sum()` is `OBJ_CHECK [r, "Point"]`
then `CALL ["Point.sum", r, 1, d]`. The constructor is the function
`Class.new`: it sets the field initializers and array fields, runs the body
and returns `this` (`RETURN 0`). `new Point(1, 2)` is `OBJ_NEW` then a `CALL`
of `Point.new`; a class with no constructor and nothing to set up has no
`Class.new`, and `new` is only `OBJ_NEW`.

`EQ` and `NE` compare two objects (or `null`): equal means the same object.
`PRINT` and `PRINTLN` print an object as `Point{x: 1, next: null}`: the
class's name and every field, strings in double quotes, chars (fields of type
`char`) in single quotes; an object inside itself prints as `Point{...}`.

### Python

`import py.math;` (docs/reference/python-imports.md) compiles to these. A
register can hold a reference to a Python object (a `py` value); Python's
`None` is `null`. A `py` value lives on the heap like an array, holds one
reference to its object, and gives it back to Python when the collector
frees it. For the verifier it is a reference, like an array.

Types are written as in Gexo: `"int"`, `"float"`, `"bool"`, `"char"`,
`"string"`, `"py"`, and arrays of them (`"int[]"`, `"py[][]"`). An argument
is `[register, "type"]`: the GVM turns it into a Python value (an array into
a new list, `null` into `None`). The result type `rt` is `"py"`, or `"int"`,
`"float"`, `"bool"` or `"string"` to turn the result into a Gexo value at
once (with Python's `int()`, `float()`, `bool()`, `str()`). `d` gets the
result; in `PY_CALL` and `PY_CALL_METHOD` it may be `null` (the result is
thrown away). Every one of them can fail with `Python error: Type: message`
(a Python exception) or `Python is not available: ...`.

| Name | Arg | Meaning |
|---|---|---|
| `PY_IMPORT` | `[d, "math"]` | `d` = the module (`import math`; `"os.path"` works too). |
| `PY_GETATTR` | `[d, o, "name", rt]` | `d = o.name` |
| `PY_CALL` | `[d, f, [[r, "int"], ...], rt]` | `d = f(r, ...)` |
| `PY_CALL_METHOD` | `[d, o, "name", [[r, "int"], ...], rt]` | `d = o.name(r, ...)` |
| `PY_GETITEM` | `[d, o, [k, "type"], rt]` | `d = o[k]` |
| `PY_FROM` | `[d, [s, "type"]]` | `d` = the Python value of `s` (`py(x)`). |
| `PY_TO` | `[d, s, rt]` | `d` = `s` (a `py` value) as a Gexo `rt` (`int(p)`). |
| `PY_LIST` | `[d, o]` | `d = list(o)` (before a for-each loop). |
| `PY_LEN` | `[d, o]` | `d = len(o)` (an int). |
| `PY_EQ` | `[d, a, b]` | `d = bool(a == b)` (both `py`). |

`float r = math.sqrt(x);` is one instruction:
`PY_CALL_METHOD [r, math, "sqrt", [[x, "float"]], "float"]`. A for-each loop
over a `py` value is `PY_LIST`, then `PY_GETITEM [x, list, [i, "int"], rt]`
and `PY_LEN` in the usual loop shape. `p == null` is `EQ` (is it `None`).

The top-level `"python"` section says which Python to load:

```json
"python": {"lib": "/usr/lib/libpython3.13.so.1.0", "home": "/usr", "version": "3.13",
           "executable": "/usr/bin/python3", "path": ["/home/me/prog", "/usr/lib/python313.zip", "..."],
           "site": []}
```

`lib` is the shared library, `home` Python's `sys.base_prefix`, `path` its
`sys.path` (the program's folder first), `site` folders whose `.pth` files
are read (a virtual environment). The GVM opens `lib` (or `GEXO_PYTHON_LIB`,
or the usual file name for `version`) at the first Python instruction, so a
program without `PY_*` instructions never loads Python. The compiler writes
the section only for programs with Python imports.

### Output and stop

| Name | Arg | Meaning |
|---|---|---|
| `PRINT` | `s` | Print `s` with no newline. |
| `PRINTLN` | `s` | Print `s` and a newline. |
| `PRINTLN_EMPTY` | `null` | Print a newline (for `println();`). |
| `HALT` | `null` | Stop. Emitted at the end of `<main>`. |
| `ERROR` | `"message"` | Stop with `Runtime error: message`. Used for an int literal that is too big: `int x = 9223372036854775808;` (message `integer overflow`). |

## 3. Translation examples (AST node → bytecode)

These are real output of the compiler's plain translation
(`CodeGenerator(optimize=False)`), shown as the disassembler prints them:
`index: (OP, arg)`. The `registers:` line names the variable registers.
`gexo build` and `gexo run` then also optimize the code (see 4.10), so
what they make is often shorter: constants are worked out, small functions
are copied into their callers, and so on.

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

`break` is a `JUMP` past the loop, `continue` a `JUMP` to the test (see
3.10 for `for` loops).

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

In a `for` loop, `continue` jumps to the update (here the counting
instruction, which does the update and the test), and `break` past the loop:

```java
void f(int n) {
    for (int i = 0; i < n; i++) {
        if (i == 3) { continue; }
        if (i == 7) { break; }
        println(i);
    }
}
```
```
f(n):
  registers: 2 (r0=n, r1=i)
    0: (LOAD_CONST, [1, 0])
    1: (JUMP_IF_LE_INT_K, [0, 0, 7])      # n <= 0: skip the loop
    2: (JUMP_IF_EQ_INT_K, [1, 3, 6])      # continue: to the update
    3: (JUMP_IF_NE_INT_K, [1, 7, 5])
    4: (RETURN)                           # break (the optimizer put the end here)
    5: (PRINTLN, 1)
    6: (INC_JUMP_IF_LT_INT, [1, 0, 2])    # i++; if i < n go to the body
    7: (RETURN)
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

The GVM stops with `Runtime error: division by zero at ...`. A division by a constant
zero (`x / 0`) becomes a failing instruction when the file is loaded, so it
still only fails if the program gets there.

### 4.5 Printing format

- `bool`: `true` / `false`.
- `int`: the decimal value (`5`).
- `float`: exactly like Python's `repr`: always a decimal point (`3.0`,
  `0.1`), the shortest digits that read back as the same number
  (`0.30000000000000004`), and an exponent for very big or small numbers
  (`1e+17`, `1e-05`). When two shortest candidates are exactly equally
  close, the one ending in an even digit wins, as in Python:
  `568082211600105.25` prints as `568082211600105.2`. Also `inf`, `-inf`,
  `nan`.
- `string`: the text as it is.
- `print` writes no newline; `println` adds one; `println()` prints just a newline.

Machine code (the JIT and `gexo build --native`) runs the same bytecode, so
nothing in this file changes for it. It prints, fails and stops exactly like
the interpreter, with the same messages, after the same output.

### 4.6 Calls

- Arguments are computed left to right, each straight into its argument
  register.
- The called function starts with its parameters set and all its other
  registers empty. (The compiler always sets a register before reading it.
  The GVM's checked loop really empties them; its fast loop does not need
  to, see 4.9.)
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
with the right number of arguments, `GET_GLOBAL`/`SET_GLOBAL` name a global,
`OBJ_*` name a class of the `"classes"` table and a field it has.
A bad instruction becomes one that stops the program with a `Runtime error`
when it is reached (`Invalid register`, `Invalid jump target`,
`Unknown function 'x'`, `Function 'f' expected 1 argument(s), got 2`,
`Unknown instruction: X`).

Then it checks the types (`gvm/src/verify.rs`): it follows every path through
the program and works out which types each register can hold. If every typed
instruction is sure to get its type, and every instruction that takes any
type (`MOVE`, `PRINT`, `EQ`, `RETURN`, ...) gets a type that is known, the GVM
runs the program with its fast loop (`gvm/src/fast.rs`). This is always true
for code from the compiler. In the fast loop a register is a plain 8-byte
word with no type tag (an int, the bits of a float, or a bool), and strings
live in a second register file with the same numbers, so there are no type
checks at run time and no registers to empty on a call.

A hand-written file that might give `ADD_INT` a string still runs, with the
checked loop, where every value carries its type, and stops with
`Runtime error: Operator 'ADD_INT' cannot be applied to string and int`.
Both loops give the same output and the same errors for every program the
fast loop accepts.

For tests, the environment variable `GVM_MODE` picks the loop:
`GVM_MODE=checked` always uses the checked loop, and `GVM_MODE=fast` stops
with an error if the program cannot use the fast loop.

### 4.10 The optimizer

After the translation, the compiler improves the bytecode
(`optimize_program` in `compiler/codegen.py`). The program does exactly the
same thing: the same output, and the same runtime error at the same point.

- **Constants are worked out**: `2 * 3 + 4` becomes `10`, `"a" + "b"`
  becomes `"ab"`, and a register that is known to hold a constant is used as
  one (`MUL_INT [5, 3, 2]` with `r2 = 2` becomes `MUL_INT_K [5, 3, 2]`). Int
  maths that would overflow and divisions by zero are left for the GVM, so
  the program still stops with the error when it gets there. Floats are only
  worked out for `+ - * /` with a finite result, which is exactly what the
  GVM would get.
- **Copies are skipped**: after `MOVE [6, 3]`, instructions read `r3`
  instead of `r6`, and the `MOVE` goes away if nothing else needs it.
- **Unused results go away**, but only for instructions that can never fail.
- **Dead code goes away**: instructions that can never be reached, like the
  code after a `return`.
- **Jumps are shortened**: a jump to a jump goes straight to the end, a jump
  to the next instruction is removed, and `if x jump A; jump B; A:` becomes
  `if not x jump B`.
- **`OP [t, ...]; MOVE [d, t]`** becomes `OP [d, ...]` when `t` is not used
  afterwards.
- **Small functions are copied into their callers** (inlined): a function of
  at most 40 instructions that calls nothing itself. Its registers become
  the caller's registers from the call's argument registers up, which the
  call would have used anyway. A call is only inlined if it can never be the
  one that goes past the limit of 1000 frames: the calling function must not
  be reachable through recursion. So recursion is never inlined, and a
  program that recurses too deep still stops with
  `maximum call depth exceeded` at the same point. Inlined into `<main>`,
  `GET_GLOBAL` / `SET_GLOBAL` become `MOVE`s of the global registers.

Example: `sum` calls `clamp` in a loop.

```java
int clamp(int v) {
    if (v > 1000) {
        return v % 1000;
    }
    return v;
}
int sum(int n) {
    int acc = 0;
    int step = 2;
    for (int i = 0; i < n; i++) {
        acc = clamp(acc + i * step);
    }
    return acc;
}
println(sum(100));
```

Plain translation of `sum`:
```
sum(n):
  registers: 6 (r0=n, r1=acc, r2=step, r3=i)
    0: (LOAD_CONST, [1, 0])
    1: (LOAD_CONST, [2, 2])
    2: (LOAD_CONST, [3, 0])
    3: (JUMP_IF_LE_INT, [0, 3, 8])
    4: (MUL_INT, [5, 3, 2])
    5: (ADD_INT, [4, 1, 5])
    6: (CALL, ['clamp', 4, 1, 1])
    7: (INC_JUMP_IF_LT_INT, [3, 0, 4])
    8: (RETURN, 1)
```

Optimized: `clamp` is copied in (4-8), and `step` is the constant 2.
```
sum(n):
  registers: 6 (r0=n, r1=acc, r2=step, r3=i)
    0: (LOAD_CONST, [1, 0])
    1: (LOAD_CONST, [3, 0])
    2: (JUMP_IF_LE_INT_K, [0, 0, 10])
    3: (MUL_INT_K, [5, 3, 2])
    4: (ADD_INT, [4, 1, 5])
    5: (JUMP_IF_LE_INT_K, [4, 1000, 8])
    6: (MOD_INT_K, [1, 4, 1000])
    7: (JUMP, 9)
    8: (MOVE, [1, 4])
    9: (INC_JUMP_IF_LT_INT, [3, 0, 3])
   10: (RETURN, 1)
```

`sum` now calls nothing and is small, so `<main>` gets a copy of it too, with
`n` known to be 100: the loop ends with `INC_JUMP_IF_LT_INT_K [3, 100, 2]`
and the first test (`0 < n`) is gone.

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
    3: (JUMP, 8)                            # (never reached: both parts return;
                                            #  the optimizer removes it)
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
