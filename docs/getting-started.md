# Getting started

Install Gexo, write your first program, and learn the three commands: `check`, `build` and `run`.

Try Gexo in your browser: https://getgexo.dev/playground/ (in progress).

## Requirements

- [Git](https://git-scm.com/downloads)
- [Python](https://www.python.org/downloads/) 3.9 or newer, for the compiler
- [Rust](https://rustup.rs), to build the GVM (the virtual machine)
- Only for `gexo build --native`: a C linker, the same one Rust needs (see [Build it](#build-it))

Gexo has no other dependencies. The compiler is written in Python. The GVM is written in Rust, and the setup below builds it for you.

## Install

Copy the two commands for your system and run them in a terminal. The first downloads Gexo, the second sets up the `gexo` command.

### macOS

```sh
git clone https://github.com/danielaufnahme-cmd/Gexo.git && cd Gexo
./install.sh
```

### Linux

```sh
git clone https://github.com/danielaufnahme-cmd/Gexo.git && cd Gexo
./install.sh
```

### Windows

```powershell
git clone https://github.com/danielaufnahme-cmd/Gexo.git; cd Gexo
powershell -ExecutionPolicy Bypass -File install.ps1
```

The setup makes a private Python environment in a `.gexo` folder in your home folder, installs Gexo into it and adds the `gexo` command to your `PATH`. It does not change your system Python. When it is done, **open a new terminal** so it finds the command.

### Check that it works

```sh
gexo
```

This prints the usage text:

```text
GEXO: no file to compile given
Usage: gexo <command> [file]

Commands:
  check <file.gx>      lex, parse and type-check a program (nothing runs)
  build <file.gx>      compile to bytecode and write file.gxb
  build --native <file.gx>
                       compile to a standalone executable (needs a C linker)
  run <file.gx>        compile and run a program (as machine code when it can)
  run <file.gxb>       run saved bytecode
  update               update to the newest release (alias: upgrade)
  update --beta        ... to the newest beta or release
  update --alpha       ... to the newest published version of any kind
  update --newest      ... to the newest code on GitHub, even unpublished
  get <version>        switch to exactly that version, e.g. gexo get 0.0.15
  get --list           show all versions you can get
  version              show version, channel, commit and install folder
  help                 show this help

Repository: https://github.com/danielaufnahme-cmd/Gexo
Website:    https://getgexo.dev
```

### Without installing

You can also run Gexo straight from the cloned folder, without the setup. Use `python gexo.py` wherever these docs say `gexo`:

```sh
python gexo.py run hello.gx
```

On some systems the command is `python3` instead of `python`.

### Updating and removing

To update to the newest release:

```sh
gexo update
```

Gexo is in alpha right now, so there is no release yet. Use one of these instead:

```sh
gexo update --alpha       # the newest published version
gexo update --newest      # the newest code, even unpublished (may be unstable)
gexo get 0.0.1            # exactly this version, also to go back
gexo get --list           # every version you can get
```

`gexo version` shows which one you have. Versions are explained in [Command line](cli.md#versions). The update also rebuilds the VM, so Rust must be installed. It refuses to run, and changes nothing, if your clone has uncommitted changes or local commits that are not on GitHub. See [Command line](cli.md#update-and-get).

To remove Gexo, delete the `.gexo` folder in your home folder:

```sh
rm -rf ~/.gexo ~/.local/bin/gexo        # macOS and Linux
```

On Windows, delete `%USERPROFILE%\.gexo` and remove `%USERPROFILE%\.gexo\bin` from your user `PATH` (Settings → search "environment variables").

## Your first program

Create a file named `hello.gx`:

```java
println("Hello, Gexo!");
```

Gexo source files use the extension `.gx`. Statements outside any function run from top to bottom, so a one-line file is a complete program.

## Run it

```sh
gexo run hello.gx
```

```text
Hello, Gexo!
```

`run` compiles the file to bytecode and runs it on the Gexo Virtual Machine (GVM).

## Check it

`check` finds errors without running the program. It also lists the functions and global variables it found.

```sh
gexo check hello.gx
```

```text
Semantic check passed
functions: {}
global variables: {}
```

## Build it

`build` compiles the program and saves the bytecode next to the source file.

```sh
gexo build hello.gx
```

```text
Built hello.gxb
```

Run the saved bytecode. This skips the compile step:

```sh
gexo run hello.gxb
```

```text
Hello, Gexo!
```

Or build a standalone executable, which runs without Gexo:

```sh
gexo build --native hello.gx
./hello
```

```text
Built hello
Hello, Gexo!
```

On Windows the file is `hello.exe`; run it with `.\hello.exe`. This needs a C linker, the same one Rust already needs: on macOS it comes with the Xcode Command Line Tools (`xcode-select --install`), on Windows with the Visual Studio Build Tools (the Rust installer offers them), and on Linux with `gcc` or `clang` (`sudo apt install gcc`, `sudo pacman -S gcc`). If you installed Rust, you most likely have it already.

## A slightly bigger program

```java
int square(int n) {
    return n * n;
}

for (int i = 1; i <= 3; i++) {
    println(square(i));
}
```

```text
1
4
9
```

If you make a mistake, Gexo tells you where:

```java
int x = "hello";
```

```text
error: mismatched types: `x` is declared as int, but the value is a string
 --> prog.gx:1:9
  |
1 | int x = "hello";
  |         ^^^^^^^ this is a string
  |
help: use an int value, for example `int x = 5;`
```

## Where next

- [Tutorial](tutorial.md) teaches the language step by step.
- [Reference](README.md#language-reference) describes every feature.
- [Command line](cli.md) lists every command and option.

Next: [Tutorial](tutorial.md)
