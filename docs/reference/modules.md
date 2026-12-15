# Modules

A program can be split over several files, and use the
[standard library](stdlib.md). Both work with `import`.

```java
import math;          // the standard module math
import utils;         // utils.gx, next to this file
import lib.shapes;    // lib/shapes.gx, below this file's folder

println(utils.add(1, 2));
println(math.PI);
println(shapes.area(3));
```

## Importing

- `import name;` loads the standard module `name` if there is one, else the
  file `name.gx` in the same folder as the file that imports it.
- `import a.b.c;` loads `a/b/c.gx`, relative to the importing file's folder.
  The standard library has no nested modules yet.
- Imports come first in a file, before any other code. `import` inside a
  function or block is an error.
- A module may import other modules. Each module is loaded once, however many
  files import it. An import cycle (`a` imports `b`, `b` imports `a`) is an
  error that shows the chain: ``import cycle: `a` -> `b` -> `a` ``.
- `import gexo.zen;` still prints the Zen of Gexo. Names that start with
  `gexo.` are kept for official modules.
- `import c.name;` loads a C library, such as `import c.sqlite3;` or
  `import c.m;`: see [C libraries](c-imports.md).
- `import py.name;` imports a Python module, see
  [Python imports](python-imports.md).

## Using a module

Everything at the top level of a module can be used, with the module's
name in front: the last part of the import path.

```java
import lib.shapes;
println(shapes.area(2));   // a function
println(shapes.NAME);      // a global variable
```

- A module's global variables can be read from outside, but only changed
  by the module's own functions. `shapes.NAME = "x";` is an error.
- Inside a module, its own functions and globals are used without the
  prefix, as usual.
- Two modules may have functions and globals with the same names; they never
  clash, because outside their file they are always written with the module
  name.
- Two imports with the same last name (`import a.utils;` and
  `import b.utils;`) are an error: rename one of the files.
- There is no `private` yet: everything at a module's top level is visible.

## When module code runs

Top-level code in a module (variable declarations, `println`, ...) runs
once, at the first `import` of that module, before the code of the file that
imports it. Modules run in the order they are imported; a module's own
imports run before it.

```java
// main.gx
import a;
println("main");

// a.gx
println("a");
```

prints `a`, then `main`.

## Standard modules and your own files

The standard modules (`math`, `strings`, `files`, `io`) always win. A file of
yours with the same name (`math.gx` next to a file that has `import math;`)
is an error, so it is never unclear which one runs:

```text
error: `math` is a standard module, and there is also a file `math.gx`
 --> main.gx:1:8
  |
1 | import math;
  |        ^^^^ two modules with this name
```

Rename your file (`mymath.gx`) to use it.

## Errors

Compile errors in an imported file name that file:

```text
error: mismatched types: `lib.shapes.area` returns an int, but this is a string
 --> lib/shapes.gx:2:12
  |
2 |     return "big";
  |            ^^^^^ this is a string
```

Runtime errors do too, and so does each call in the list of calls that led
there:

```text
error: division by zero
 --> calc.gx:2:16
  |
2 |     return a / b;
  |                ^ this is 0
  |
note: called from `calc.deep` at calc.gx:6:12
note: called from `main` at main.gx:3:9
```

## Building

`gexo build file.gx` and `gexo build --native file.gx` put the program and
all the modules it uses into one `.gxb` file or one executable. The module
files are not needed to run it. Functions of a module that the program never
calls are left out.
