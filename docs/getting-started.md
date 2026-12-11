# Getting started

Install Geonex, write your first program, and learn the three commands: `check`, `build` and `run`.

## Requirements

- Python 3.9 or newer
- Git

Geonex has no other dependencies. The compiler and the virtual machine are written in Python, so there is nothing to build.

## Install

```sh
git clone https://github.com/danielaufnahme-cmd/Geonex.git
cd Geonex
python geo.py
```

The last command prints the usage text, which shows that everything works:

```text
GEONEX: no file to compile given
Usage: python geo.py [check|build|run] <file.gnx>
       python geo.py run <file.gnxb>
```

> [!NOTE]
> On some systems the command is `python3` instead of `python`. Use whichever starts Python 3.9 or newer.

## Your first program

Create a file named `hello.gnx`:

```java
println("Hello, Geonex!");
```

Geonex source files use the extension `.gnx`. Statements outside any function run from top to bottom, so a one-line file is a complete program.

## Run it

```sh
python geo.py run hello.gnx
```

```text
Hello, Geonex!
```

`run` compiles the file to bytecode and runs it on the Geonex Virtual Machine (GVM).

## Check it

`check` finds errors without running the program. It also lists the functions and global variables it found.

```sh
python geo.py check hello.gnx
```

```text
Semantic check passed
functions: {}
global variables: {}
```

## Build it

`build` compiles the program and saves the bytecode next to the source file.

```sh
python geo.py build hello.gnx
```

```text
Built hello.gnxb
```

Run the saved bytecode. This skips the compile step:

```sh
python geo.py run hello.gnxb
```

```text
Hello, Geonex!
```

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

If you make a mistake, Geonex tells you where:

```java
int x = "hello";
```

```text
Semantic error: Cannot assign STRING_TYPE to variable 'x' of type INT_TYPE at line 1, column 1
```

## Where next

- [Tutorial](tutorial.md) teaches the language step by step.
- [Reference](README.md#language-reference) describes every feature.
- [Command line](cli.md) lists every command and option.

Next: [Tutorial](tutorial.md)
