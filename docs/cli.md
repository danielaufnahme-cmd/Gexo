# Command line

The `gexo` command is the one entry point for checking, building and running Gexo programs. (It runs `gexo.py` from the repository; `python gexo.py` works the same when you have not installed it.)

```text
gexo [check|build|run] <file.gx>
gexo build --native <file.gx>
gexo run <file.gxb>
gexo update [--beta | --alpha | --newest]
gexo get <version>
gexo get --list
gexo pip install <package>
gexo version
gexo help
```

After `./install.sh` the `gexo` command works from any folder. Without installing, run `python gexo.py` from the folder where you cloned Gexo, or give the full path to `gexo.py`.

## Commands

| Command | Input | What it does |
|---|---|---|
| `check` | `file.gx` | Lexes, parses and type-checks. Prints a summary. Nothing runs. |
| `run` | `file.gx` | Compiles to bytecode in memory and runs it. |
| `build` | `file.gx` | Compiles and writes `file.gxb` next to the source. |
| `build --native` | `file.gx` | Compiles to a standalone executable `file` (`file.exe` on Windows) next to the source. |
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

The GVM compiles the program to machine code first (a JIT) and runs that. A program it cannot compile, such as a hand-written `.gxb` file whose types it cannot prove, runs in the GVM's interpreter instead, without a message. The output is the same either way. `GVM_MODE` picks the engine, for testing and timing:

| `GVM_MODE` | Engine |
|---|---|
| not set | machine code if it can, else the fast interpreter, else the checked interpreter |
| `jit` | machine code only. If the program cannot be compiled, it prints why and exits with 1. |
| `interp` | the fast interpreter if it can, else the checked one. No machine code. |
| `fast` | the fast interpreter only (refuses programs it cannot run) |
| `checked` | the checked interpreter: every value's type is checked as it runs |

```sh
GVM_MODE=interp gexo run add.gx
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

### build --native

```sh
gexo build --native add.gx
```

```text
Built add
```

```sh
./add
```

```text
5
```

The executable runs on its own: it needs neither Python nor the GVM, only the system's C library. (A program with `import py.x;` loads the Python that built it while it runs, see [Python imports](reference/python-imports.md); one with `import c.NAME;` loads that C library, see [C libraries](reference/c-imports.md).) It prints what `gexo run` prints. A runtime error is shown as one line with its place, because the executable has no source text: `Runtime error: division by zero at add.gx:3:13`, and the exit code is 1. The GVM compiles the program to machine code and links it with the system's C linker (`cc`, `clang` or `gcc`; on Windows the Visual Studio linker `link.exe`), the same one Rust uses. `GEXO_LINKER=/path/to/linker` picks another one. Without a linker it says what to install; see [Getting started](getting-started.md#build-it). An existing file with the executable's name is overwritten.

## pip

`gexo pip install <package>` installs a Python package for `import py.<module>;` ([Python imports](reference/python-imports.md)). It runs `python -m pip install <package>` with the Python that runs `gexo`, which is the Python Gexo programs use, so the package is where the compiler looks. Any pip command works the same way: `gexo pip list`, `gexo pip uninstall numpy`, `gexo pip install --upgrade numpy`. The exit code is pip's.

## Help, version and update

| Command | What it does |
|---|---|
| `help`, `-h`, `--help` | Lists every command and the repository and website links. |
| `version`, `--version` | Prints the version with its channel, the tag, the commit and the install folder. |
| `update`, `upgrade` | Updates to the newest **release**. |
| `update --beta` | Updates to the newest **beta or release**, whichever has the higher number. |
| `update --alpha` | Updates to the newest published version of any kind. |
| `update --newest` | Updates to the newest code on `main`, even if it is not published as a version yet. |
| `get <version>` | Switches to exactly that version, older or newer, for example `gexo get 0.0.15`. |
| `get --list` | Lists every published version, newest first. |

```text
$ gexo version
Gexo 0.0.15 (alpha)
tag:     none (development code, not a published version)
commit:  d2e75b4
folder:  /home/you/Gexo
```

On a published version the tag line shows the tag, for example `tag:     v0.0.15`.

### Versions

A version has three numbers, `X.Y.Z`, and each is between 0 and 99. The numbers say how finished Gexo is:

| Version | Channel | Meaning |
|---|---|---|
| `0.0.1` to `0.0.99` | alpha | early, things change often |
| `0.1.0` to `0.99.99` | beta | most things work, still changing |
| `1.0.0` and up | release | stable |

Numbers may skip (`0.0.1` then `0.0.3`), but never go past 99: after `0.0.99` comes `0.1.0`. A published version is a git tag such as `v0.0.15` on GitHub. `tag: none` in `gexo version` means you have development code from `main` that is not a published version.

### update and get

A Gexo install is a git clone, so `update` and `get` work on that clone with git. No server is involved; everything comes from GitHub.

1. They refuse, and change nothing, if the clone has uncommitted changes or local commits that are not on `origin`.
2. They fetch the versions from `origin`, then switch to the chosen tag (or, for `update --newest`, to `main`).
3. They rebuild the Rust VM with `cargo` (about a minute), and reinstall the Python package if `pyproject.toml` changed.
4. They print the old and the new version.

If no version of the wanted kind exists yet, `update` says so, changes nothing and suggests another option. `get` with a version that does not exist points to `gexo get --list`. If the VM build fails, the old VM binary may still work; fix the error and run the `cargo build --release --manifest-path gvm/Cargo.toml` command shown. Needs `git` and Rust (`cargo`).

## Exit codes

| Code | Meaning |
|---|---|
| `0` | success |
| `1` | any error, including syntax, semantic and runtime errors |

## Error messages

| Output | Meaning |
|---|---|
| `error: ...` with `-->`, the source line and a caret | a syntax, semantic or runtime error. See [Errors](reference/errors.md). |
| `Runtime error: ... at prog.gx:3:14` | a runtime error without the source: running a `.gxb` file with `gvm` directly, or an executable from `build --native`. |
| `GEXO: file 'x' not found` | the file does not exist |
| `GEXO: no file to compile given` | no arguments. Prints the help text and exits with 1. |
| `Runtime error: 'x' is not a valid .gxb file` | the file is not Gexo bytecode |
| `Runtime error: 'x' has bytecode version N, but this GVM runs version 7; build it again` | the file was built by a different version |
| `GEXO: no C linker found ...` | `build --native` needs a C linker. The message says what to install. |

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

## Easter eggs

Gexo hides three small extras for curious programmers. None of them ever run by accident: each one only happens when you ask for it on purpose.

- `import gexo.zen;` prints the Zen of Gexo, a few short principles behind the language. The `gexo.` name is reserved for official modules, so no package can ever take it.
- `gexo coffee` is a hidden command that prints a cup of coffee and reminds you to take a break. Even compilers think you deserve one.
- `gexo --origin` tells the story of how Gexo began: as Geonex in 2026, a one-person project that grew into its own language.

They only print text. They never change your files, use the network or touch how your programs run.
