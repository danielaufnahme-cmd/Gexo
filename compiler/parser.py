try:
    from compiler.ast_nodes import (
        Assignment,
        BinaryOp,
        Break,
        Continue,
        For,
        FunctionCall,
        FunctionDef,
        Identifier,
        If,
        Import,
        Increment,
        Literal,
        Print,
        Program,
        Return,
        UnaryOp,
        VariableDeclaration,
        While,
        format_expression,
        print_statement,
    )
    from compiler.diagnostics import Diagnostic, Note, make_error
except ImportError:
    from ast_nodes import (
        Assignment,
        BinaryOp,
        Break,
        Continue,
        For,
        FunctionCall,
        FunctionDef,
        Identifier,
        If,
        Import,
        Increment,
        Literal,
        Print,
        Program,
        Return,
        UnaryOp,
        VariableDeclaration,
        While,
        format_expression,
        print_statement,
    )
    from diagnostics import Diagnostic, Note, make_error


expected = [
    "GLOBAL",
    "STRING_TYPE",
    "INT_TYPE",
    "FLOAT_TYPE",
    "BOOL_TYPE",
    "VOID_TYPE",
    "IF",
    "ELSE",
    "TRUE",
    "FALSE",
    "PRINT",
    "PRINTLN",
    "WHILE",
    "FOR",
    "RETURN",
    "BREAK",
    "CONTINUE",
    "PLUS",
    "MINUS",
    "STAR",
    "SLASH",
    "PERCENT",
    "LESS",
    "GREATER",
    "NOT",
    "EQUAL_EQUAL",
    "NOT_EQUAL",
    "LESS_EQUAL",
    "GREATER_EQUAL",
    "AND",
    "OR",
    "PLUS_EQUALS",
    "MINUS_EQUALS",
    "STAR_EQUALS",
    "SLASH_EQUALS",
    "PLUS_PLUS",
    "MINUS_MINUS",
    "LPAREN",
    "RPAREN",
    "LBRACE",
    "RBRACE",
    "LBRACKET",
    "RBRACKET",
    "COMMA",
    "DOT",
    "EQUALS",
    "SEMICOLON",
    "IDENTIFIER",
    "INTEGER",
    "FLOAT",
    "STRING",
    "EOF",
]

type_tokens = ["STRING_TYPE", "INT_TYPE", "FLOAT_TYPE", "BOOL_TYPE"]

return_type_tokens = ["STRING_TYPE", "INT_TYPE", "FLOAT_TYPE", "BOOL_TYPE", "VOID_TYPE"]

value_tokens = ["INTEGER", "FLOAT", "STRING", "TRUE", "FALSE"]

print_tokens = ["PRINT", "PRINTLN"]

arithmetic_operators = ["PLUS", "MINUS", "STAR", "SLASH", "PERCENT"]

higher_precedence_arithmetic_operators = ["STAR", "SLASH", "PERCENT"]

lower_precedence_arithmetic_operators = ["PLUS", "MINUS"]

comparison_operators = [
    "LESS",
    "GREATER",
    "LESS_EQUAL",
    "GREATER_EQUAL",
    "EQUAL_EQUAL",
    "NOT_EQUAL",
]

unary_operators = ["NOT", "MINUS"]

assignment_operators = [
    "EQUALS",
    "PLUS_EQUALS",
    "MINUS_EQUALS",
    "STAR_EQUALS",
    "SLASH_EQUALS",
]

increment_operators = ["PLUS_PLUS", "MINUS_MINUS"]

# Tokens that can start an expression.
expression_start_tokens = value_tokens + ["IDENTIFIER", "LPAREN", "NOT", "MINUS"]

# Tokens that can end an expression.
expression_end_tokens = value_tokens + ["IDENTIFIER", "RPAREN"]

# How a token type is written in messages.
token_symbols = {
    "SEMICOLON": "`;`",
    "LPAREN": "`(`",
    "RPAREN": "`)`",
    "LBRACE": "`{`",
    "RBRACE": "`}`",
    "LBRACKET": "`[`",
    "RBRACKET": "`]`",
    "COMMA": "`,`",
    "DOT": "`.`",
    "EQUALS": "`=`",
    "IDENTIFIER": "a name",
    "EOF": "end of file",
}

# Type names from other languages, and the Gexo type to use instead.
foreign_type_names = {
    "double": "float",
    "real": "float",
    "decimal": "float",
    "long": "int",
    "short": "int",
    "byte": "int",
    "integer": "int",
    "Integer": "int",
    "Int": "int",
    "i32": "int",
    "i64": "int",
    "f32": "float",
    "f64": "float",
    "Float": "float",
    "Double": "float",
    "char": "string",
    "String": "string",
    "str": "string",
    "boolean": "bool",
    "Boolean": "bool",
    "Bool": "bool",
}

untyped_declaration_words = ["var", "let", "const", "auto", "val", "my", "local"]

function_words = ["def", "fn", "func", "function", "fun", "sub", "proc"]

type_list = "`int`, `float`, `string` or `bool`"


def describe(token):
    """How a found token is shown in a message."""
    if token.type == "EOF":
        return "end of file"
    if token.type == "STRING":
        return f'`"{token.value}"`'
    return f"`{token.value}`"


def expression_span(node):
    """(line, column, end_line, end_column) of an expression or statement."""
    span = getattr(node, "span", None)
    if span is not None:
        return span
    return (node.line, node.column, node.line, node.column + 1)


class Parser:
    def __init__(self, lexer_tokens):
        self.tokens = lexer_tokens
        self.position = 0
        self.previous = None
        # Column of the first token on each line, to guess which `{` lost its `}`.
        self.line_indent = {}
        for token in lexer_tokens:
            self.line_indent.setdefault(token.line, token.column)
        self.misaligned_blocks = []

    # ---------------------------------------------------------------- helpers

    def current_token(self):
        return self.tokens[self.position]

    def peek(self, offset=1):
        index = min(self.position + offset, len(self.tokens) - 1)
        return self.tokens[index]

    def advance(self):
        if self.position < len(self.tokens) - 1:
            self.previous = self.tokens[self.position]
            self.position += 1
        return self.position

    def set_span(self, node, start_line, start_column):
        end = self.previous
        node.span = (start_line, start_column, end.line, end.column + end.length)
        return node

    def error(self, message, line, column, length=1, label=None, help=None, notes=None):
        return make_error(
            SyntaxError,
            Diagnostic("syntax", message, line, column, length, label, help, notes),
        )

    def error_at(self, token, message, label=None, help=None, notes=None):
        if token.type == "EOF" and self.previous is not None:
            return self.error_after_previous(
                message, label or "the file ends here", help, notes
            )
        return self.error(
            message, token.line, token.column, token.length, label, help, notes
        )

    def error_after_previous(self, message, label=None, help=None, notes=None):
        token = self.previous
        if token is None:
            token = self.current_token()
            return self.error(message, token.line, token.column, 1, label, help, notes)
        return self.error(
            message, token.line, token.column + token.length, 1, label, help, notes
        )

    def is_adjacent(self, first, second):
        return first.line == second.line and first.column + first.length == second.column

    def token_text(self, token):
        if token.type == "STRING":
            return f'"{token.value}"'
        return token.value

    def line_text(self, start, stop_types):
        """Source text of tokens from index `start` on the same line, until a stop token."""
        first = self.tokens[start]
        parts = []
        column = first.column
        for token in self.tokens[start:]:
            if token.type in stop_types or token.line != first.line or token.type == "EOF":
                break
            parts.append(" " * max(0, token.column - column) + self.token_text(token))
            column = token.column + token.length
        return "".join(parts)

    def common_mistake(self, token):
        """Diagnostics for mistakes that look the same wherever they appear."""
        if token.type == "IDENTIFIER" and token.value in ("and", "or"):
            if self.previous is not None and self.previous.type in expression_end_tokens:
                symbol = "&&" if token.value == "and" else "||"
                return self.error_at(
                    token,
                    f"Gexo writes `{token.value}` as `{symbol}`",
                    f"use `{symbol}` here",
                    f"replace `{token.value}` with `{symbol}`",
                )
        if token.type == "LBRACKET":
            return self.error_at(
                token,
                "Gexo has no arrays or `[ ]` indexing yet",
                "not supported",
                "use separate variables for now",
            )
        if token.type == "DOT" and self.previous is not None and self.previous.type == "IDENTIFIER":
            return self.error_at(
                token,
                "Gexo has no `.` member access",
                "not supported",
                "to print, write `println(...);`; to call a function, write `name(...)`",
            )
        return None

    def expect(self, expected_type, help=None):
        if self.current_token().type == expected_type:
            self.advance()
            return True
        raise self.expected_error(expected_type, help)

    def expected_error(self, expected_type, help=None):
        token = self.current_token()
        mistake = self.common_mistake(token)
        if mistake is not None:
            return mistake
        symbol = token_symbols.get(expected_type, f"`{expected_type}`")

        if expected_type == "SEMICOLON":
            return self.missing_semicolon(token, help)

        return self.error_at(
            token,
            f"expected {symbol}, found {describe(token)}",
            f"expected {symbol} here",
            help,
        )

    def missing_semicolon(self, token, help=None):
        previous = self.previous
        if (
            previous is not None
            and (token.type in ("EOF", "RBRACE") or token.line > previous.line)
        ):
            return self.error_after_previous(
                "missing `;` at the end of the statement",
                "add `;` here",
                help or "every statement in Gexo ends with `;`",
            )
        if token.type == "RPAREN":
            return self.error_at(
                token,
                "unmatched `)`",
                "this `)` has no matching `(`",
                "remove it, or add the missing `(` earlier in the line",
            )
        if token.type in expression_start_tokens:
            return self.error_at(
                token,
                f"expected `;`, found {describe(token)}",
                "expected `;` before this",
                help
                or f"if {describe(token)} belongs to the expression, put an operator "
                "such as `+` before it; otherwise end the statement with `;`",
            )
        if token.type == "EQUAL_EQUAL":
            return self.error_at(
                token,
                "`==` compares values; to assign, use `=`",
                "this compares",
                "write `=` to give a value",
            )
        return self.error_at(
            token,
            f"expected `;`, found {describe(token)}",
            "expected `;` before this",
            help,
        )

    def expect_closing(self, closing_type, open_token, what):
        """Expect `)` that closes `open_token`; `what` names the list for messages."""
        token = self.current_token()
        if token.type == closing_type:
            self.advance()
            return
        mistake = self.common_mistake(token)
        if mistake is not None:
            raise mistake
        symbol = token_symbols[closing_type]
        opener = token_symbols[open_token.type]
        note = Note(
            f"to close this {opener}",
            open_token.line,
            open_token.column,
            1,
            "opened here",
        )
        previous = self.previous
        if (
            what in ("argument list", "parameter list")
            and token.type in expression_start_tokens + type_tokens
            and token.line == previous.line
        ):
            raise self.error_at(
                token,
                f"expected `,` or {symbol} in the {what}, found {describe(token)}",
                "expected `,` before this",
                f"separate the items in the {what} with `,`",
            )
        if token.type in ("EOF", "SEMICOLON", "LBRACE", "RBRACE") or token.line > previous.line:
            raise self.error_after_previous(
                f"missing {symbol}",
                f"add {symbol} here",
                f"every {opener} needs a matching {symbol}",
                [note],
            )
        raise self.error_at(
            token,
            f"expected {symbol}, found {describe(token)}",
            f"expected {symbol} here",
            None,
            [note],
        )

    # ------------------------------------------------------------- statements

    def parse_function_call(self):
        token = self.current_token()
        name = token.value
        self.expect("IDENTIFIER")
        open_token = self.current_token()
        self.expect("LPAREN")
        arguments = self.parse_function_arguments()
        self.expect_closing("RPAREN", open_token, "argument list")
        node = FunctionCall(name, arguments, line=token.line, column=token.column)
        return self.set_span(node, token.line, token.column)

    def parse_function_call_statement(self):
        call = self.parse_function_call()
        self.expect("SEMICOLON")
        return call

    def parse_function_arguments(self):
        arguments = []
        if self.current_token().type == "RPAREN":
            return arguments
        arguments.append(self.parse_expression())
        while self.current_token().type == "COMMA":
            self.expect("COMMA")
            arguments.append(self.parse_expression())
        return arguments

    def parse_return(self):
        return_token = self.current_token()
        self.expect("RETURN")
        value = None
        token = self.current_token()
        if token.type in ("RBRACE", "EOF") or token.line > return_token.line:
            raise self.error_after_previous(
                "missing `;` after `return`",
                "add `;` here",
                "write `return;` in a void function, or `return value;` otherwise",
            )
        if token.type != "SEMICOLON":
            value = self.parse_expression()
        self.expect("SEMICOLON")
        node = Return(value, line=return_token.line, column=return_token.column)
        return self.set_span(node, return_token.line, return_token.column)

    def parameter_type_error(self, token, after_comma):
        if token.type == "VOID_TYPE":
            help = "use " + type_list
            if not after_comma and self.peek(1).type == "RPAREN":
                help = "for a function without parameters, leave the parentheses empty: `()`"
            return self.error_at(token, "a parameter cannot be `void`", "not allowed here", help)
        if token.type == "IDENTIFIER":
            following = self.peek(1)
            if token.value in foreign_type_names and following.type == "IDENTIFIER":
                gexo_type = foreign_type_names[token.value]
                return self.error_at(
                    token,
                    f"Gexo has no type `{token.value}`",
                    "unknown type",
                    f"write `{gexo_type} {following.value}`",
                )
            if following.type in ("COMMA", "RPAREN"):
                return self.error_at(
                    token,
                    f"parameter `{token.value}` needs a type",
                    "missing type",
                    f"write the type before the name, for example `int {token.value}` "
                    f"(types: {type_list})",
                )
            if following.type == "IDENTIFIER":
                return self.error_at(
                    token,
                    f"unknown type `{token.value}`",
                    "not a type",
                    f"Gexo's types are {type_list}",
                )
        what = "after `,`" if after_comma else "in the parameter list"
        return self.error_at(
            token,
            f"expected a parameter type {what}, found {describe(token)}",
            "expected a type here",
            f"a parameter is a type and a name, for example `int count` (types: {type_list})",
        )

    def parse_parameter(self, after_comma, parameters, positions):
        type_token = self.current_token()
        if type_token.type not in type_tokens:
            raise self.parameter_type_error(type_token, after_comma)
        self.advance()
        name_token = self.current_token()
        if name_token.type != "IDENTIFIER":
            raise self.error_at(
                name_token,
                f"expected a parameter name after `{type_token.value}`, "
                f"found {describe(name_token)}",
                "expected a name here",
                f"give the parameter a name, for example `{type_token.value} value`",
            )
        self.advance()
        parameters.append({"type": type_token.type, "name": name_token.value})
        positions.append((name_token.line, name_token.column, name_token.length))

    def parse_parameters(self, positions=None):
        if positions is None:
            positions = []
        parameters = []
        token = self.current_token()
        if token.type == "RPAREN":
            return parameters
        self.parse_parameter(False, parameters, positions)
        while self.current_token().type == "COMMA":
            self.expect("COMMA")
            self.parse_parameter(True, parameters, positions)
        return parameters

    def parse_function(self):
        return_type_token = self.current_token()
        self.expect(return_type_token.type)
        name_token = self.current_token()
        self.expect("IDENTIFIER")
        open_token = self.current_token()
        self.expect("LPAREN")
        positions = []
        parameters = self.parse_parameters(positions)
        self.expect_closing("RPAREN", open_token, "parameter list")
        signature_end = self.previous
        body = self.parse_block(f"the function `{name_token.value}`")
        node = FunctionDef(
            return_type_token.type,
            name_token.value,
            parameters,
            body,
            line=return_type_token.line,
            column=return_type_token.column,
        )
        node.name_line = name_token.line
        node.name_column = name_token.column
        node.parameter_positions = positions
        node.signature_span = (
            return_type_token.line,
            return_type_token.column,
            signature_end.line,
            signature_end.column + 1,
        )
        node.close_line = self.previous.line
        node.close_column = self.previous.column
        return self.set_span(node, return_type_token.line, return_type_token.column)

    def parse_type_statement(self):
        if self.current_token().type == "GLOBAL":
            return self.parse_variable_declaration()
        type_token = self.current_token()
        name_token = self.peek(1)
        token = self.peek(2)
        if name_token.type != "IDENTIFIER":
            raise self.missing_name_error(type_token, name_token)
        if token.type == "EQUALS" or token.type == "SEMICOLON":
            return self.parse_variable_declaration()
        if token.type == "LPAREN":
            return self.parse_function()

        name = name_token.value
        if token.type in ("EOF", "RBRACE") or token.line > name_token.line:
            self.advance()
            self.advance()
            raise self.error_after_previous(
                f"missing `;` after `{name}`",
                "add `;` here",
                f"end the declaration with `;`, or give it a value: "
                f"`{type_token.value} {name} = ...;`",
            )
        mistake = self.common_mistake(token)
        if mistake is not None:
            raise mistake
        if token.type == "EQUAL_EQUAL":
            raise self.error_at(
                token,
                "`==` compares values; to give a variable a value, use `=`",
                "use `=` here",
                f"write `{type_token.value} {name} = ...;`",
            )
        if token.type == "LBRACE":
            raise self.error_at(
                token,
                f"the function `{name}` needs a parameter list",
                "expected `(` before this",
                f"write `{type_token.value} {name}() {{` (with parameters inside the `( )` if it has any)",
            )
        if token.type in expression_start_tokens:
            raise self.error_at(
                token,
                f"expected `=` between `{name}` and {describe(token)}",
                "expected `=` before this",
                f"write `{type_token.value} {name} = "
                f"{self.line_text(self.position + 2, ['SEMICOLON'])};`",
            )
        raise self.error_at(
            token,
            f"expected `=`, `;` or `(` after `{name}`, found {describe(token)}",
            "unexpected here",
            f"a declaration looks like `{type_token.value} {name} = ...;`, "
            f"a function like `{type_token.value} {name}(...) {{ ... }}`",
        )

    def missing_name_error(self, type_token, name_token):
        if name_token.type == "EOF":
            return self.error(
                f"expected a name after `{type_token.value}`, found end of file",
                type_token.line,
                type_token.column + type_token.length,
                1,
                "the file ends here",
                f"for example `{type_token.value} count = ...;`",
            )
        if name_token.type in ("INTEGER", "FLOAT"):
            return self.error_at(
                name_token,
                "a name cannot start with a digit",
                "not a valid name",
                "names start with a letter or `_`, for example `value1`",
            )
        if name_token.type == "LBRACKET":
            return self.common_mistake(name_token)
        if name_token.value.replace("_", "").isalnum():
            return self.error_at(
                name_token,
                f"`{name_token.value}` is a reserved word and cannot be used as a name",
                "reserved word",
                f"pick another name, for example `{name_token.value}_value`",
            )
        return self.error_at(
            name_token,
            f"expected a name after `{type_token.value}`, found {describe(name_token)}",
            "expected a name here",
            f"for example `{type_token.value} count = ...;`",
        )

    def parse_functioncall_or_identifier(self):
        name_token = self.current_token()
        token = self.peek(1)
        if token.type == "LPAREN":
            return self.parse_function_call_statement()
        elif token.type in assignment_operators or token.type in increment_operators:
            return self.parse_assignment()
        raise self.identifier_statement_error(name_token, token)

    def identifier_statement_error(self, name_token, token):
        name = name_token.value
        if token.type == "EQUAL_EQUAL":
            return self.error_at(
                token,
                "`==` compares values; to assign, use `=`",
                "this compares",
                f"write `{name} = ...;`",
            )
        if token.type == "DOT" or token.type == "LBRACKET":
            self.advance()
            return self.common_mistake(token)
        if token.type in ("SEMICOLON", "EOF", "RBRACE") or token.line > name_token.line:
            return self.error_at(
                name_token,
                f"`{name}` on its own is not a statement",
                "this name does nothing here",
                f"assign it (`{name} = ...;`), update it (`{name}++;`) "
                f"or call it (`{name}();`)",
            )
        return self.error_at(
            token,
            f"expected `=`, `(` or `++` after `{name}`, found {describe(token)}",
            "unexpected here",
            f"if `{name}` was meant to be a type, Gexo's types are {type_list}",
        )

    def keyword_mistake(self, token):
        """Words from other languages used at the start of a statement."""
        word = token.value
        following = self.peek(1)
        if word == "elif":
            return self.error_at(
                token,
                "Gexo writes `elif` as `else if`",
                "use `else if` here",
                "write `} else if (...) {`",
            )
        if word in function_words and following.type == "IDENTIFIER":
            return self.error_at(
                token,
                f"Gexo has no `{word}` keyword",
                "functions start with their return type",
                f"write `void {following.value}(...) {{` for a function that returns "
                f"nothing, or `int {following.value}(...) {{` for one that returns an int",
            )
        if word in untyped_declaration_words and following.type == "IDENTIFIER":
            return self.error_at(
                token,
                f"Gexo has no `{word}`; a variable is declared with its type",
                "use a type here",
                f"write for example `int {following.value} = 0;` (types: {type_list})",
            )
        if word in foreign_type_names and following.type == "IDENTIFIER":
            gexo_type = foreign_type_names[word]
            return self.error_at(
                token,
                f"Gexo has no type `{word}`",
                "unknown type",
                f"write `{gexo_type} {following.value}`",
            )
        if word == "import" and following.type == "IDENTIFIER" and following.value == "gexo":
            return self.error_at(
                token,
                "`import` only works at the top level of the file",
                "inside a block",
                "move the `import` line out of the block, to the top level",
            )
        if word in ("import", "include", "using", "package", "require"):
            return self.error_at(
                token,
                "Gexo has no imports",
                "not supported",
                "the whole program lives in one file; remove this line",
            )
        if word in ("class", "struct", "enum", "interface"):
            return self.error_at(
                token,
                f"Gexo has no `{word}` yet",
                "not supported",
                "use functions and variables of the types " + type_list,
            )
        if word in ("console", "System", "fmt", "std", "printf", "puts", "echo") and following.type in ("DOT", "STRING", "LPAREN"):
            if following.type == "LPAREN" and word in ("printf", "puts"):
                return None  # a call; the semantic pass suggests `print`
            return self.error_at(
                token,
                f"`{word}` is not part of Gexo",
                "not supported",
                "to print a line, write `println(...);`",
            )
        return None

    def parse_statement(self):
        token = self.current_token()
        if token.type in return_type_tokens or token.type == "GLOBAL":
            return self.parse_type_statement()
        if token.type == "IDENTIFIER":
            mistake = self.keyword_mistake(token)
            if mistake is not None:
                raise mistake
            return self.parse_functioncall_or_identifier()
        if token.type == "IF":
            return self.parse_if()
        if token.type == "FOR":
            return self.parse_for()
        if token.type == "WHILE":
            return self.parse_while()
        if token.type in print_tokens:
            return self.parse_print()
        if token.type == "RETURN":
            return self.parse_return()
        if token.type in ("BREAK", "CONTINUE"):
            return self.parse_loop_jump()
        raise self.statement_error(token)

    def parse_loop_jump(self):
        """`break;` or `continue;` (the semantic pass checks they are in a loop)."""
        token = self.current_token()
        self.advance()
        following = self.current_token()
        if following.type != "SEMICOLON" and following.line == token.line and following.type not in ("RBRACE", "EOF"):
            raise self.error_at(
                following,
                f"expected `;` after `{token.value}`, found {describe(following)}",
                "expected `;` here",
                f"`{token.value}` takes no value: write `{token.value};`",
            )
        self.expect("SEMICOLON")
        kind = Break if token.type == "BREAK" else Continue
        node = kind(line=token.line, column=token.column)
        return self.set_span(node, token.line, token.column)

    def statement_error(self, token, end=";"):
        if token.type == "ELSE":
            return self.error_at(
                token,
                "`else` without a matching `if`",
                "no `if` right before this",
                "`else` must come right after the `}` that closes an `if` block",
            )
        if token.type == "RBRACE":
            return self.error_at(
                token,
                "unexpected `}`",
                "there is no open block to close here",
                "remove it, or check that every `{` above has a matching `}`",
            )
        if token.type == "LBRACE":
            return self.error_at(
                token,
                "a `{ ... }` block cannot stand on its own",
                "unexpected block",
                "blocks belong to `if`, `else`, `while`, `for` or a function",
            )
        if token.type in increment_operators and self.peek(1).type == "IDENTIFIER":
            name = self.peek(1).value
            return self.error_at(
                token,
                f"Gexo writes `{token.value}` after the name",
                "move this after the name",
                f"write `{name}{token.value}{end}`",
            )
        if token.type == "SEMICOLON":
            return self.error_at(
                token,
                "unexpected `;`",
                "this `;` ends no statement",
                "remove the extra `;`",
            )
        if token.type in expression_start_tokens:
            return self.error_at(
                token,
                "a value on its own is not a statement",
                "this value is not used",
                "to print it, write `println(...);`; to store it, write `int name = ...;`",
            )
        mistake = self.common_mistake(token)
        if mistake is not None:
            return mistake
        return self.error_at(
            token,
            f"expected a statement, found {describe(token)}",
            "unexpected here",
        )

    def parse_assignment(self, expect_semicolon=True):
        name_token = self.current_token()
        if name_token.type != "IDENTIFIER":
            if name_token.type in increment_operators and self.peek(1).type == "IDENTIFIER":
                raise self.statement_error(name_token, ";" if expect_semicolon else "")
            raise self.error_at(
                name_token,
                f"expected a variable name, found {describe(name_token)}",
                "expected a name here",
                "for example `i++` or `i = i + 1`",
            )
        self.advance()
        operator_token = self.current_token()

        if operator_token.type in assignment_operators:
            self.expect(operator_token.type)
            value = self.parse_expression()
            if expect_semicolon:
                self.expect("SEMICOLON")
            node = Assignment(
                name_token.value,
                operator_token.type,
                value,
                line=name_token.line,
                column=name_token.column,
            )
            node.operator_position = (
                operator_token.line,
                operator_token.column,
                operator_token.length,
            )
            return self.set_span(node, name_token.line, name_token.column)

        if operator_token.type in increment_operators:
            self.expect(operator_token.type)
            span_end = self.previous
            if expect_semicolon:
                self.expect("SEMICOLON")
            node = Increment(
                name_token.value,
                operator_token.type,
                line=name_token.line,
                column=name_token.column,
            )
            node.span = (
                name_token.line,
                name_token.column,
                span_end.line,
                span_end.column + span_end.length,
            )
            return node

        if operator_token.type == "EQUAL_EQUAL":
            raise self.identifier_statement_error(name_token, operator_token)
        raise self.error_at(
            operator_token,
            f"expected an assignment or `++`/`--` after `{name_token.value}`, "
            f"found {describe(operator_token)}",
            "expected `=`, `+=`, `++` or similar here",
            f"for example `{name_token.value}++` or `{name_token.value} = ...`",
        )

    def parse_block(self, context="this block"):
        open_token = self.current_token()
        if open_token.type != "LBRACE":
            raise self.missing_block_error(open_token, context)
        self.advance()
        statements = []
        while self.current_token().type != "RBRACE":
            if self.current_token().type == "EOF":
                raise self.unclosed_block_error(open_token, context)
            statements.append(self.parse_statement())
        close_token = self.current_token()
        self.expect("RBRACE")
        open_indent = self.line_indent.get(open_token.line)
        if (
            close_token.line != open_token.line
            and self.line_indent.get(close_token.line) == close_token.column
            and close_token.column != open_indent
        ):
            self.misaligned_blocks.append(open_token)
        return statements

    def missing_block_error(self, token, context):
        examples = {
            "if": "if (x > 0) { ... }",
            "else": "else { ... }",
            "while": "while (x > 0) { ... }",
            "for": "for (int i = 0; i < 10; i++) { ... }",
        }
        example = None
        for word, text in examples.items():
            if f"`{word}`" in context:
                example = text
        if example is None:
            example = "int name() { ... }"
        help = f"Gexo always puts a body in braces: `{example}`"
        message = f"expected `{{` to start the body of {context}, found {describe(token)}"
        if token.type == "EOF" or (
            self.previous is not None and token.line > self.previous.line
        ):
            return self.error_after_previous(message, "expected `{` here", help)
        return self.error_at(token, message, "expected `{` before this", help)

    def unclosed_block_error(self, open_token, context):
        notes = []
        for suspect in self.misaligned_blocks:
            if suspect.line > open_token.line:
                notes.append(
                    Note(
                        "this `{` might be the one missing its `}` "
                        "(the `}` that closes it is not lined up with it)",
                        suspect.line,
                        suspect.column,
                        1,
                    )
                )
                break
        last = self.tokens[-1]
        return self.error(
            f"unclosed block: the body of {context} has no closing `}}`",
            open_token.line,
            open_token.column,
            1,
            "this `{` is never closed",
            f"add `}}` where the block should end (the file ends at line {last.line})",
            notes,
        )

    def keyword_needs_parentheses(self, keyword_token):
        token = self.current_token()
        if token.type == "LPAREN":
            self.advance()
            return token
        keyword = keyword_token.value
        if keyword == "for" and token.type == "IDENTIFIER":
            help = "Gexo for-loops look like `for (int i = 0; i < 10; i++) { ... }`"
        else:
            text = self.line_text(self.position, ["LBRACE", "SEMICOLON"])
            help = f"write `{keyword} ({text or 'condition'}) {{`"
        raise self.error_at(
            token,
            f"`{keyword}` needs parentheses around its condition",
            "expected `(` before this",
            help,
        )

    def parse_condition(self, keyword, closing_type, open_token):
        condition = self.parse_expression()
        token = self.current_token()
        if token.type == "EQUALS":
            following = self.peek(1)
            if following.type in ("LESS", "GREATER") and self.is_adjacent(token, following):
                raise self.error(
                    f"Gexo writes `={following.value}` as `{following.value}=`",
                    token.line,
                    token.column,
                    2,
                    f"write `{following.value}=` here",
                    f"write `{format_expression(condition)} {following.value}= ...`",
                )
            right = ""
            if following.type in expression_start_tokens:
                right = " " + self.line_text(self.position + 1, [closing_type, "RPAREN"])
            left = format_expression(condition)
            raise self.error_at(
                token,
                f"`=` assigns a value; to compare in a condition, use `==`",
                "this assigns",
                f"write `{keyword} ({left} =={right})`",
            )
        if closing_type == "SEMICOLON":
            self.expect("SEMICOLON")
        else:
            self.expect_closing(closing_type, open_token, f"`{keyword}` condition")
        return condition

    def parse_for(self):
        for_token = self.current_token()
        self.expect("FOR")
        open_token = self.keyword_needs_parentheses(for_token)

        token = self.current_token()
        if token.type in type_tokens:
            init = self.parse_variable_declaration()
        elif token.type == "IDENTIFIER":
            init = self.parse_assignment()
        elif token.type == "SEMICOLON":
            raise self.error_at(
                token,
                "a for-loop needs a start, like `int i = 0;`",
                "expected a declaration or assignment before this",
                "Gexo for-loops look like `for (int i = 0; i < 10; i++) { ... }`",
            )
        else:
            raise self.error_at(
                token,
                f"expected a declaration or assignment at the start of the for-loop, "
                f"found {describe(token)}",
                "expected for example `int i = 0;` here",
                "Gexo for-loops look like `for (int i = 0; i < 10; i++) { ... }`",
            )

        condition = self.parse_condition("for", "SEMICOLON", open_token)
        token = self.current_token()
        if token.type == "RPAREN":
            raise self.error_at(
                token,
                "a for-loop needs an update, like `i++`",
                "expected an update before this",
                "Gexo for-loops look like `for (int i = 0; i < 10; i++) { ... }`",
            )
        update = self.parse_assignment(expect_semicolon=False)
        self.expect_closing("RPAREN", open_token, "for-loop header")
        body = self.parse_block("this `for` loop")

        node = For(
            init,
            condition,
            update,
            body,
            line=for_token.line,
            column=for_token.column,
        )
        return self.set_span(node, for_token.line, for_token.column)

    def parse_while(self):
        while_token = self.current_token()
        self.expect("WHILE")
        open_token = self.keyword_needs_parentheses(while_token)
        condition = self.parse_condition("while", "RPAREN", open_token)
        body = self.parse_block("this `while` loop")

        node = While(condition, body, line=while_token.line, column=while_token.column)
        return self.set_span(node, while_token.line, while_token.column)

    def parse_if(self):
        if_token = self.current_token()
        self.expect("IF")
        open_token = self.keyword_needs_parentheses(if_token)
        condition = self.parse_condition("if", "RPAREN", open_token)
        body = self.parse_block("this `if`")

        else_body = None
        if self.current_token().type == "ELSE":
            self.expect("ELSE")
            if self.current_token().type == "IF":
                else_body = [self.parse_if()]
            else:
                else_body = self.parse_block("this `else`")

        node = If(
            condition,
            body,
            else_body,
            line=if_token.line,
            column=if_token.column,
        )
        return self.set_span(node, if_token.line, if_token.column)

    def parse_print(self):
        print_token = self.current_token()
        self.advance()
        open_token = self.current_token()
        if open_token.type != "LPAREN":
            text = self.line_text(self.position, ["SEMICOLON"])
            if text and open_token.line == print_token.line:
                help = f"write `{print_token.value}({text});`"
            else:
                help = f"write `{print_token.value}(...);`"
            raise self.error_at(
                open_token,
                f"`{print_token.value}` is called like a function",
                "expected `(` before this",
                help,
            )
        self.advance()

        value = None
        if print_token.type == "PRINT" and self.current_token().type == "RPAREN":
            raise self.error_at(
                self.current_token(),
                "`print` needs a value to print",
                "expected a value here",
                "write `print(x);`, or `println();` for an empty line",
            )
        if print_token.type == "PRINT" or self.current_token().type != "RPAREN":
            value = self.parse_expression()

        self.expect_closing("RPAREN", open_token, f"`{print_token.value}` call")
        self.expect("SEMICOLON")
        node = Print(
            value,
            newline=print_token.type == "PRINTLN",
            line=print_token.line,
            column=print_token.column,
        )
        return self.set_span(node, print_token.line, print_token.column)

    def parse_variable_declaration(self):
        start_token = self.current_token()
        if start_token.type == "GLOBAL":
            self.expect("GLOBAL")
            is_global = True
        else:
            is_global = False

        type_token = self.current_token()
        if type_token.type in type_tokens:
            self.advance()
        elif type_token.type == "VOID_TYPE":
            raise self.error_at(
                type_token,
                "a variable cannot have the type `void`",
                "not allowed for variables",
                f"use {type_list}; `void` is only for functions that return nothing",
            )
        elif type_token.type == "IDENTIFIER" and type_token.value in foreign_type_names:
            gexo_type = foreign_type_names[type_token.value]
            raise self.error_at(
                type_token,
                f"Gexo has no type `{type_token.value}`",
                "unknown type",
                f"use `{gexo_type}`",
            )
        else:
            name = type_token.value if type_token.type == "IDENTIFIER" else "x"
            raise self.error_at(
                type_token,
                f"expected a type after `global`, found {describe(type_token)}",
                "expected a type here",
                f"a global variable needs a type: `global int {name} = ...;` "
                f"(types: {type_list})",
            )

        name_token = self.current_token()
        if name_token.type != "IDENTIFIER":
            raise self.missing_name_error(type_token, name_token)
        self.advance()
        value = None
        token = self.current_token()
        if token.type == "EQUAL_EQUAL":
            raise self.error_at(
                token,
                "`==` compares values; to give a variable a value, use `=`",
                "use `=` here",
                f"write `{type_token.value} {name_token.value} = ...;`",
            )
        if token.type == "EQUALS":
            self.expect("EQUALS")
            value = self.parse_expression()
        elif token.type in expression_start_tokens and token.line == name_token.line:
            raise self.error_at(
                token,
                f"expected `=` between `{name_token.value}` and {describe(token)}",
                "expected `=` before this",
                f"write `{type_token.value} {name_token.value} = {self.token_text(token)};`",
            )
        self.expect("SEMICOLON")

        node = VariableDeclaration(
            type_token.type,
            name_token.value,
            value,
            is_global=is_global,
            line=start_token.line,
            column=start_token.column,
        )
        node.name_line = name_token.line
        node.name_column = name_token.column
        node.type_column = type_token.column
        return self.set_span(node, start_token.line, start_token.column)

    # ------------------------------------------------------------ expressions

    def parse_value(self):
        token = self.current_token()
        if token.type == "LPAREN":
            self.expect("LPAREN")
            node = self.parse_expression()
            self.expect_closing("RPAREN", token, "parenthesized expression")
            node.span = (token.line, token.column, self.previous.line, self.previous.column + 1)
            return node
        if token.type == "IDENTIFIER":
            following = self.peek(1)
            if (
                token.value == "not"
                and following.type in expression_start_tokens
                and following.type != "LPAREN"
            ):
                raise self.error_at(
                    token,
                    "Gexo writes `not` as `!`",
                    "use `!` here",
                    f"write `!{self.token_text(following)}`",
                )
            if following.type == "LPAREN":
                return self.parse_function_call()
            self.expect("IDENTIFIER")
            node = Identifier(token.value, line=token.line, column=token.column)
            return self.set_span(node, token.line, token.column)
        if token.type not in value_tokens:
            raise self.value_error(token)
        self.expect(token.type)
        node = Literal(token.value, token.type, line=token.line, column=token.column)
        return self.set_span(node, token.line, token.column)

    def value_error(self, token):
        previous = self.previous
        mistake = self.common_mistake(token)
        if mistake is not None and token.type != "DOT":
            return mistake
        following = self.peek(1)
        if token.type == "DOT" and following.type == "INTEGER" and self.is_adjacent(token, following):
            return self.error(
                "a float needs a digit before the `.`",
                token.line,
                token.column,
                1 + following.length,
                "write a `0` before the `.`",
                f"write `0.{following.value}`",
            )
        if (
            token.type == "EQUALS"
            and previous is not None
            and previous.type in ("EQUAL_EQUAL", "NOT_EQUAL")
            and self.is_adjacent(previous, token)
        ):
            return self.error(
                f"Gexo has no `{previous.value}=` operator",
                previous.line,
                previous.column,
                3,
                f"use `{previous.value}` here",
                f"write `{previous.value}`; it already compares both value and type",
            )
        if token.type in type_tokens or token.type == "VOID_TYPE":
            help = None
            if following.type == "LPAREN":
                help = "Gexo does not convert between types with `int(...)` and similar"
            return self.error_at(
                token,
                f"`{token.value}` is a type and cannot be used as a value",
                "expected a value here",
                help,
            )
        if previous is not None and previous.type not in ("LPAREN", "COMMA"):
            after = f" after `{previous.value}`"
        elif previous is not None and previous.type == "COMMA":
            after = " after `,`"
        else:
            after = ""
        if token.type == "EOF":
            return self.error_after_previous(
                f"expected a value{after}, found end of file",
                "the expression is unfinished here",
            )
        if previous is not None and previous.type == "COMMA" and token.type == "RPAREN":
            return self.error_at(
                token,
                "expected a value after `,`, found `)`",
                "expected a value before this",
                "remove the last `,`",
            )
        if token.type in ("SEMICOLON", "RPAREN", "RBRACE") and previous is not None:
            return self.error_after_previous(
                f"expected a value{after}, found {describe(token)}",
                "expected a value here",
                "for example a number, a string, `true`, a variable or a call",
            )
        return self.error_at(
            token,
            f"expected a value{after}, found {describe(token)}",
            "expected a value here",
            "for example a number, a string, `true`, a variable or a call",
        )

    def parse_unary(self):
        token = self.current_token()
        if token.type in unary_operators:
            self.expect(token.type)
            operand = self.parse_unary()
            node = UnaryOp(token.type, operand, line=token.line, column=token.column)
            end = expression_span(operand)
            node.span = (token.line, token.column, end[2], end[3])
            return node
        return self.parse_value()

    def make_binary(self, left, operator_token, right):
        node = BinaryOp(
            left,
            operator_token.type,
            right,
            line=operator_token.line,
            column=operator_token.column,
        )
        start = expression_span(left)
        end = expression_span(right)
        node.span = (start[0], start[1], end[2], end[3])
        node.operator_length = operator_token.length
        return node

    def parse_term(self):
        node = self.parse_unary()
        while self.current_token().type in higher_precedence_arithmetic_operators:
            operator_token = self.current_token()
            self.expect(operator_token.type)
            right = self.parse_unary()
            node = self.make_binary(node, operator_token, right)
        return node

    def parse_additive(self):
        node = self.parse_term()
        while self.current_token().type in lower_precedence_arithmetic_operators:
            operator_token = self.current_token()
            self.expect(operator_token.type)
            right = self.parse_term()
            node = self.make_binary(node, operator_token, right)
        return node

    def parse_comparison(self):
        node = self.parse_additive()
        while self.current_token().type in comparison_operators:
            operator_token = self.current_token()
            self.expect(operator_token.type)
            right = self.parse_additive()
            node = self.make_binary(node, operator_token, right)
        return node

    def parse_and(self):
        node = self.parse_comparison()
        while self.current_token().type == "AND":
            operator_token = self.current_token()
            self.expect("AND")
            right = self.parse_comparison()
            node = self.make_binary(node, operator_token, right)
        return node

    def parse_or(self):
        node = self.parse_and()
        while self.current_token().type == "OR":
            operator_token = self.current_token()
            self.expect("OR")
            right = self.parse_and()
            node = self.make_binary(node, operator_token, right)
        return node

    def parse_expression(self):
        return self.parse_or()

    def parse_import(self):
        """`import gexo.zen;` (top level only). Every other import is an
        error; names starting with `gexo.` are kept for official modules."""
        token = self.current_token()
        following = self.peek(1)
        if following.type != "IDENTIFIER" or following.value != "gexo":
            raise self.keyword_mistake(token)
        self.expect("IDENTIFIER")
        first = self.current_token()
        parts = []
        while True:
            parts.append(self.current_token().value)
            self.expect("IDENTIFIER")
            if self.current_token().type != "DOT" or self.peek(1).type != "IDENTIFIER":
                break
            self.expect("DOT")
        end = self.previous
        module = ".".join(parts)
        if module != "gexo.zen":
            length = end.column + end.length - first.column if end.line == first.line else len(module)
            raise self.error(
                f"there is no official module `{module}`; the only one so far is `gexo.zen`",
                first.line,
                first.column,
                length,
                "not an official module",
                "names starting with `gexo.` are kept for Gexo's own modules",
            )
        self.expect("SEMICOLON")
        node = Import(module, line=token.line, column=token.column)
        return self.set_span(node, token.line, token.column)

    def parse_program(self):
        start_token = self.current_token()
        statements = []
        while self.current_token().type != "EOF":
            token = self.current_token()
            if token.type == "IDENTIFIER" and token.value == "import":
                statements.append(self.parse_import())
            else:
                statements.append(self.parse_statement())
        return Program(statements, line=start_token.line, column=start_token.column)


if __name__ == "__main__":
    from lexer import lex_example

    tokens = lex_example()
    parser = Parser(tokens)
    try:
        program = parser.parse_program()
        print(f"Parsed {len(tokens)} tokens into {len(program.statements)} statements")
        for statement in program.statements:
            print(
                f"line {statement.line} col {statement.column}: "
                f"{type(statement).__name__}"
            )
    except SyntaxError as error:
        print(f"Syntax error: {error}")
