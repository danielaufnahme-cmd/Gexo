# Comments

Comments are notes for people. The compiler ignores them.

- `// ...` runs to the end of the line.
- `/* ... */` can span many lines.

```java
// A one-line comment
int x = 1; // after code

/*
   A longer comment
   over several lines.
*/
println(x);
```

```text
1
```

Comment markers inside a string are just text:

```java
println("not // a comment");
```

```text
not // a comment
```

Block comments do not nest.

Next: [Errors](errors.md)
