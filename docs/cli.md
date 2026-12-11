# Command line

`geo.py` is the one entry point for checking, building and running Geonex programs.

```text
python geo.py [check|build|run] <file.gnx>
python geo.py run <file.gnxb>
```

Run it from the folder where you cloned Geonex, or give the full path to `geo.py`.

## Commands

| Command | Input | What it does |
|---|---|---|
| `check` | `file.gnx` | Lexes, parses and type-checks. Prints a summary. Nothing runs. |
| `run` | `file.gnx` | Compiles to bytecode in memory and runs it. |
| `build` | `file.gnx` | Compiles and writes `file.gnxb` next to the source. |
| `run` | `file.gnxb` | Runs saved bytecode. No compile step. |

`run` chooses by file name: a name ending in `.gnxb` is loaded as bytecode, anything else is compiled as source.

> [!NOTE]
> `python geo.py file.gnx` with no command is the same as `check`.

### check

```sh
python geo.py check examples/hello.gnx
```

```text
Semantic check passed
functions: {'greet': {'param_types': ['STRING_TYPE'], 'return_type': 'VOID_TYPE'}, ...
global variables: {'language': 'STRING_TYPE', ...
```

The two summary lines list every function with its parameter and return types and every variable declared outside functions. They are long for big programs. (The lines above are shortened.) For a small program:

```sh
python geo.py check add.gnx
```

```text
Semantic check passed
functions: {'add': {'param_types': ['INT_TYPE', 'INT_TYPE'], 'return_type': 'INT_TYPE'}}
global variables: {}
```

### run

```sh
python geo.py run add.gnx
```

```text
5
```

### build

```sh
python geo.py build add.gnx
```

```text
Built add.gnxb
```

The output file has the same name as the source with the extension `.gnxb`. An existing file with that name is overwritten. The format is described in [How it works](how-it-works.md#the-gnxb-file).

```sh
python geo.py run add.gnxb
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
| `GEONEX: file 'x' not found` | the file does not exist |
| `GEONEX: no file to compile given` | no arguments. Prints the usage text. |
| `Runtime error: 'x' is not a valid .gnxb file` | the file is not Geonex bytecode |
| `Runtime error: 'x' has bytecode version N, but this GVM runs version 2; build it again` | the file was built by a different version |

If you pass a file name that does not end in `.gnxb`, it is read as source code. A file named `b1.txt` that does not exist gives `file 'b1.txt' not found`.

## Running one stage alone

Each stage of the compiler can be run on its own. Each one processes `examples/hello.gnx` and prints what it produced. This is for people working on the compiler. See [How it works](how-it-works.md).

```sh
python compiler/lexer.py       # tokens
python compiler/parser.py      # statements of the AST
python compiler/semantic.py    # semantic check summary
python compiler/codegen.py     # bytecode listing
python gvm/gvm.py              # runs the example on the GVM
```

Run these from the repository root.

Next: [How it works](how-it-works.md)
