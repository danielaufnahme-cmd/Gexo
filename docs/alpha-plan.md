> This is the original alpha plan from before the first release. It is done and kept as history. For what is done and what comes next, see [Roadmap and limits](roadmap-and-limits.md). The commands below (`python gexo.py ...`) still work, but the `gexo` command is now the normal way.

# Gexo Alpha Plan: Steps 2, 3 and 4

Goal of the alpha: `python gexo.py run examples/hello.gx` prints the right output.

```text
.gx source → lexer → parser → semantic → codegen → bytecode → GVM → output
              (done)   (done)   (done)    (step 3)  (step 2)  (step 4)
```

Order: finish step 2 completely before starting step 3. Codegen and the GVM both depend on it.

---

## Step 2: Bytecode design

File: `docs/language/bytecode.md`. This step is only writing, no code.

### 2.1 Basic model
- [x] Write down: the GVM is a stack machine. Instructions take their inputs from the top of the stack and push their result back.
- [x] Instruction format: a name plus at most one argument, e.g. `("PUSH", 5)`, `("ADD", None)`.
- [x] Program format: one instruction list per function, plus one list called `main` for top-level code.

### 2.2 Instruction table
For every instruction write: name, argument, stack before → after, meaning.

- [x] Constants and stack: `PUSH`, `POP`
- [x] Variables: `LOAD_LOCAL`, `STORE_LOCAL`, `LOAD_GLOBAL`, `STORE_GLOBAL`
- [x] Maths: `ADD`, `SUB`, `MUL`, `DIV`, `MOD`, `NEG`
- [x] Comparison: `EQ`, `NE`, `LT`, `GT`, `LE`, `GE`
- [x] Logic: `NOT` (`&&` and `||` are done with jumps, see 2.4)
- [x] Jumps: `JUMP`, `JUMP_IF_FALSE`
- [x] Functions: `CALL`, `RETURN`
- [x] Output: `PRINT`, `PRINTLN`
- [x] Stop: `HALT`

### 2.3 Translate every AST node by hand
Write one worked example (Gexo code → numbered instructions) for each:
- [x] `Literal`, `Identifier`
- [x] `BinaryOp` (e.g. `2 + 3 * 4`; check the order is right)
- [x] `UnaryOp` (`-x`, `!b`)
- [x] `VariableDeclaration` with a value, and without a value (`int x;`)
- [x] `Assignment` with `=`, `+=`, `-=`, `*=`, `/=`
- [x] `Increment` (`x++`, `x--`)
- [x] `Print` (`print`, `println`, and `println();` with no value if the parser allows it)
- [x] `If` with no `else`, with `else`, with `else if`
- [x] `While`
- [x] `For` (init, condition, body, update, jump back)
- [x] `FunctionDef`
- [x] `FunctionCall` as an expression, and as a statement (needs a `POP` afterwards if the function is not void)
- [x] `Return` with a value, and `return;`

### 2.4 Decisions to write down
- [x] Default values for `int x;`: `0`, `0.0`, `""`, `false`?
- [x] `&&` / `||` short-circuit: write out the jumps for `a && b` and `a || b`.
- [x] Integer division: rounds toward zero like Java (`-7 / 2 = -3`) or down like Python (`-4`)? Same question for `%`.
- [x] Dividing by zero: a runtime error message, with the line number?
- [x] Printing: `true` / `false` (not Python's `True`), and how floats look (`1.5`, `3.0`).
- [x] `CALL`: how many arguments, in what order they come off the stack.
- [x] What a `void` function leaves on the stack after `RETURN` (nothing).
- [x] What happens when a void function reaches its end without `return;` (an implicit `RETURN`).
- [x] Local or global: codegen decides and emits `LOAD_LOCAL` or `LOAD_GLOBAL`.

### Done when
- [x] You can translate `factorial` and `run_demo` from `examples/hello.gx` by hand using only your table.

---

## Step 3: Code generator

File: `compiler/codegen.py` (about 350–450 lines). Tests: `tests/test_codegen.py`.

### 3.1 Structure
- [x] Class `CodeGenerator` with `generate(program)` that returns `{"main": [...], "factorial": [...], ...}`.
- [x] `self.code`: the instruction list currently being filled (switch it when entering a function).
- [x] `emit(name, argument=None)`: appends an instruction and returns its index.
- [x] `patch(index, target)`: fills in a jump's target later (backpatching, needed because forward jumps don't know where to go yet).
- [x] Scope tracking like `semantic.py`, so you know whether a name is local or global.
- [x] Function table: name → return type, so a call statement knows whether to emit `POP`.
- [x] Copy the import style of `semantic.py` (the `try` / `except ImportError` block).

### 3.2 Expressions: `generate_expression(node)`
- [x] `Literal`: convert the text to a real value (`"5"` → `5`, `"1.5"` → `1.5`, `"true"` → `True`).
- [x] `Identifier` → `LOAD_LOCAL` / `LOAD_GLOBAL`
- [x] `BinaryOp`: left, right, then the operator instruction
- [x] `&&` and `||` with jumps (short-circuit)
- [x] `UnaryOp` → `NEG` / `NOT`
- [x] `FunctionCall`: arguments in order, then `CALL name count`

### 3.3 Statements: `generate_statement(node)`
- [x] `VariableDeclaration` (with and without a value, `global`)
- [x] `Assignment` (all 5 operators)
- [x] `Increment`
- [x] `Print`
- [x] `If` / `else if` / `else` (jumps + patching)
- [x] `While`
- [x] `For`
- [x] `FunctionDef`: new instruction list, parameters become locals, implicit `RETURN` at the end of void functions
- [x] `FunctionCall` as a statement (+ `POP` if not void)
- [x] `Return`
- [x] `HALT` at the end of `main`

### 3.4 Output
- [x] Add a `__main__` block that prints the instructions for `examples/hello.gx`, like the other files do. Number each line so you can read the jumps.

### 3.5 Tests
- [x] `2 + 3` → `PUSH 2, PUSH 3, ADD`
- [x] `if` / `else` jump targets point at the right instructions
- [x] `while` jumps back to the condition
- [x] A non-void call as a statement gets a `POP`
- [x] `examples/hello.gx` and `examples/stress_test.gx` generate without errors

### Done when
- [x] The printed bytecode for `factorial` matches what you wrote by hand in step 2.

---

## Step 4: GVM (Gexo Virtual Machine)

File: `gvm/gvm.py` (about 250–350 lines). Tests: `tests/test_gvm.py`.

### 4.1 Structure
- [x] Class `GVM` that takes the dict from codegen.
- [x] `self.stack`: a Python list (push = `append`, pop = `pop`).
- [x] `self.globals`: dict of global variables.
- [x] Frame: function name, instruction index (`ip`), dict of local variables.
- [x] `self.frames`: list of frames (the call stack).
- [x] `GVMError` exception for runtime errors.

### 4.2 The main loop
- [x] `run()`: while running, read the instruction at `ip`, move `ip` forward, then do what the instruction says.
- [x] One `if` / `elif` per instruction, or a dict from name to method.

### 4.3 Every instruction
- [x] `PUSH`, `POP`
- [x] `LOAD_LOCAL`, `STORE_LOCAL`, `LOAD_GLOBAL`, `STORE_GLOBAL`
- [x] `ADD` (numbers and strings), `SUB`, `MUL`, `NEG`
- [x] `DIV`, `MOD` with your rounding rule from step 2 and the divide-by-zero error
- [x] `EQ`, `NE`, `LT`, `GT`, `LE`, `GE`, `NOT`
- [x] `JUMP`, `JUMP_IF_FALSE`
- [x] `CALL`: pop the arguments, make a new frame, put parameters in its locals
- [x] `RETURN`: drop the frame, push the return value (if any) for the caller
- [x] `PRINT`, `PRINTLN` with Gexo formatting (`true`, not `True`)
- [x] `HALT`

### 4.4 Runtime errors
- [x] Division by zero
- [x] Too-deep recursion (set a limit, e.g. 1000 frames, and give a clear message instead of a Python crash)
- [x] Unknown instruction (a bug in codegen)

### 4.5 Connect it to `gexo.py`
- [x] `python gexo.py check file.gx` → what it does today (semantic check)
- [x] `python gexo.py run file.gx` → lexer → parser → semantic → codegen → GVM
- [x] Catch `GVMError` and print `Runtime error: ...` like the other errors
- [x] `gvm/gvm.py` gets its own `__main__` that runs `examples/hello.gx`, like the other files

### 4.6 Tests
- [x] `println(2 + 3);` prints `5`
- [x] `println(7 / 2);` prints `3`; `println(7.0 / 2.0);` prints `3.5`
- [x] `println(true);` prints `true`
- [x] String joining
- [x] `if` / `else`, `while`, `for` give the right output
- [x] Recursion: `factorial(5)` = `120`, `fibonacci(10)` = `55`
- [x] Globals changed inside a function stay changed
- [x] `&&` does not run its right side when the left side is false
- [x] Division by zero gives a clean `Runtime error`
- [x] Full run of `examples/hello.gx` matches a saved expected output

### Done when
- [x] `python gexo.py run examples/hello.gx` prints the right output.

---

## After steps 2–4
- [x] Update `README.md`, `CHANGELOG.md`, `ROADMAP.md` (tick phases 3–5) and the spec's execution model.
- [ ] Tag the alpha: `git tag v0.1.0-alpha`.
