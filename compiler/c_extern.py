"""`extern` declarations: C functions declared by hand (a mixin of the
Parser, see compiler/parser.py).

```java
extern "m" double cos(double x);
extern "sqlite3" {
    int sqlite3_open(const char *filename, sqlite3 **db);
    int sqlite3_close(sqlite3 *db);
}
```

The string is the library (`"m"` is libm, `"c"` libc, `"sqlite3"`
libsqlite3); the declaration is written in C. The C types become Gexo types
as in compiler/c_imports.py. Function-pointer parameters are written as
`void *`; variadic functions (`...`) and structs by value are errors.
"""

try:
    from compiler import c_imports
except ImportError:
    import c_imports

C_TYPE_TOKENS = ("IDENTIFIER", "INT_TYPE", "FLOAT_TYPE", "BOOL_TYPE", "CHAR_TYPE", "VOID_TYPE",
                 "CONST", "STRING_TYPE")


class ExternParser:
    def is_extern(self):
        token = self.current_token()
        return (token.type == "IDENTIFIER" and token.value == "extern"
                and self.peek(1).type == "STRING")

    def parse_extern(self):
        """`extern "lib" <C declaration>;` or `extern "lib" { ... }`: a list
        of FunctionDefs."""
        keyword = self.current_token()
        self.advance()
        lib_token = self.current_token()
        self.expect("STRING")
        library = lib_token.value
        if not library or any(c in library for c in "\0/\\ "):
            raise self.error_at(
                lib_token, f"`\"{library}\"` is not a C library name", "not a library name",
                'write the library\'s short name, for example `"m"`, `"c"` or `"sqlite3"`',
            )
        nodes = []
        if self.current_token().type != "LBRACE":
            nodes.append(self.parse_c_function(library))
        else:
            open_token = self.current_token()
            self.advance()
            while self.current_token().type not in ("RBRACE", "EOF"):
                nodes.append(self.parse_c_function(library))
            self.expect_closing("RBRACE", open_token, "`extern` block")
        for node in nodes:
            node.library_position = (lib_token.line, lib_token.column, lib_token.length)
        return nodes

    def c_type(self, stop_at_name):
        """C type tokens: (words, stars, first token). With `stop_at_name`,
        stops before an identifier followed by `(` (the function's name)."""
        words, stars, first = [], 0, self.current_token()
        while True:
            token = self.current_token()
            if token.type == "STAR":
                stars += 1
            elif token.type in C_TYPE_TOKENS:
                if stop_at_name and token.type == "IDENTIFIER" and self.peek(1).type == "LPAREN":
                    break
                if stars and token.type == "CONST":
                    pass  # `char *const p`: the pointer itself is const
                elif stars:
                    break
                else:
                    words.append(self.token_text(token))
            else:
                break
            self.advance()
        return words, stars, first

    def c_kind(self, words, stars, param, where):
        try:
            kind = c_imports.manual_kind(words, stars, param)
        except c_imports.Unsupported as why:
            text = " ".join(words) + (" " + "*" * stars if stars else "")
            raise self.error_at(
                where, f"unsupported C type: {why}", f"`{text.strip()}` cannot be used here",
                "Gexo passes `int`-like numbers, `float`/`double`, `bool`, `const char *` "
                "(a string) and pointers (`void *`, `sqlite3 *`, held as a `c.ptr`)",
            )
        if kind == "void" and param:
            raise self.error_at(where, "a C parameter cannot be `void`", "not a parameter type",
                                "for no parameters write `()` or `(void)`")
        return kind

    def parse_c_function(self, library):
        start = self.current_token()
        words, stars, first = self.c_type(True)
        name_token = self.current_token()
        if not words or name_token.type != "IDENTIFIER" or self.peek(1).type != "LPAREN":
            raise self.error_at(
                name_token, "expected a C function declaration", "expected `type name(...)`",
                "for example `double cos(double x);`",
            )
        result = self.c_kind(words, stars, False, first)
        self.advance()
        open_token = self.current_token()
        self.expect("LPAREN")
        params, positions = [], []
        if self.current_token().type == "VOID_TYPE" and self.peek(1).type == "RPAREN":
            self.advance()
        while self.current_token().type != "RPAREN":
            token = self.current_token()
            if token.type == "DOT":
                raise self.error_at(
                    token, "variadic C functions (with `...`) cannot be called from Gexo yet",
                    "not supported yet",
                    "declare a function with fixed parameters instead (for `printf`, use `println`)",
                )
            p_words, p_stars, p_first = self.c_type(False)
            name = None
            if (len(p_words) >= 2 and p_stars == 0 and p_words[-1] not in c_imports.C_WORDS
                    and self.previous.type == "IDENTIFIER"):
                name = p_words.pop()
            elif p_stars and self.current_token().type == "IDENTIFIER":
                name = self.current_token().value
                self.advance()
            if not p_words:
                raise self.error_at(
                    self.current_token(), "expected a C parameter type", "expected a type",
                    "for example `int x` or `const char *name`; a function pointer is `void *`",
                )
            end = self.previous
            params.append((name or f"arg{len(params) + 1}", self.c_kind(p_words, p_stars, True, p_first)))
            positions.append((p_first.line, p_first.column,
                              end.column + end.length - p_first.column if end.line == p_first.line else 1))
            if self.current_token().type == "COMMA":
                self.advance()
            elif self.current_token().type != "RPAREN":
                raise self.error_at(
                    self.current_token(), "expected `,` or `)` in the parameter list", "unexpected here",
                    "function pointer parameters are written as `void *`",
                )
        if len(params) > c_imports.MAX_PARAMS:
            raise self.error_at(
                name_token, f"`{name_token.value}` has {len(params)} parameters; Gexo can call C "
                f"functions with at most {c_imports.MAX_PARAMS}", "too many parameters",
            )
        self.expect_closing("RPAREN", open_token, "parameter list")
        end = self.previous
        self.expect("SEMICOLON")
        text = self.line_text(self.tokens.index(start), ("SEMICOLON",)) if start.line == end.line else None
        node = c_imports.extern_function(name_token.value, library, [], result, params,
                                         line=name_token.line, column=name_token.column, prototype=text)
        node.name_line = name_token.line
        node.name_column = name_token.column
        node.parameter_positions = positions
        node.signature_span = (start.line, start.column, end.line, end.column + 1)
        return self.set_span(node, start.line, start.column)
