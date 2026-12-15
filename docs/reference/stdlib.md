# The standard library

Four modules come with Gexo. Import them by name (see [modules](modules.md)):

```java
import math;
import strings;
import files;
import io;
```

Gexo has no overloading (two functions with one name), so functions for
floats have their own names: `math.abs` is for ints, `math.fabs` for floats.
Ints and floats are never turned into each other by themselves; use
`math.to_float` and `math.to_int`.

The standard library is written in Gexo (`std/*.gx`). Functions marked
*built in* are provided by the GVM.

## math

| Name | What it is |
|---|---|
| `float PI`, `float E` | 3.141592653589793 and 2.718281828459045 |
| `int abs(int x)`, `float fabs(float x)` | `x` without its sign. `math.abs` of the smallest int is an `integer overflow`. |
| `int min(int a, int b)`, `int max(int a, int b)` | the smaller / bigger one |
| `float fmin(float a, float b)`, `float fmax(float a, float b)` | the same for floats |
| `int clamp(int x, int low, int high)`, `float fclamp(...)` | `x`, moved into `low .. high` |
| `int pow(int base, int exponent)` | `base` to the power `exponent` (built in). A negative exponent or a result too big for an int is a runtime error. |
| `float fpow(float x, float y)` | `x` to the power `y` (built in) |
| `float sqrt(float x)` | square root; `nan` for a negative `x` (built in) |
| `float floor(float x)`, `float ceil(float x)` | rounded down / up, still a float (built in) |
| `float round(float x)` | rounded to the nearest whole number, halves away from zero (`2.5` → `3.0`) (built in) |
| `float sin(float x)`, `cos`, `tan` | angles in radians (built in) |
| `float log(float x)`, `float exp(float x)` | natural logarithm, e to the power `x` (built in) |
| `int to_int(float x)` | `x` without its fraction (`-2.7` → `-2`). `nan`, infinity or a value too big for an int is a runtime error. (built in) |
| `float to_float(int x)` | `x` as a float (built in) |

```java
import math;
float r = 2.0;
println(math.PI * math.fpow(r, 2.0));    // 12.566370614359172
println(math.to_int(math.round(2.5)));   // 3
```

## strings

Positions and lengths count characters (Unicode code points), not bytes:
`strings.len("héllo")` is 5. Positions start at 0.

| Name | What it is |
|---|---|
| `int len(string s)` | the number of characters |
| `string upper(string s)`, `string lower(string s)` | in upper / lower case (all of Unicode: `"straße"` → `"STRASSE"`) |
| `string trim(string s)` | without spaces, tabs and line breaks at the start and end |
| `bool contains(string s, string part)` | whether `part` is in `s` |
| `bool starts_with(string s, string part)`, `ends_with` | whether `s` starts / ends with `part` |
| `int index_of(string s, string part)` | where `part` first starts in `s`, or `-1` |
| `string substring(string s, int start, int end)` | the characters from `start` up to, not including, `end`. Out of range (or `start > end`) is a runtime error. |
| `string replace(string s, string old, string with)` | every `old` in `s` replaced by `with`. An empty `old` is a runtime error. |
| `string repeat(string s, int count)` | `s`, `count` times (`""` for 0 or less) |
| `int to_int(string s)` | the int written in `s` (spaces around it are fine). Anything else is a runtime error: `cannot turn "12a" into an int`. |
| `float to_float(string s)` | the same for a float (`"2.5"`, `"1e3"`, `"7"`) |
| `string from_int(int x)`, `from_float(float x)`, `from_bool(bool x)` | the value as text, exactly as `println` writes it |

```java
import strings;
string name = strings.trim("  Ada  ");
println(strings.upper(name) + " has " + strings.from_int(strings.len(name)) + " letters");
```

## files

Paths are relative to the folder the program runs in. Text is UTF-8.
Every failure is a runtime error that names the file and the reason:
`cannot read "notes.txt": file not found`.

| Name | What it is |
|---|---|
| `string read(string path)` | the whole file |
| `void write(string path, string text)` | makes or replaces the file |
| `void append(string path, string text)` | adds `text` at the end (makes the file if it is not there) |
| `bool exists(string path)` | whether the file or folder is there |

```java
import files;
if (!files.exists("log.txt")) {
    files.write("log.txt", "start\n");
}
files.append("log.txt", "one more line\n");
print(files.read("log.txt"));
```

In the playground there are no files: these stop the program with
`files are not available in the playground`.

## io

| Name | What it is |
|---|---|
| `string read_line()` | the next line typed in (standard input), without its line break. At the end of the input: `""`. |
| `bool at_end()` | whether the last `read_line()` found no more input |

What was printed before is shown before `read_line` waits, so a question
without a line break works:

```java
import io;
import strings;
print("How old are you? ");
int age = strings.to_int(io.read_line());
println("Next year you will be " + strings.from_int(age + 1));
```

To read every line, check `at_end()` after each `read_line()`:

```java
string line = io.read_line();
while (!io.at_end()) {
    println(line);
    line = io.read_line();
}
```

The playground has no input: `read_line` stops the program with
`reading input is not available in the playground`.

## Not there yet

Functions that need arrays or `char` come later: splitting a string,
the characters of a string, reading all lines of a file at once.

For anything else, a C library may already have it: `import c.m;`,
`import c.libc;` or `import c.sqlite3;` call C functions directly, see
[C libraries](c-imports.md).
