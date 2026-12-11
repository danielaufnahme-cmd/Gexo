# Command line

`gexo.py` is the one entry point for checking, building and running Gexo programs.

```text
gexo [check|build|run] <file.gx>
gexo run <file.gxb>
gexo update [--beta]
gexo version
gexo help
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
> `gexo file.gx` with no command is the same as `check`.

### check

```sh
gexo check examples/hello.gx
```

```text
Semantic check passed
functions: {'greet': {'param_types': ['STRING_TYPE'], 'return_type': 'VOID_TYPE'}, ...
global variables: {'language': 'STRING_TYPE', ...
```

The two summary lines list every function with its parameter and return types and every variable declared outside functions. They are long for big programs. (The lines above are shortened.) For a small program:

```sh
gexo check add.gx
```

```text
Semantic check passed
functions: {'add': {'param_types': ['INT_TYPE', 'INT_TYPE'], 'return_type': 'INT_TYPE'}}
global variables: {}
```

### run

```sh
gexo run add.gx
```

```text
5
```

### build

```sh
gexo build add.gx
```

```text
Built add.gxb
```

The output file has the same name as the source with the extension `.gxb`. An existing file with that name is overwritten. The format is described in [How it works](how-it-works.md#the-gxb-file).

```sh
gexo run add.gxb
```

```text
5
```

## Help, version and update

| Command | What it does |
|---|---|
| `help`, `-h`, `--help` | Lists every command and the repository and website links. |
| `version`, `--version` | Prints the version, the channel, the commit and the install folder. |
| `update`, `upgrade` | Updates to the newest release. |
| `update --beta` | Updates to the newest development version (`main`). |

```text
$ gexo version
Gexo 0.1.0
channel: beta
commit:  eb79801
folder:  /home/you/Gexo
```

The channel is `release` when the install is exactly on a release tag (`v0.1.0`), and `beta` otherwise.

### update

A Gexo install is a git clone, so `gexo update` works on that clone:

1. It refuses, and changes nothing, if the clone has uncommitted changes or local commits that are not on `origin`.
2. It fetches from `origin`. `update` checks out the highest `vX.Y.Z` tag. `update --beta` switches to `main` and fast-forwards it.
3. It rebuilds the Rust VM with `cargo`, and reinstalls the Python package if `pyproject.toml` changed.
4. It prints the old and new version.

If there is no release yet, `update` says so and changes nothing; use `update --beta`. If the VM build fails, the old VM binary may still work; fix the error and run the `cargo build --release --manifest-path gvm/Cargo.toml` command shown. Needs `git` and Rust (`cargo`).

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
| `GEXO: no file to compile given` | no arguments. Prints the help text and exits with 1. |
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
gvm/target/release/gvm hello.gxb   # runs a built program on the GVM
```

Run these from the repository root.

Next: [Running and debugging](running-and-debugging.md)
