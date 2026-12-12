import os

try:
    from compiler.diagnostics import Diagnostic, make_error
except ImportError:
    from diagnostics import Diagnostic, make_error

dictionary = {
    "global": "GLOBAL",
    "void": "VOID_TYPE",
    "string": "STRING_TYPE",
    "int": "INT_TYPE",
    "float": "FLOAT_TYPE",
    "bool": "BOOL_TYPE",
    "if": "IF",
    "else": "ELSE",
    "true": "TRUE",
    "false": "FALSE",
    "print": "PRINT",
    "println": "PRINTLN",
    "while": "WHILE",
    "for": "FOR",
    "return": "RETURN",
    "break": "BREAK",
    "continue": "CONTINUE",
}
operators = {
    "+": "PLUS",
    "-": "MINUS",
    "*": "STAR",
    "/": "SLASH",
    "%": "PERCENT",
    "<": "LESS",
    ">": "GREATER",
    "!": "NOT",
}
two_digit_operators = {
    "==": "EQUAL_EQUAL",
    "!=": "NOT_EQUAL",
    "<=": "LESS_EQUAL",
    ">=": "GREATER_EQUAL",
    "&&": "AND",
    "||": "OR",
    "+=": "PLUS_EQUALS",
    "-=": "MINUS_EQUALS",
    "*=": "STAR_EQUALS",
    "/=": "SLASH_EQUALS",
    "++": "PLUS_PLUS",
    "--": "MINUS_MINUS",
}
punctuation = {
    "(": "LPAREN",
    ")": "RPAREN",
    "{": "LBRACE",
    "}": "RBRACE",
    "[": "LBRACKET",
    "]": "RBRACKET",
    ",": "COMMA",
    ".": "DOT",
}


class Token:
    def __init__(self, type, value, line, column, length=None):
        self.type = type
        self.value = value
        self.line = line
        self.column = column
        # How many characters the token takes in the source.
        self.length = len(value) if length is None else length


def syntax_error(message, line, column, length=1, label=None, help=None, notes=None):
    return make_error(
        SyntaxError,
        Diagnostic("syntax", message, line, column, length, label, help, notes),
    )


# Characters Gexo does not know, with a hint for the usual reason they appear.
unknown_character_help = {
    "&": "for \"and\" write `&&`",
    "|": "for \"or\" write `||`",
    "#": "comments start with `//` (or `/* ... */` for several lines)",
    "'": 'strings use double quotes, like `"text"`',
    ":": "Gexo starts blocks with `{` and ends them with `}`, not with `:`",
    "^": "Gexo has no `^` operator; multiply instead, for example `x * x`",
    "?": "Gexo has no `? :` operator; use `if (...) { ... } else { ... }`",
    "`": 'strings use double quotes, like `"text"`',
    "\\": "a backslash is only allowed inside a string",
}


def _unknown_character(source, i, line, column):
    char = source[i]
    help = unknown_character_help.get(char)
    if char == "'":
        end = source.find("'", i + 1)
        newline = source.find("\n", i + 1)
        if end != -1 and (newline == -1 or end < newline):
            inner = source[i + 1 : end]
            help = f'strings use double quotes: write `"{inner}"`'
    if char == ":":
        line_start = source.rfind("\n", 0, i) + 1
        words = source[line_start:i].split()
        first = words[0] if words else ""
        if first == "for":
            help = "Gexo for-loops look like `for (int i = 0; i < 10; i++) { ... }`"
        elif first in ("def", "fn", "func", "function"):
            help = "functions look like `int name(int a) { ... }`, with braces instead of `:`"
        elif first in ("if", "elif", "else", "while"):
            help = "Gexo uses braces instead of `:`, for example `if (x > 0) { ... }`"
    if help is None:
        help = "remove it, or put it inside a string"
    return syntax_error(
        f"unexpected character {char!r}",
        line,
        column,
        1,
        "Gexo does not know this character",
        help,
    )


def lex(source):
    tokens = []
    i = 0
    line = 1
    column = 1
    start_line = 1
    start_column = 1

    while i < len(source):
        if source[i].isalpha() or source[i] == "_":
            word = ""
            start_line = line
            start_column = column

            while i < len(source) and (source[i].isalnum() or source[i] == "_"):
                word += source[i]
                i += 1
                column += 1

            if word in dictionary:
                kind = dictionary.get(word)
            else:
                kind = "IDENTIFIER"

            tokens.append(Token(kind, word, start_line, start_column))

        elif source[i].isdigit():
            word = ""
            start_line = line
            start_column = column
            is_float = False

            while i < len(source):
                if source[i].isdigit():
                    word += source[i]
                elif source[i] == ".":
                    if is_float:
                        raise syntax_error(
                            "a number can only contain one `.`",
                            line,
                            column,
                            1,
                            "second `.` in this number",
                            "remove the extra `.`, for example `3.14`",
                        )
                    is_float = True
                    word += source[i]
                else:
                    break

                i += 1
                column += 1

            if word.endswith("."):
                raise syntax_error(
                    "a number cannot end with `.`",
                    start_line,
                    start_column,
                    len(word),
                    "this number ends with `.`",
                    f"write `{word}0` for a float or `{word[:-1]}` for an int",
                )

            if is_float:
                kind = "FLOAT"
            else:
                kind = "INTEGER"

            tokens.append(Token(kind, word, start_line, start_column))

        elif source[i] == "/" and i + 1 < len(source) and source[i + 1] == "/":
            while i < len(source) and source[i] != "\n":
                i += 1
                column += 1

        elif source[i] == "/" and i + 1 < len(source) and source[i + 1] == "*":
            comment_line = line
            comment_column = column
            i += 2
            column += 2
            closed = False

            while i < len(source):
                if source[i] == "*" and i + 1 < len(source) and source[i + 1] == "/":
                    i += 2
                    column += 2
                    closed = True
                    break

                if source[i] == "\n":
                    line += 1
                    column = 1
                else:
                    column += 1

                i += 1

            if not closed:
                raise syntax_error(
                    "unterminated comment",
                    comment_line,
                    comment_column,
                    2,
                    "this comment is never closed",
                    "add `*/` where the comment should end",
                )

        elif source[i] in punctuation:
            tokens.append(Token(punctuation[source[i]], source[i], line, column))
            i += 1
            column += 1

        elif i + 1 < len(source) and source[i] + source[i + 1] in two_digit_operators:
            two = source[i] + source[i + 1]
            tokens.append(Token(two_digit_operators[two], two, line, column))
            i += 2
            column += 2

        elif source[i] in operators:
            tokens.append(Token(operators[source[i]], source[i], line, column))
            i += 1
            column += 1

        elif source[i] == "=":
            tokens.append(Token("EQUALS", "=", line, column))
            i += 1
            column += 1

        elif source[i] == ";":
            tokens.append(Token("SEMICOLON", ";", line, column))
            i += 1
            column += 1

        elif source[i] == '"':
            start_line = line
            start_column = column
            word = ""
            i += 1
            column += 1
            closed = False

            while i < len(source):
                if source[i] == '"':
                    i += 1
                    column += 1
                    closed = True
                    break

                if source[i] == "\n":
                    break

                word += source[i]
                i += 1
                column += 1

            if not closed:
                raise syntax_error(
                    "unterminated string",
                    start_line,
                    start_column,
                    len(word) + 1,
                    "this string has no closing `\"`",
                    'add a closing `"` before the end of the line '
                    "(a string cannot span several lines)",
                )

            tokens.append(Token("STRING", word, start_line, start_column, len(word) + 2))

        elif source[i] == "\n":
            line += 1
            column = 1
            i += 1

        elif source[i].isspace():
            column += 1
            i += 1

        else:
            raise _unknown_character(source, i, line, column)

    tokens.append(Token("EOF", "", line, column, 0))
    return tokens


def lex_example():
    path = os.path.join(os.path.dirname(__file__), "..", "examples", "hello.gx")
    with open(path) as f:
        source = f.read()
    return lex(source)


if __name__ == "__main__":
    tokens = lex_example()
    for token in tokens:
        print(f"{token.type} {token.value!r} line {token.line} col {token.column}")
