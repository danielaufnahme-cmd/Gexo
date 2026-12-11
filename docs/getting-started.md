# Getting started

Install Gexo, write your first program, and learn the three commands: `check`, `build` and `run`.

## Requirements

- Python 3.9 or newer
- Git

Gexo has no other dependencies. The compiler and the virtual machine are written in Python, so there is nothing to build.

## Install

```sh
git clone https://github.com/danielaufnahme-cmd/Gexo.git
cd Gexo
python gexo.py
```

The last command prints the usage text, which shows that everything works:

```text
GEXO: no file to compile given
Usage: python gexo.py [check|build|run] <file.gx>
       python gexo.py run <file.gxb>
```

> [!NOTE]
> On some systems the command is `python3` instead of `python`. Use whichever starts Python 3.9 or newer.

## Your first program

Create a file named `hello.gx`:

```java
println("Hello, Gexo!");
```

Gexo source files use the extension `.gx`. Statements outside any function run from top to bottom, so a one-line file is a complete program.

## Run it

```sh
python gexo.py run hello.gx
```

```text
Hello, Gexo!
```

`run` compiles the file to bytecode and runs it on the Gexo Virtual Machine (GVM).

## Check it

`check` finds errors without running the program. It also lists the functions and global variables it found.

```sh
python gexo.py check hello.gx
```

```text
Semantic check passed
functions: {}
global variables: {}
```

## Build it

`build` compiles the program and saves the bytecode next to the source file.

```sh
python gexo.py build hello.gx
```

```text
Built hello.gxb
```

Run the saved bytecode. This skips the compile step:

```sh
python gexo.py run hello.gxb
```

```text
Hello, Gexo!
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

If you make a mistake, Gexo tells you where:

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
