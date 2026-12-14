try:
    from compiler.ast_nodes import (
        ArrayLiteral,
        Assignment,
        BinaryOp,
        Break,
        ClassDef,
        Continue,
        Conversion,
        FieldAccess,
        FieldAssignment,
        FieldIncrement,
        For,
        ForEach,
        Index,
        IndexAssignment,
        IndexIncrement,
        MethodCall,
        NewArray,
        NewObject,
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
        This,
        UnaryOp,
        VariableDeclaration,
        While,
        format_expression,
        print_statement,
    )
    from compiler.diagnostics import Diagnostic, Note, make_error
    from compiler.lexer import char_source
    from compiler.c_extern import ExternParser
except ImportError:
    from ast_nodes import (
        ArrayLiteral,
        Assignment,
        BinaryOp,
        Break,
        ClassDef,
        Continue,
        Conversion,
        FieldAccess,
        FieldAssignment,
        FieldIncrement,
        For,
        ForEach,
        Index,
        IndexAssignment,
        IndexIncrement,
        MethodCall,
        NewArray,
        NewObject,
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
        This,
        UnaryOp,
        VariableDeclaration,
        While,
        format_expression,
        print_statement,
    )
    from diagnostics import Diagnostic, Note, make_error
    from lexer import char_source
    from c_extern import ExternParser


expected = [
    "GLOBAL",
    "STRING_TYPE",
    "INT_TYPE",
    "FLOAT_TYPE",
    "BOOL_TYPE",
    "CHAR_TYPE",
    "VOID_TYPE",
    "CONST",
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
    "CHAR",
    "EOF",
    "NEW",
    "COLON",
    "CLASS",
    "THIS",
    "NULL",
]

type_tokens = ["STRING_TYPE", "INT_TYPE", "FLOAT_TYPE", "BOOL_TYPE", "CHAR_TYPE"]

return_type_tokens = type_tokens + ["VOID_TYPE"]

value_tokens = ["INTEGER", "FLOAT", "STRING", "CHAR", "TRUE", "FALSE", "NULL"]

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
expression_start_tokens = value_tokens + ["IDENTIFIER", "LPAREN", "NOT", "MINUS", "LBRACKET", "NEW", "THIS"]

# Tokens that can end an expression.
expression_end_tokens = value_tokens + ["IDENTIFIER", "RPAREN", "RBRACKET", "THIS"]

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
    "Char": "char",
    "Character": "char",
    "rune": "char",
    "String": "string",
    "str": "string",
    "boolean": "bool",
    "Boolean": "bool",
    "Bool": "bool",
}

untyped_declaration_words = ["var", "let", "auto", "val", "my", "local"]
# Modifiers of other languages' class members (Gexo has none yet).
member_modifiers = ["public", "private", "protected", "static", "final", "abstract", "override", "virtual"]

function_words = ["def", "fn", "func", "function", "fun", "sub", "proc"]

type_list = "`int`, `float`, `string`, `char` or `bool`"


def describe(token):
    """How a found token is shown in a message."""
    if token.type == "EOF":
        return "end of file"
    if token.type == "STRING":
        return f'`"{token.value}"`'
    if token.type == "CHAR":
        return f"`{char_source(token.value)}`"
    return f"`{token.value}`"


def expression_span(node):
    """(line, column, end_line, end_column) of an expression or statement."""
    span = getattr(node, "span", None)
    if span is not None:
        return span
    return (node.line, node.column, node.line, node.column + 1)


class Parser(ExternParser):
    def __init__(self, lexer_tokens, allow_builtin=False):
        self.tokens = lexer_tokens
        # Standard library files declare functions the GVM provides:
        # `builtin float sqrt(float x);` (see compiler/modules.py).
        self.allow_builtin = allow_builtin
        # Names of the modules imported so far (`import lib.utils;` -> `utils`).
        self.import_aliases = set()
        self.position = 0
        self.previous = None
        # Column of the first token on each line, to guess which `{` lost its `}`.
        self.line_indent = {}
        for token in lexer_tokens:
            self.line_indent.setdefault(token.line, token.column)
        self.misaligned_blocks = []
        # Names of the classes declared in this file (`class Point`), so
        # `Point p` reads as a declaration even before the class.
        self.class_names = set()
        for index, token in enumerate(lexer_tokens[:-1]):
            if token.type == "CLASS" and lexer_tokens[index + 1].type == "IDENTIFIER":
                self.class_names.add(lexer_tokens[index + 1].value)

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
        if token.type == "CHAR":
            return char_source(token.value)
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
        if token.type == "DOT" and self.previous is not None and self.previous.type == "IDENTIFIER":
            return self.error_at(
                token,
                "Gexo has no `.` member access",
                "not supported",
                "only arrays have methods (`xs.push(v)`, `xs.pop()`); to print, write "
                "`println(...);`; to call a function, write `name(...)`",
            )
        if token.type == "COLON":
            return self.error_at(
                token,
                "unexpected `:`",
                "not expected here",
                "a for-each loop looks like `for (int x : xs) { ... }`",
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

    # ------------------------------------------------------------------ types

    def bracket_pairs(self, offset):
        """How many `[]` pairs follow at `offset` tokens ahead."""
        pairs = 0
        while (
            self.peek(offset + 2 * pairs).type == "LBRACKET"
            and self.peek(offset + 2 * pairs + 1).type == "RBRACKET"
        ):
            pairs += 1
        return pairs

    def type_size(self, offset=0):
        """How many tokens the type starting `offset` tokens ahead takes
        (`int`, `int[]`, `Point`, `shapes.Circle[]`), or 0 if no type
        starts there. A name is a class type only if a name follows the
        type (`Point p`): the caller checks that."""
        token = self.peek(offset)
        if token.type in return_type_tokens:
            size = 1
        elif token.type == "IDENTIFIER":
            size = 1
            if self.peek(offset + 1).type == "DOT" and self.peek(offset + 2).type == "IDENTIFIER":
                size = 3
        else:
            return 0
        return size + 2 * self.bracket_pairs(offset + size)

    def class_declaration_ahead(self, offset=0):
        """True if a class type and a name start `offset` tokens ahead:
        `Point p`, `Point[] ps`, `shapes.Circle c`."""
        if self.peek(offset).type != "IDENTIFIER":
            return False
        size = self.type_size(offset)
        return size > 0 and self.peek(offset + size).type == "IDENTIFIER"

    def parse_type(self, allow_void=False):
        """A type and its `[]` pairs: `INT_TYPE`, `INT_TYPE[]`, ..., or a
        class: `Point`, `Point[]`, `shapes.Circle` (the semantic pass
        checks that the class exists)."""
        token = self.current_token()
        self.advance()
        type_ = token.type
        if token.type == "IDENTIFIER":
            type_ = token.value
            if self.current_token().type == "DOT" and self.peek(1).type == "IDENTIFIER":
                self.advance()
                type_ += "." + self.current_token().value
                self.advance()
            elif type_ == "py":
                type_ = "PY_TYPE"  # a Python value (compiler/py_imports.py)
        while self.current_token().type == "LBRACKET" and self.peek(1).type == "RBRACKET":
            if token.type == "VOID_TYPE":
                raise self.error_at(
                    self.current_token(),
                    "there are no arrays of `void`",
                    "not allowed",
                    f"use an array of {type_list}",
                )
            self.advance()
            self.advance()
            type_ += "[]"
        if type_ == "VOID_TYPE" and not allow_void:
            raise self.error_at(token, "a variable cannot have the type `void`", "not allowed here")
        return type_

    # ------------------------------------------------------------- statements

    def parse_target_statement(self, expect_semicolon=True):
        """A statement that starts with `xs[...]` or `xs.`: an element
        assignment (`xs[i] = v;`, `xs[i] += v;`, `xs[i]++;`) or a method
        call (`xs.push(v);`)."""
        start = self.current_token()
        target = self.parse_value()
        operator_token = self.current_token()
        if isinstance(target, (MethodCall, NewObject)) and operator_token.type not in (
                assignment_operators + increment_operators):
            if expect_semicolon:
                self.expect("SEMICOLON")
            return target
        if not isinstance(target, (Index, FieldAccess)):
            raise self.statement_error(start)
        is_field = isinstance(target, FieldAccess)
        if operator_token.type in assignment_operators:
            self.advance()
            value = self.parse_expression()
            if expect_semicolon:
                self.expect("SEMICOLON")
            kind = FieldAssignment if is_field else IndexAssignment
            node = kind(target, operator_token.type, value, line=start.line, column=start.column)
            node.operator_position = (operator_token.line, operator_token.column, operator_token.length)
            return self.set_span(node, start.line, start.column)
        if operator_token.type in increment_operators:
            self.advance()
            span_end = self.previous
            if expect_semicolon:
                self.expect("SEMICOLON")
            kind = FieldIncrement if is_field else IndexIncrement
            node = kind(target, operator_token.type, line=start.line, column=start.column)
            node.span = (start.line, start.column, span_end.line, span_end.column + span_end.length)
            return node
        text = format_expression(target)
        if operator_token.type == "EQUAL_EQUAL":
            raise self.error_at(
                operator_token,
                "`==` compares values; to assign, use `=`",
                "this compares",
                f"write `{text} = ...;`",
            )
        if operator_token.type in ("SEMICOLON", "EOF", "RBRACE") or operator_token.line > self.previous.line:
            raise self.error(
                f"`{text}` on its own is not a statement",
                start.line,
                start.column,
                max(1, self.previous.column + self.previous.length - start.column),
                "this value is not used",
                f"assign it (`{text} = ...;`), update it (`{text}++;`) or print it (`println({text});`)",
            )
        raise self.error_at(
            operator_token,
            f"expected `=`, `+=` or `++` after `{text}`, found {describe(operator_token)}",
            "unexpected here",
        )

    def is_module_call(self, name_token):
        """`name.member(...)` calls a module's function when `name` is an
        imported module; otherwise it is a method of a value (`xs.push(v)`)."""
        return name_token.value in self.import_aliases

    def parse_qualified_name(self):
        """`name`, or `module.name` (a module's function or variable)."""
        token = self.current_token()
        self.expect("IDENTIFIER")
        if self.current_token().type == "DOT" and self.peek(1).type == "IDENTIFIER":
            self.expect("DOT")
            member = self.current_token()
            self.expect("IDENTIFIER")
            return f"{token.value}.{member.value}"
        return token.value

    def parse_function_call(self):
        token = self.current_token()
        name = self.parse_qualified_name()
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
        is_class = (type_token.type == "IDENTIFIER" and self.class_declaration_ahead()
                    and not self.foreign_type(type_token))
        if type_token.type not in type_tokens and not is_class:
            raise self.parameter_type_error(type_token, after_comma)
        type_start = (type_token.line, type_token.column)
        parameter_type = self.parse_type()
        type_position = type_start + (self.previous.column + self.previous.length - type_token.column,)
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
        parameters.append({"type": parameter_type, "name": name_token.value,
                           "type_position": type_position})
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

    def foreign_type(self, token):
        """True if `token` is a type name of another language (`String`,
        `double`) and no class of this file has that name."""
        return token.value in foreign_type_names and token.value not in self.class_names

    def parse_function(self):
        return_type_token = self.current_token()
        return_type = self.parse_type(allow_void=True)
        return_type_position = (return_type_token.line, return_type_token.column,
                                self.previous.column + self.previous.length - return_type_token.column)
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
            return_type,
            name_token.value,
            parameters,
            body,
            line=return_type_token.line,
            column=return_type_token.column,
        )
        node.name_line = name_token.line
        node.name_column = name_token.column
        node.parameter_positions = positions
        node.return_type_position = return_type_position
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
        size = self.type_size(0)
        brackets = size - 1
        name_token = self.peek(size)
        token = self.peek(size + 1)
        if name_token.type != "IDENTIFIER":
            raise self.missing_name_error(type_token, name_token)
        if token.type == "EQUALS" or token.type == "SEMICOLON":
            return self.parse_variable_declaration()
        if token.type == "LPAREN":
            return self.parse_function()

        name = name_token.value
        if token.type in ("EOF", "RBRACE") or token.line > name_token.line:
            for _ in range(2 + brackets):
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
            return self.error_at(
                name_token,
                f"expected `]` after `[` in the type `{type_token.value}[]`",
                "an array type is written `[]`",
                f"write for example `{type_token.value}[] values = ...;`",
            )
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
        if token.type == "DOT" and self.peek(2).type == "IDENTIFIER":
            after = self.peek(3)
            if after.type == "LPAREN":
                if self.is_module_call(name_token):
                    return self.parse_function_call_statement()
                return self.parse_target_statement()
            if ((after.type in assignment_operators or after.type in increment_operators)
                    and not self.is_module_call(name_token)):
                return self.parse_target_statement()
            if after.type in assignment_operators or after.type in increment_operators:
                name = f"{name_token.value}.{self.peek(2).value}"
                raise self.error(
                    f"`{name}` belongs to the module `{name_token.value}` and cannot be "
                    "changed from here",
                    name_token.line,
                    name_token.column,
                    len(name),
                    "a variable of another module",
                    "a module's variables can only be changed inside the module; "
                    "add a function there that changes it",
                )
        if token.type == "LPAREN":
            return self.parse_function_call_statement()
        elif token.type in ("LBRACKET", "DOT"):
            return self.parse_target_statement()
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
        if self.foreign_type(token) and following.type == "IDENTIFIER":
            gexo_type = foreign_type_names[word]
            return self.error_at(
                token,
                f"Gexo has no type `{word}`",
                "unknown type",
                f"write `{gexo_type} {following.value}`",
            )
        if word in member_modifiers and following.type in return_type_tokens + ["IDENTIFIER", "CLASS"]:
            return self.error_at(
                token,
                f"Gexo has no `{word}`",
                "not supported",
                "remove it: every class, field and method can be used from anywhere "
                "(access modifiers and `static` are not part of Gexo yet)",
            )
        if word == "import" and following.type == "IDENTIFIER":
            return self.error_at(
                token,
                "`import` only works at the top level of the file",
                "inside a block",
                "move the `import` line out of the block, to the top level",
            )
        if word == "import":
            return self.error_at(
                following,
                f"expected a module name after `import`, found {describe(following)}",
                "expected a name here",
                "write for example `import math;` (a standard module) or `import utils;` "
                "(the file utils.gx next to this one)",
            )
        if word in ("include", "using", "package", "require") and following.type in (
            "IDENTIFIER", "STRING", "LESS"
        ):
            return self.error_at(
                token,
                f"Gexo has no `{word}`",
                "not supported",
                "to use another file or a standard module, write `import name;`",
            )
        if word == "builtin" and following.type in return_type_tokens:
            return self.error_at(
                token,
                "`builtin` functions can only be declared in the standard library",
                "not allowed here",
                "write the function with a body: `... name(...) { ... }`",
            )
        if word in ("struct", "record") and following.type == "IDENTIFIER":
            return self.error_at(
                token,
                f"Gexo has no `{word}`",
                "use `class` here",
                f"write `class {following.value} {{ ... }}`",
            )
        if word in ("enum", "interface", "trait") and following.type == "IDENTIFIER":
            return self.error_at(
                token,
                f"Gexo has no `{word}` yet",
                "not supported",
                "use a `class`; interfaces, enums and inheritance are not part of Gexo yet",
            )
        if (word in ("console", "System", "fmt", "std", "printf", "puts", "echo")
                and following.type in ("DOT", "STRING", "LPAREN")
                and word not in self.import_aliases):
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
        if token.type == "CLASS":
            raise self.error_at(
                token,
                "a class can only be declared at the top level of a file",
                "not at the top level",
                "move the class out of this block",
            )
        if token.type == "THIS":
            following = self.peek(1)
            if following.type in ("EQUALS", "PLUS_EQUALS", "MINUS_EQUALS", "STAR_EQUALS", "SLASH_EQUALS",
                                  "PERCENT_EQUALS", "PLUS_PLUS", "MINUS_MINUS"):
                raise self.error_at(
                    token,
                    "`this` cannot be changed",
                    "always the object the method runs for",
                    "assign to a field instead, for example `this.x = 1;`",
                )
            return self.parse_target_statement()
        if token.type == "NEW":
            return self.parse_target_statement()
        if token.type == "CONST":
            return self.parse_variable_declaration()
        if token.type in ("BREAK", "CONTINUE"):
            return self.parse_loop_jump()
        if token.type == "IDENTIFIER":
            mistake = self.keyword_mistake(token)
            if mistake is not None:
                raise mistake
            if self.class_declaration_ahead():
                return self.parse_type_statement()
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
        raise self.statement_error(token)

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

    def parse_assignment(self, expect_semicolon=True):
        name_token = self.current_token()
        if (name_token.type == "IDENTIFIER" and self.peek(1).type in ("LBRACKET", "DOT")) \
                or name_token.type == "THIS":
            return self.parse_target_statement(expect_semicolon)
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
        size = self.type_size(0)
        is_type = token.type in type_tokens or self.class_declaration_ahead()
        if (
            is_type
            and self.peek(size).type == "IDENTIFIER"
            and self.peek(size + 1).type == "COLON"
        ):
            return self.parse_for_each(for_token, open_token)
        if is_type:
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

    def parse_for_each(self, for_token, open_token):
        """`for (int x : xs) { ... }` (after `for (`)."""
        type_token = self.current_token()
        variable_type = self.parse_type()
        type_position = (type_token.line, type_token.column,
                         self.previous.column + self.previous.length - type_token.column)
        name_token = self.current_token()
        self.expect("IDENTIFIER")
        self.expect("COLON")
        iterable = self.parse_expression()
        self.expect_closing("RPAREN", open_token, "for-loop header")
        body = self.parse_block("this `for` loop")
        node = ForEach(
            variable_type,
            name_token.value,
            iterable,
            body,
            line=for_token.line,
            column=for_token.column,
        )
        node.name_line = name_token.line
        node.name_column = name_token.column
        node.type_position = type_position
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
        const_token = None
        if self.current_token().type == "CONST":
            const_token = self.current_token()
            self.expect("CONST")
            if self.current_token().type == "GLOBAL":
                raise self.error_at(
                    self.current_token(),
                    "`global` comes before `const`",
                    "move this before `const`",
                    "write `global const int NAME = ...;`",
                )

        type_token = self.current_token()
        if type_token.type in type_tokens or (
                self.class_declaration_ahead() and not self.foreign_type(type_token)):
            variable_type = self.parse_type()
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
        elif const_token is not None:
            if type_token.type == "IDENTIFIER" and self.peek(1).type in ("EQUALS", "SEMICOLON"):
                help = f"write the type after `const`, for example `const int {type_token.value} = ...;`"
            else:
                help = f"a constant looks like `const int MAX = 10;` (types: {type_list})"
            raise self.error_at(
                type_token,
                f"expected a type after `const`, found {describe(type_token)}",
                "expected a type here",
                help,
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
        elif const_token is not None and token.type == "SEMICOLON":
            raise self.error_at(
                name_token,
                f"the constant `{name_token.value}` needs a value",
                "no value given",
                f"a constant gets its value once, where it is declared: "
                f"`const {type_token.value} {name_token.value} = ...;`",
            )
        elif token.type in expression_start_tokens and token.line == name_token.line:
            raise self.error_at(
                token,
                f"expected `=` between `{name_token.value}` and {describe(token)}",
                "expected `=` before this",
                f"write `{type_token.value} {name_token.value} = {self.token_text(token)};`",
            )
        self.expect("SEMICOLON")

        node = VariableDeclaration(
            variable_type,
            name_token.value,
            value,
            is_global=is_global,
            line=start_token.line,
            column=start_token.column,
            is_const=const_token is not None,
        )
        node.name_line = name_token.line
        node.name_column = name_token.column
        node.type_column = type_token.column
        node.type_position = (type_token.line, type_token.column,
                              max(1, name_token.column - 1 - type_token.column))
        return self.set_span(node, start_token.line, start_token.column)

    # ------------------------------------------------------------ expressions

    def parse_array_literal(self):
        open_token = self.current_token()
        self.expect("LBRACKET")
        elements = []
        if self.current_token().type != "RBRACKET":
            elements.append(self.parse_expression())
            while self.current_token().type == "COMMA":
                self.expect("COMMA")
                elements.append(self.parse_expression())
        self.expect_closing("RBRACKET", open_token, "array")
        node = ArrayLiteral(elements, line=open_token.line, column=open_token.column)
        return self.set_span(node, open_token.line, open_token.column)

    def parse_new(self):
        """`new int[n]`, `new int[n][]` (an array of n empty `int[]`)."""
        new_token = self.current_token()
        self.expect("NEW")
        type_token = self.current_token()
        if type_token.type == "IDENTIFIER":
            return self.parse_new_object(new_token)
        if type_token.type not in type_tokens:
            raise self.error_at(
                type_token,
                f"expected a type after `new`, found {describe(type_token)}",
                "expected a type here",
                "for example `new int[10]` or `new Point(1, 2)`",
            )
        self.advance()
        return self.parse_new_array(new_token, type_token, type_token.type)

    def parse_new_object(self, new_token):
        """`new Point(1, 2)`, `new shapes.Circle(1.0)`, or an array of
        objects: `new Point[n]`."""
        type_token = self.current_token()
        name = type_token.value
        self.advance()
        if self.current_token().type == "DOT" and self.peek(1).type == "IDENTIFIER":
            self.advance()
            name += "." + self.current_token().value
            self.advance()
        name_length = self.previous.column + self.previous.length - type_token.column
        position = (type_token.line, type_token.column, name_length)
        if self.current_token().type == "LBRACKET":
            node = self.parse_new_array(new_token, type_token, name)
            node.type_position = position
            return node
        open_token = self.current_token()
        if open_token.type != "LPAREN":
            raise self.error_at(
                open_token,
                f"expected `(` after `new {name}`",
                "expected `(...)` here",
                f"write `new {name}(...)` with the constructor's arguments, "
                f"or `new {name}[size]` for an array",
            )
        self.advance()
        arguments = self.parse_function_arguments()
        self.expect_closing("RPAREN", open_token, "argument list")
        node = NewObject(name, arguments, line=new_token.line, column=new_token.column)
        node.type_position = position
        return self.set_span(node, new_token.line, new_token.column)

    def parse_new_array(self, new_token, type_token, element_type):
        """The rest of `new int[n]` (after the element type)."""
        open_token = self.current_token()
        if open_token.type != "LBRACKET":
            raise self.error_at(
                open_token,
                f"expected `[` after `new {type_token.value}`",
                "expected `[size]` here",
                f"write `new {type_token.value}[10]` for an array of 10 elements",
            )
        self.advance()
        if self.current_token().type == "RBRACKET":
            raise self.error_at(
                self.current_token(),
                "`new` needs the size of the array",
                "expected a size here",
                f"write `new {type_token.value}[10]`, or `[]` for an empty array",
            )
        size = self.parse_expression()
        self.expect_closing("RBRACKET", open_token, "array size")
        while self.current_token().type == "LBRACKET":
            bracket = self.current_token()
            if self.peek(1).type != "RBRACKET":
                raise self.error_at(
                    bracket,
                    "only the first size of a nested array can be given",
                    "the inner arrays start empty",
                    f"write `new {type_token.value}[n][]`, then give each element its own "
                    f"`new {type_token.value}[m]`",
                )
            self.advance()
            self.advance()
            element_type += "[]"
        node = NewArray(element_type, size, line=new_token.line, column=new_token.column)
        return self.set_span(node, new_token.line, new_token.column)

    def parse_postfix(self, node):
        """`xs[i]`, `grid[i][j]`, `xs.pop()` after a value."""
        start = expression_span(node)
        while True:
            token = self.current_token()
            if token.type == "LBRACKET":
                self.advance()
                index = self.parse_expression()
                self.expect_closing("RBRACKET", token, "index")
                node = Index(node, index, line=token.line, column=token.column)
            elif token.type == "DOT" and self.peek(1).type == "IDENTIFIER":
                self.advance()
                name_token = self.current_token()
                self.advance()
                open_token = self.current_token()
                if open_token.type != "LPAREN":
                    # `p.x`: a field (the semantic pass explains `xs.length`).
                    node = FieldAccess(node, name_token.value, line=name_token.line, column=name_token.column)
                    node.span = (start[0], start[1], self.previous.line,
                                 self.previous.column + self.previous.length)
                    continue
                self.advance()
                arguments = self.parse_function_arguments()
                self.expect_closing("RPAREN", open_token, "argument list")
                node = MethodCall(node, name_token.value, arguments, line=name_token.line, column=name_token.column)
            else:
                return node
            node.span = (start[0], start[1], self.previous.line, self.previous.column + self.previous.length)

    def parse_value(self):
        return self.parse_postfix(self.parse_primary())

    def parse_primary(self):
        token = self.current_token()
        if token.type == "LBRACKET":
            return self.parse_array_literal()
        if token.type == "THIS":
            self.advance()
            node = This(line=token.line, column=token.column)
            return self.set_span(node, token.line, token.column)
        if token.type == "NEW":
            return self.parse_new()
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
            method_call = (
                following.type == "DOT"
                and self.peek(2).type == "IDENTIFIER"
                and self.peek(3).type == "LPAREN"
            )
            if following.type == "LPAREN" or (method_call and self.is_module_call(token)):
                return self.parse_function_call()
            length_property = (
                following.type == "DOT"
                and self.peek(2).type == "IDENTIFIER"
                and self.peek(2).value in ("length", "size", "len", "count")
                and token.value not in self.import_aliases
            )
            field = (following.type == "DOT" and self.peek(2).type == "IDENTIFIER"
                     and token.value not in self.import_aliases)
            if method_call or length_property or field:
                # `xs.push(v)`, `p.x`: a method or field of a value;
                # parse_postfix reads it (and explains `xs.length`).
                self.advance()
                node = Identifier(token.value, line=token.line, column=token.column)
                return self.set_span(node, token.line, token.column)
            name = self.parse_qualified_name()
            node = Identifier(name, line=token.line, column=token.column)
            return self.set_span(node, token.line, token.column)
        if token.type in type_tokens and self.peek(1).type == "LPAREN":
            return self.parse_conversion()
        if token.type not in value_tokens:
            raise self.value_error(token)
        self.expect(token.type)
        node = Literal(token.value, token.type, line=token.line, column=token.column)
        return self.set_span(node, token.line, token.column)

    def parse_conversion(self):
        """`int(c)`, `char(n)`: the semantic pass checks which ones exist."""
        type_token = self.current_token()
        self.advance()
        open_token = self.current_token()
        self.expect("LPAREN")
        if self.current_token().type == "RPAREN":
            raise self.error_at(
                self.current_token(),
                f"`{type_token.value}(...)` needs a value to convert",
                "expected a value here",
                f"for example `{type_token.value}(x)`",
            )
        value = self.parse_expression()
        self.expect_closing("RPAREN", open_token, f"`{type_token.value}(...)` conversion")
        node = Conversion(type_token.type, value, line=type_token.line, column=type_token.column)
        return self.set_span(node, type_token.line, type_token.column)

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
            if following.type == "LBRACKET":
                help = f"to make an array, write `new {token.value}[size]` or `[...]`"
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
        """`import name;` or `import folder.name;` (top level only).
        `gexo.` is kept for Gexo's own modules (only `gexo.zen` so far) and
        `py.` for Python modules and `c.` for C libraries. Which file a name
        means is worked out later (compiler/modules.py)."""
        token = self.current_token()
        following = self.peek(1)
        if following.type != "IDENTIFIER":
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
        length = end.column + end.length - first.column if end.line == first.line else len(module)
        if parts[0] == "gexo" and module != "gexo.zen":
            raise self.error(
                f"there is no official module `{module}`; the only one so far is `gexo.zen`",
                first.line,
                first.column,
                length,
                "not an official module",
                "names starting with `gexo.` are kept for Gexo's own modules",
            )
        if parts[0] == "py":
            return self.parse_python_import(token, first, parts, length)
        self.expect("SEMICOLON")
        node = Import(module, line=token.line, column=token.column)
        node.module_position = (first.line, first.column, length)
        if module != "gexo.zen":
            self.import_aliases.add(parts[-1])
        if parts[0] == "c" and len(parts) > 1:
            # `import c.sqlite3;` also gives the module `c` (`c.box()`).
            self.import_aliases.add("c")
        return self.set_span(node, token.line, token.column)

    def parse_python_import(self, token, first, parts, length):
        """`import py.math;` or `import py.numpy as np;`: a Python module
        (compiler/py_imports.py). Its name is a `py` value, not a module
        alias, so `math.sqrt(x)` is a method call on it."""
        module = ".".join(parts)
        if len(parts) == 1:
            raise self.error(
                "`import py;` needs the name of a Python module",
                first.line,
                first.column,
                length,
                "no module named",
                "for example `import py.math;`",
            )
        alias = parts[-1]
        alias_token = None
        following = self.current_token()
        if following.type == "IDENTIFIER" and following.value == "as":
            self.advance()
            alias_token = self.current_token()
            if alias_token.type != "IDENTIFIER":
                raise self.error_at(
                    alias_token,
                    f"expected a name after `as`, found {describe(alias_token)}",
                    "expected a name here",
                    f"for example `import {module} as {parts[-1][:2] or 'm'};`",
                )
            alias = alias_token.value
            self.advance()
        self.expect("SEMICOLON")
        node = Import(module, line=token.line, column=token.column)
        node.module_position = (first.line, first.column, length)
        node.python_module = ".".join(parts[1:])
        node.alias = alias
        node.alias_position = ((alias_token.line, alias_token.column, len(alias))
                               if alias_token is not None else (first.line, first.column, length))
        return self.set_span(node, token.line, token.column)

    def parse_class(self):
        """`class Point { fields, a constructor, methods }` (top level only)."""
        class_token = self.current_token()
        self.expect("CLASS")
        name_token = self.current_token()
        if name_token.type != "IDENTIFIER":
            raise self.error_at(
                name_token,
                f"expected a class name after `class`, found {describe(name_token)}",
                "expected a name here",
                "for example `class Point { int x; int y; }`",
            )
        self.advance()
        name = name_token.value
        following = self.current_token()
        if following.type == "COLON" or (following.type == "IDENTIFIER"
                                         and following.value in ("extends", "implements")):
            raise self.error_at(
                following,
                "classes cannot extend other classes yet",
                "inheritance is not supported",
                "Gexo has no inheritance or interfaces yet; give the class the fields "
                "and methods it needs itself (or a field holding the other object)",
            )
        open_token = self.current_token()
        if open_token.type != "LBRACE":
            raise self.missing_block_error(open_token, f"the class `{name}`")
        self.advance()
        fields, methods, constructor = [], [], None
        context = f"the class `{name}`"
        while self.current_token().type != "RBRACE":
            token = self.current_token()
            if token.type == "EOF":
                raise self.unclosed_block_error(open_token, context)
            if token.type == "IDENTIFIER" and token.value in member_modifiers:
                raise self.error_at(
                    token,
                    f"Gexo has no `{token.value}`",
                    "not supported",
                    "remove it: every field and method can be used from anywhere "
                    "(access modifiers and `static` are not part of Gexo yet)",
                )
            if token.type == "CLASS":
                raise self.error_at(
                    token,
                    "a class cannot be declared inside another class",
                    "nested class",
                    f"move it out of `{name}`, to the top level of the file",
                )
            if token.type in ("GLOBAL", "CONST"):
                raise self.error_at(
                    token,
                    f"a field cannot be `{token.value}`",
                    "not allowed in a class",
                    f"declare the field without `{token.value}`, or move the variable "
                    "out of the class",
                )
            if token.type == "IDENTIFIER" and self.peek(1).type == "LPAREN":
                if token.value != name:
                    raise self.error_at(
                        token,
                        f"the method `{token.value}` needs a return type",
                        "expected a type before this",
                        f"write `void {token.value}(...) {{ ... }}` (or another return type); "
                        f"a constructor has the class's name: `{name}(...) {{ ... }}`",
                    )
                if constructor is not None:
                    raise self.error_at(
                        token,
                        f"the class `{name}` already has a constructor",
                        "second constructor",
                        "a class has at most one constructor (Gexo has no overloading)",
                        [Note("the first constructor is here", constructor.name_line,
                              constructor.name_column, len(name))],
                    )
                constructor = self.parse_constructor(name)
                continue
            is_type = token.type in return_type_tokens or (
                self.class_declaration_ahead() and not self.foreign_type(token))
            if not is_type:
                if self.foreign_type(token) and self.peek(1).type == "IDENTIFIER":
                    raise self.keyword_mistake(token)
                raise self.error_at(
                    token,
                    f"expected a field, a constructor or a method in the class `{name}`, "
                    f"found {describe(token)}",
                    "unexpected here",
                    f"a field looks like `int x;`, a method like `int sum() {{ ... }}`, "
                    f"the constructor like `{name}(int x) {{ ... }}`",
                )
            size = self.type_size(0)
            if self.peek(size).type == "IDENTIFIER" and self.peek(size + 1).type == "LPAREN":
                method = self.parse_function()
                method.member_name = method.name
                method.local_name = method.name
                method.name = f"{name}.{method.name}"
                methods.append(method)
                continue
            if token.type == "VOID_TYPE":
                raise self.error_at(token, "a field cannot have the type `void`", "not allowed here",
                                    f"give the field a type: {type_list} or a class")
            fields.append(self.parse_variable_declaration())
        self.expect("RBRACE")
        node = ClassDef(name, fields, constructor, methods, line=class_token.line, column=class_token.column)
        node.name_line = name_token.line
        node.name_column = name_token.column
        return self.set_span(node, class_token.line, class_token.column)

    def parse_constructor(self, class_name):
        """`Point(int x, int y) { ... }` inside `class Point`."""
        name_token = self.current_token()
        self.advance()
        open_token = self.current_token()
        self.expect("LPAREN")
        positions = []
        parameters = self.parse_parameters(positions)
        self.expect_closing("RPAREN", open_token, "parameter list")
        signature_end = self.previous
        body = self.parse_block(f"the constructor of `{class_name}`")
        node = FunctionDef("VOID_TYPE", f"{class_name}.new", parameters, body,
                           line=name_token.line, column=name_token.column)
        node.is_constructor = True
        node.member_name = "new"
        node.local_name = class_name
        node.name_line = name_token.line
        node.name_column = name_token.column
        node.parameter_positions = positions
        node.signature_span = (name_token.line, name_token.column, signature_end.line,
                               signature_end.column + 1)
        node.close_line = self.previous.line
        node.close_column = self.previous.column
        return self.set_span(node, name_token.line, name_token.column)

    def parse_builtin(self):
        """`builtin float sqrt(float x);` (standard library files only): a
        function the GVM provides, declared with its types and no body."""
        keyword = self.current_token()
        self.expect("IDENTIFIER")
        return_type_token = self.current_token()
        if return_type_token.type not in return_type_tokens and return_type_token.type != "IDENTIFIER":
            raise self.error_at(return_type_token, "expected a return type after `builtin`")
        return_type = self.parse_type(allow_void=True)
        name_token = self.current_token()
        self.expect("IDENTIFIER")
        open_token = self.current_token()
        self.expect("LPAREN")
        positions = []
        parameters = self.parse_parameters(positions)
        self.expect_closing("RPAREN", open_token, "parameter list")
        signature_end = self.previous
        self.expect("SEMICOLON")
        node = FunctionDef(
            return_type,
            name_token.value,
            parameters,
            [],
            line=keyword.line,
            column=keyword.column,
        )
        node.builtin = True
        node.name_line = name_token.line
        node.name_column = name_token.column
        node.parameter_positions = positions
        node.signature_span = (
            return_type_token.line,
            return_type_token.column,
            signature_end.line,
            signature_end.column + 1,
        )
        return self.set_span(node, keyword.line, keyword.column)

    def parse_program(self):
        start_token = self.current_token()
        statements = []
        while self.current_token().type != "EOF":
            token = self.current_token()
            if token.type == "IDENTIFIER" and token.value == "import":
                statements.append(self.parse_import())
            elif token.type == "CLASS":
                statements.append(self.parse_class())
            elif (token.type == "IDENTIFIER" and token.value == "builtin" and self.allow_builtin
                  and self.peek(1).type in return_type_tokens + ["IDENTIFIER"]):
                statements.append(self.parse_builtin())
            elif self.is_extern():
                statements.extend(self.parse_extern())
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
