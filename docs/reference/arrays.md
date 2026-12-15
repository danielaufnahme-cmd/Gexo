# Arrays

An array holds any number of values of one type, in order. Arrays are written like Java's, but they can grow and shrink (`push` and `pop`).

```java
int[] scores = [90, 72, 85];
scores[1] = 75;
scores.push(60);
println(scores);        // [90, 75, 85, 60]
println(len(scores));   // 4
```

## Array types

Write `[]` after a type: `int[]`, `float[]`, `bool[]`, `string[]`, `char[]`. An array of arrays is `int[][]` (and so on, `int[][][]`). Array types work everywhere other types do: variables, globals, parameters and return types.

```java
float[] average(int[][] rows) {
    float[] out = new float[len(rows)];
    for (int i = 0; i < len(rows); i++) {
        int sum = 0;
        for (int x : rows[i]) { sum += x; }
        out[i] = sum * 1.0 / len(rows[i]);
    }
    return out;
}
println(average([[1, 2], [3, 4, 5]]));   // [1.5, 4.0]
```

## Making arrays

| Code | Result |
|---|---|
| `[1, 2, 3]` | an array of these values; all must have the same type |
| `[]` | an empty array; its type comes from where it goes (`int[] xs = [];`) |
| `new int[10]` | 10 zero values: `0`, `0.0`, `false`, `""` or `'\0'` |
| `new int[3][]` | 3 empty `int[]` arrays |

`[]` needs a known type, so `println([]);` is an error ("cannot tell the type of an empty array"). Only the first size of a nested array can be given: write `new int[3][]`, then give each row its own `new int[4]`.

A variable declared without a value holds an empty array: `int[] xs;` is `int[] xs = [];`.

## Elements

| Code | Meaning |
|---|---|
| `xs[i]` | the element at index `i` (the first is at index 0) |
| `xs[i] = v;` | replace it |
| `xs[i] += v;` (also `-=`, `*=`, `/=`, `%=`) | change it; `+=` also joins strings |
| `xs[i]++;`, `xs[i]--;` | add or subtract 1 (int and float) |
| `len(xs)` | the number of elements |
| `xs.push(v);` | add `v` at the end |
| `xs.pop()` | remove the last element and give it |

The index must be an `int`. An index below 0 or at `len(xs)` or above stops the program with a runtime error, in every engine (the interpreters, the JIT and native executables):

```text
error: index 3 is out of bounds for length 3
 --> prog.gx:4:13
  |
4 |     println(xs[i]);
  |             ^^^^^ this index is out of bounds
  |
help: the array has 3 elements: valid indexes are 0 to 2
```

`pop()` on an empty array is a runtime error too (`pop() on an empty array`), and so is a negative size in `new int[n]`. An array can hold at most 268435456 (2^28) elements.

`len` is a built-in function. If a program defines its own function named `len`, that one is used. Arrays have no `.length`; the compiler says to write `len(xs)`. `len` is only for arrays: the length of a string is `strings.len(s)` (after `import strings;`), and inside the `strings` module `len` means that function.

## For-each loops

```java
for (string name : ["Ada", "Linus"]) {
    println("hello " + name);
}
```

The loop variable gets each element in turn. Its type must be the element type. The array expression is read once, and the length on every round: elements pushed inside the loop are visited too, and a `pop()` inside the loop ends it sooner. It works like:

```java
int[] a = xs;
for (int i = 0; i < len(a); i++) {
    int x = a[i];
    // body
}
```

`break` leaves the loop and `continue` goes on with the next element:

```java
for (int x : [3, -1, 4, 0, 5]) {
    if (x < 0) { continue; }
    if (x == 0) { break; }
    print(x);   // 34
}
```

## Arrays are references

An array variable refers to an array; it does not hold a copy. Assignment, parameters, results and globals share the same array, as in Java:

```java
int[] a = [1, 2];
int[] b = a;
b[0] = 9;
println(a);   // [9, 2]

void clear(int[] t) { while (len(t) > 0) { t.pop(); } }
clear(a);
println(b);   // []
```

`==` and `!=` on two arrays of the same type compare *which* array it is, not the elements (like Java's `==`). `a == b` is true above, but `[1] == [1]` is false: those are two arrays. To compare elements, write a loop.

Arrays cannot be added, compared with `<`, or used as a condition.

## Constant arrays

`const` on an array works like Java's `final`: the variable always refers to the same array, but the elements can change.

```java
const int[] LIMITS = [10, 20];
LIMITS[0] = 15;      // fine
LIMITS.push(30);     // fine
LIMITS = [1];        // error: cannot assign to `LIMITS`, because it is a constant
```

## Arrays in modules

A module's array globals and functions are used like any other: `stack.items[0]`, `stack.items.push(5)`, `stack.sum([1, 2])`. `name.method(...)` is a module's function when `name` is an imported module, a method when `name` is an object (see [Classes](classes.md)), and an array method (`push`, `pop`) otherwise.

## Printing

`println(xs)` prints the elements in brackets, separated by `, `:

| Array | Prints |
|---|---|
| `[1, 2, 3]` | `[1, 2, 3]` |
| `[0.5, 2.0]` | `[0.5, 2.0]` (floats as they print alone) |
| `[true, false]` | `[true, false]` |
| `["a", "b c"]` | `["a", "b c"]` (strings in double quotes) |
| `[[1], []]` | `[[1], []]` |

A `char[]` prints its characters between single quotes: `['g', 'x']`. Strings are printed as they are, between double quotes. Gexo strings cannot contain `"` or a line break, so this is never ambiguous.

## Memory

Arrays live on the GVM's heap and are freed by a garbage collector when nothing refers to them any more, so a loop that makes a new array every round does not run out of memory. The collector is a tracing (mark and sweep) collector, so arrays that refer to each other in a circle are freed too. See [How it works](../how-it-works.md#arrays-and-the-garbage-collector).

Next: [Classes](classes.md)
