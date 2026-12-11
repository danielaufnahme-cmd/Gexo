# Command line

`gexo.py` is the one entry point for checking, building and running Gexo programs.

```text
python gexo.py [check|build|run] <file.gx>
python gexo.py run <file.gxb>
```

Run it from the folder where you cloned Gexo, or give the full path to `gexo.py`.

## Commands

| Command | Input | What it does |
|---|---|---|
| `check` | `file.gx` | Lexes, parses and type-checks. Prints a summary. Nothing runs. |
| `run` | `file.gx` | Compiles to bytecode in memory and runs it. |
| `build` | `file.gx` | Compiles and writes `file.gxb` next to the source. |
| `run` | `file.gxb` | Runs saved bytecode. No compile step. |

`run` chooses by file name: a name ending in `.gxb` is loaded as bytecode, anything else is compiled as source.

> [!NOTE]
> `python gexo.py file.gx` with no command is the same as `check`.

### check

```sh
python gexo.py check examples/hello.gx
```

```text
Semantic check passed
functions: {'greet': {'param_types': ['STRING_TYPE'], 'return_type': 'VOID_TYPE'}, ...
global variables: {'language': 'STRING_TYPE', ...
```

The two summary lines list every function with its parameter and return types and every variable declared outside functions. They are long for big programs. (The lines above are shortened.) For a small program:

```sh
python gexo.py check add.gx
```

```text
Semantic check passed
functions: {'add': {'param_types': ['INT_TYPE', 'INT_TYPE'], 'return_type': 'INT_TYPE'}}
global variables: {}
```

### run

```sh
python gexo.py run add.gx
```

```text
5
```

### build

```sh
python gexo.py build add.gx
```

```text
Built add.gxb
```

The output file has the same name as the source with the extension `.gxb`. An existing file with that name is overwritten. The format is described in [How it works](how-it-works.md#the-gxb-file).

```sh
python gexo.py run add.gxb
```

```text
5
```

## Exit codes

| Code | Meaning |
|---|---|
| `0` | success |
| `1` | any error, including syntax, semantic and runtime errors |

## Error messages

| Output | Meaning |
|---|---|
| `Syntax error: ...` | invalid code. See [Errors](reference/errors.md). |
| `Semantic error: ...` | rule violation. |
| `Runtime error: ...` | failure while running. |
| `GEXO: file 'x' not found` | the file does not exist |
| `GEXO: no file to compile given` | no arguments. Prints the usage text. |
| `Runtime error: 'x' is not a valid .gxb file` | the file is not Gexo bytecode |
| `Runtime error: 'x' has bytecode version N, but this GVM runs version 3; build it again` | the file was built by a different version |

If you pass a file name that does not end in `.gxb`, it is read as source code. A file named `b1.txt` that does not exist gives `file 'b1.txt' not found`.

## Running one stage alone

Each stage of the compiler can be run on its own. Each one processes `examples/hello.gx` and prints what it produced. This is for people working on the compiler. See [How it works](how-it-works.md).

```sh
python compiler/lexer.py       # tokens
python compiler/parser.py      # statements of the AST
python compiler/semantic.py    # semantic check summary
python compiler/codegen.py     # bytecode listing
python gvm/gvm.py              # runs the example on the GVM
```

Run these from the repository root.

Next: [Running and debugging](running-and-debugging.md)
