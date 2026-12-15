# C libraries

A Gexo program can call functions from C libraries such as libm, libc and
SQLite. You write no glue code: `import c.NAME;` finds the library and reads
its header, so every function in it can be called right away.

```java
import c.m;
import c.libc;

println(m.cos(0.5));
println(m.pow(2.0, 10.0));
println(libc.strlen("héllo"));
println(libc.getenv("HOME"));
```

```text
0.8775825618903728
1024.0
6
/home/ada
```

C functions work the same way in every engine: the checked and fast
interpreters, the JIT and native executables (`gexo build --native`). They
do not work in the [playground](https://getgexo.dev/playground/): there, an
import of a C library is the compile error
`C libraries are not available in the playground`.

## Importing a library

```java
import c.sqlite3;     // libsqlite3 and sqlite3.h
import c.m;           // libm and math.h
import c.libc;        // libc: stdlib.h, string.h, stdio.h, ctype.h, time.h
import c.zlib;        // libz and zlib.h
import c.png;         // any other library: libpng and png.h
```

- After `import c.NAME;` the library is the module `NAME`. Its functions keep
  their full C names: `sqlite3.sqlite3_open(...)`, `m.cos(...)`.
- Number constants from the header's `#define`s come too: `m.M_PI`,
  `sqlite3.SQLITE_ROW`, `libc.EOF`. Only the ones the program uses are
  compiled in.
- Gexo finds the library file itself (`libsqlite3.so`, `libsqlite3.dylib` or
  `sqlite3.dll`) and reads the header with the C compiler's preprocessor
  (`cc -E`, which comes with `gcc` or `clang`). Reading a header takes a few
  hundredths of a second.
- Without a C compiler, Gexo uses its own bindings for `m`, `libc` and
  `sqlite3` (`std/c/*.gx`): the common functions and constants. For other
  libraries, install a C compiler or write the declarations yourself (below).
- Every `import c.NAME;` also gives the module `c` with the pointer helpers
  (below). `import c;` gives only those.
- A module that calls C functions imports the library itself; `c` modules are
  not passed on through other modules.

## Declaring functions yourself

`extern` declares C functions with their C declaration, one at a time or in a
block. The library is named as for `import c.NAME;` (`"m"`, `"c"`,
`"sqlite3"`):

```java
extern "m" double cbrt(double x);

extern "c" {
    unsigned long strlen(const char *s);
    int strcmp(const char *a, const char *b);
    char *getenv(const char *name);
}

println(cbrt(27.0));
println(strcmp("a", "b") < 0);
```

The function is then called by its C name, like a Gexo function. This works
for any library, also without a C compiler. The declaration is checked: the
library must be installed and must have the function.

## Types

| C type | Gexo type | Notes |
|---|---|---|
| `char`, `short`, `int`, `long`, `long long`, `size_t`, `int32_t`, ... (signed or unsigned) | `int` | An argument that does not fit the C type is a runtime error. A result that does not fit an `int` (an `unsigned long long` above 9223372036854775807) is a runtime error too. |
| `float`, `double` | `float` | A `float` argument is rounded to 32 bits. |
| `bool`, `_Bool` | `bool` | |
| `const char *` (parameter) | `string` | C gets a NUL-terminated copy that lives until the call returns. A string with a `'\0'` in it is a runtime error. |
| `char *` (result) | `string` | The text is copied into a Gexo string. A `NULL` result is the empty string `""`. Bytes that are not UTF-8 become `�`. Gexo does not free the C text: if the library says the caller must free it, take it as a `c.ptr` with your own `extern` declaration, read it with `c.string_at` and free it with the library's function. |
| `char *` (parameter, no `const`) | `c.ptr` | C may write into it, so it is not a string. |
| any other pointer: `void *`, `sqlite3 *`, `sqlite3 **`, `FILE *`, function pointers | `c.ptr` | An address. `null` is the C `NULL`. |
| `enum` | `int` | |
| `void` (result) | `void` | |

A `c.ptr` can be stored in variables, fields and arrays, passed, returned,
and compared with `==` and `!=` (also with `null`). It cannot be printed or
used in maths.

These are not supported, and calling such a function is a compile error that
says why (the rest of the library still works):

- structs and unions by value (`div_t div(int, int)`); pointers to them are
  fine
- `long double` and complex numbers
- variadic functions (`printf(const char *, ...)`): declare a fixed version
  with `extern` if the library has one (`vprintf` needs a `va_list`, which is
  not supported either), or write a small C wrapper
- more than 8 parameters
- callbacks written in Gexo: a function pointer parameter takes only a C
  function's address (a `c.ptr`) or `null`

## Pointer helpers

C functions often return a value through a pointer (an out-parameter), like
`int sqlite3_open(const char *filename, sqlite3 **db)`. A box is one pointer
in C memory for that:

| Function | What it does |
|---|---|
| `c.box()` | a new box (a `c.ptr`), holding `NULL` |
| `c.unbox(box)` | the pointer in the box (runtime error if `box` is `null`) |
| `c.free(p)` | frees memory from `c.box()` or C's `malloc` (`null` is fine) |
| `c.string_at(p)` | a copy of the C string at `p` (runtime error if `p` is `null`) |

## Example: SQLite

```java
import c.sqlite3;

void run(c.ptr db, string sql) {
    if (sqlite3.sqlite3_exec(db, sql, null, null, null) != sqlite3.SQLITE_OK) {
        println("error: " + sqlite3.sqlite3_errmsg(db));
    }
}

c.ptr box = c.box();
sqlite3.sqlite3_open(":memory:", box);
c.ptr db = c.unbox(box);

run(db, "CREATE TABLE people (name TEXT, age INTEGER)");
run(db, "INSERT INTO people VALUES ('Ada', 36), ('Linus', 54), ('Grace', 85)");

sqlite3.sqlite3_prepare_v2(db, "SELECT name, age FROM people ORDER BY age", -1, box, null);
c.ptr rows = c.unbox(box);
while (sqlite3.sqlite3_step(rows) == sqlite3.SQLITE_ROW) {
    print(sqlite3.sqlite3_column_text(rows, 0) + " is ");
    println(sqlite3.sqlite3_column_int(rows, 1));
}
sqlite3.sqlite3_finalize(rows);
sqlite3.sqlite3_close(db);
c.free(box);
```

```text
Ada is 36
Linus is 54
Grace is 85
```

This is `examples/c_sqlite.gx`. `gexo build --native examples/c_sqlite.gx`
makes an executable that loads libsqlite3 when it starts calling it: it is
not linked to it, so it builds anywhere and runs where SQLite is installed.

## Errors

A library that is not installed is a compile error with the command that
installs it on your system:

```text
error: cannot find the C library `sqlite3`
 --> app.gx:1:8
  |
1 | import c.sqlite3;
  |        ^^^^^^^^^ not installed
  = note: on other systems: Debian/Ubuntu: `sudo apt install libsqlite3-dev`, Fedora: `sudo dnf install sqlite-devel`, macOS: `brew install sqlite`
  |
help: install it with `sudo pacman -S sqlite`
```

On Windows the help says where to get the `.dll` (for SQLite, the
"Precompiled Binaries for Windows" on sqlite.org) and to put it next to the
program or in a folder on `PATH`.

Other compile errors:

- a misspelled function: ``the module `sqlite3` has no function `sqlite3_opn` ``
  with ``help: did you mean `sqlite3.sqlite3_open`?``; a short name like
  `sqlite3.open` suggests the full C name
- a function Gexo cannot call: ``Gexo cannot call the C function `printf`:
  it takes a variable number of arguments (`...`)``, with the C declaration
  as a note
- an unsupported type in `extern`: ``unsupported C type: `long double` ``
- an `extern` function the library does not have: ``the C library `m` has no
  function `coss` ``
- wrong argument types, as for Gexo functions; the note shows the C
  declaration

Runtime errors (with the place and a help line, in every engine):

- `5000000000 does not fit in the C type `int``
- ``the C function returned the `unsigned long long` 18446744073709551615, which is too big for an int``
- `a string passed to a C function cannot contain the character '\0'`
- ``cannot load the C library `sqlite3` (tried libsqlite3.so.0, ...)``: a
  `.gxb` file or executable run where the library is missing. The library is
  loaded at the first call of one of its functions, so the program runs until
  then.
- ``the C library `sqlite3` has no function `...` ``: an older library than
  the one the program was built with
- `c.unbox got a null pointer`, `c.string_at got a null pointer`

A C function that crashes (a bad pointer, a use after `sqlite3_close`) stops
the program like it would stop a C program: Gexo cannot check what C code
does with memory.

## Environment variables

| Variable | Effect |
|---|---|
| `CC` | the C compiler used to read headers (default: `cc`, `gcc`, then `clang`) |
| `GEXO_C_NO_HEADERS=1` | do not read headers; use only the shipped bindings in `std/c/` |
| `GEXO_OS` | the system the install help is for (`arch`, `debian`, `fedora`, `macos`, `windows`, ...) |
