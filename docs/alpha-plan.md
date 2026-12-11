# Geonex Alpha Plan: Steps 2, 3 and 4

Goal of the alpha: `python geo.py run examples/hello.gnx` prints the right output.

```text
.gnx source → lexer → parser → semantic → codegen → bytecode → GVM → output
              (done)   (done)   (done)    (step 3)  (step 2)  (step 4)
```

Order: finish step 2 completely before starting step 3. Codegen and the GVM both depend on it.

---

## Step 2: Bytecode design

File: `docs/language/bytecode.md`. This step is only writing, no code.

### 2.1 Basic model
- [ ] Write down: the GVM is a stack machine. Instructions take their inputs from the top of the stack and push their result back.
- [ ] Instruction format: a name plus at most one argument, e.g. `("PUSH", 5)`, `("ADD", None)`.
- [ ] Program format: one instruction list per function, plus one list called `main` for top-level code.

### 2.2 Instruction table
For every instruction write: name, argument, stack before → after, meaning.

- [ ] Constants and stack: `PUSH`, `POP`
- [ ] Variables: `LOAD_LOCAL`, `STORE_LOCAL`, `LOAD_GLOBAL`, `STORE_GLOBAL`
- [ ] Maths: `ADD`, `SUB`, `MUL`, `DIV`, `MOD`, `NEG`
- [ ] Comparison: `EQ`, `NE`, `LT`, `GT`, `LE`, `GE`
- [ ] Logic: `NOT` (`&&` and `||` are done with jumps, see 2.4)
- [ ] Jumps: `JUMP`, `JUMP_IF_FALSE`
- [ ] Functions: `CALL`, `RETURN`
- [ ] Output: `PRINT`, `PRINTLN`
- [ ] Stop: `HALT`

### 2.3 Translate every AST node by hand
Write one worked example (Geonex code → numbered instructions) for each:
- [ ] `Literal`, `Identifier`
- [ ] `BinaryOp` (e.g. `2 + 3 * 4`; check the order is right)
- [ ] `UnaryOp` (`-x`, `!b`)
- [ ] `VariableDeclaration` with a value, and without a value (`int x;`)
- [ ] `Assignment` with `=`, `+=`, `-=`, `*=`, `/=`
- [ ] `Increment` (`x++`, `x--`)
- [ ] `Print` (`print`, `println`, and `println();` with no value if the parser allows it)
- [ ] `If` with no `else`, with `else`, with `else if`
- [ ] `While`
- [ ] `For` (init, condition, body, update, jump back)
- [ ] `FunctionDef`
- [ ] `FunctionCall` as an expression, and as a statement (needs a `POP` afterwards if the function is not void)
- [ ] `Return` with a value, and `return;`

### 2.4 Decisions to write down
- [ ] Default values for `int x;`: `0`, `0.0`, `""`, `false`?
- [ ] `&&` / `||` short-circuit: write out the jumps for `a && b` and `a || b`.
- [ ] Integer division: rounds toward zero like Java (`-7 / 2 = -3`) or down like Python (`-4`)? Same question for `%`.
- [ ] Dividing by zero: a runtime error message, with the line number?
- [ ] Printing: `true` / `false` (not Python's `True`), and how floats look (`1.5`, `3.0`).
- [ ] `CALL`: how many arguments, in what order they come off the stack.
- [ ] What a `void` function leaves on the stack after `RETURN` (nothing).
- [ ] What happens when a void function reaches its end without `return;` (an implicit `RETURN`).
- [ ] Local or global: codegen decides and emits `LOAD_LOCAL` or `LOAD_GLOBAL`.

### Done when
- [ ] You can translate `factorial` and `run_demo` from `examples/hello.gnx` by hand using only your table.

---

## Step 3: Code generator

File: `compiler/codegen.py` (about 350–450 lines). Tests: `tests/test_codegen.py`.

### 3.1 Structure
- [ ] Class `CodeGenerator` with `generate(program)` that returns `{"main": [...], "factorial": [...], ...}`.
- [ ] `self.code`: the instruction list currently being filled (switch it when entering a function).
- [ ] `emit(name, argument=None)`: appends an instruction and returns its index.
- [ ] `patch(index, target)`: fills in a jump's target later (backpatching, needed because forward jumps don't know where to go yet).
- [ ] Scope tracking like `semantic.py`, so you know whether a name is local or global.
- [ ] Function table: name → return type, so a call statement knows whether to emit `POP`.
- [ ] Copy the import style of `semantic.py` (the `try` / `except ImportError` block).

### 3.2 Expressions: `generate_expression(node)`
- [ ] `Literal`: convert the text to a real value (`"5"` → `5`, `"1.5"` → `1.5`, `"true"` → `True`).
- [ ] `Identifier` → `LOAD_LOCAL` / `LOAD_GLOBAL`
- [ ] `BinaryOp`: left, right, then the operator instruction
- [ ] `&&` and `||` with jumps (short-circuit)
- [ ] `UnaryOp` → `NEG` / `NOT`
- [ ] `FunctionCall`: arguments in order, then `CALL name count`

### 3.3 Statements: `generate_statement(node)`
- [ ] `VariableDeclaration` (with and without a value, `global`)
- [ ] `Assignment` (all 5 operators)
- [ ] `Increment`
- [ ] `Print`
- [ ] `If` / `else if` / `else` (jumps + patching)
- [ ] `While`
- [ ] `For`
- [ ] `FunctionDef`: new instruction list, parameters become locals, implicit `RETURN` at the end of void functions
- [ ] `FunctionCall` as a statement (+ `POP` if not void)
- [ ] `Return`
- [ ] `HALT` at the end of `main`

### 3.4 Output
- [ ] Add a `__main__` block that prints the instructions for `examples/hello.gnx`, like the other files do. Number each line so you can read the jumps.

### 3.5 Tests
- [ ] `2 + 3` → `PUSH 2, PUSH 3, ADD`
- [ ] `if` / `else` jump targets point at the right instructions
- [ ] `while` jumps back to the condition
- [ ] A non-void call as a statement gets a `POP`
- [ ] `examples/hello.gnx` and `examples/stress_test.gnx` generate without errors

### Done when
- [ ] The printed bytecode for `factorial` matches what you wrote by hand in step 2.

---

## Step 4: GVM (Geonex Virtual Machine)

File: `gvm/gvm.py` (about 250–350 lines). Tests: `tests/test_gvm.py`.

### 4.1 Structure
- [ ] Class `GVM` that takes the dict from codegen.
- [ ] `self.stack`: a Python list (push = `append`, pop = `pop`).
- [ ] `self.globals`: dict of global variables.
- [ ] Frame: function name, instruction index (`ip`), dict of local variables.
- [ ] `self.frames`: list of frames (the call stack).
- [ ] `GVMError` exception for runtime errors.

### 4.2 The main loop
- [ ] `run()`: while running, read the instruction at `ip`, move `ip` forward, then do what the instruction says.
- [ ] One `if` / `elif` per instruction, or a dict from name to method.

### 4.3 Every instruction
- [ ] `PUSH`, `POP`
- [ ] `LOAD_LOCAL`, `STORE_LOCAL`, `LOAD_GLOBAL`, `STORE_GLOBAL`
- [ ] `ADD` (numbers and strings), `SUB`, `MUL`, `NEG`
- [ ] `DIV`, `MOD` with your rounding rule from step 2 and the divide-by-zero error
- [ ] `EQ`, `NE`, `LT`, `GT`, `LE`, `GE`, `NOT`
- [ ] `JUMP`, `JUMP_IF_FALSE`
- [ ] `CALL`: pop the arguments, make a new frame, put parameters in its locals
- [ ] `RETURN`: drop the frame, push the return value (if any) for the caller
- [ ] `PRINT`, `PRINTLN` with Geonex formatting (`true`, not `True`)
- [ ] `HALT`

### 4.4 Runtime errors
- [ ] Division by zero
- [ ] Too-deep recursion (set a limit, e.g. 1000 frames, and give a clear message instead of a Python crash)
- [ ] Unknown instruction (a bug in codegen)

### 4.5 Connect it to `geo.py`
- [ ] `python geo.py check file.gnx` → what it does today (semantic check)
- [ ] `python geo.py run file.gnx` → lexer → parser → semantic → codegen → GVM
- [ ] Catch `GVMError` and print `Runtime error: ...` like the other errors
- [ ] `gvm/gvm.py` gets its own `__main__` that runs `examples/hello.gnx`, like the other files

### 4.6 Tests
- [ ] `println(2 + 3);` prints `5`
- [ ] `println(7 / 2);` prints `3`; `println(7.0 / 2.0);` prints `3.5`
- [ ] `println(true);` prints `true`
- [ ] String joining
- [ ] `if` / `else`, `while`, `for` give the right output
- [ ] Recursion: `factorial(5)` = `120`, `fibonacci(10)` = `55`
- [ ] Globals changed inside a function stay changed
- [ ] `&&` does not run its right side when the left side is false
- [ ] Division by zero gives a clean `Runtime error`
- [ ] Full run of `examples/hello.gnx` matches a saved expected output

### Done when
- [ ] `python geo.py run examples/hello.gnx` prints the right output.

---

## After steps 2–4
- [ ] Update `README.md`, `CHANGELOG.md`, `ROADMAP.md` (tick phases 3–5) and the spec's execution model.
- [ ] Tag the alpha: `git tag v0.1.0-alpha`.
