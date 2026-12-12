class ASTNode:
    def __init__(self, line=None, column=None):
        self.line = line
        self.column = column


class Literal(ASTNode):
    def __init__(self, value, type, line=None, column=None):
        super().__init__(line, column)
        self.value = value
        self.type = type

    def __repr__(self):
        return f"Literal(type={self.type!r}, value={self.value!r})"


class Identifier(ASTNode):
    def __init__(self, name, line=None, column=None):
        super().__init__(line, column)
        self.name = name

    def __repr__(self):
        return f"Identifier(name={self.name!r})"


class BinaryOp(ASTNode):
    def __init__(self, left, operator, right, line=None, column=None):
        super().__init__(line, column)
        self.left = left
        self.operator = operator
        self.right = right

    def __repr__(self):
        return f"BinaryOp(left={self.left!r}, operator={self.operator!r}, right={self.right!r})"


class UnaryOp(ASTNode):
    def __init__(self, operator, operand, line=None, column=None):
        super().__init__(line, column)
        self.operator = operator
        self.operand = operand

    def __repr__(self):
        return f"UnaryOp(operator={self.operator!r}, operand={self.operand!r})"


class FunctionCall(ASTNode):
    def __init__(self, name, arguments, line=None, column=None):
        super().__init__(line, column)
        self.name = name
        self.arguments = arguments

    def __repr__(self):
        return f"FunctionCall(name={self.name!r}, arguments={self.arguments!r})"


class VariableDeclaration(ASTNode):
    def __init__(self, type, name, value=None, is_global=False, line=None, column=None):
        super().__init__(line, column)
        self.type = type
        self.name = name
        self.value = value
        self.is_global = is_global

    def __repr__(self):
        return (
            f"VariableDeclaration(type={self.type!r}, name={self.name!r}, "
            f"value={self.value!r}, is_global={self.is_global!r})"
        )


class Assignment(ASTNode):
    def __init__(self, name, operator, value, line=None, column=None):
        super().__init__(line, column)
        self.name = name
        self.operator = operator
        self.value = value

    def __repr__(self):
        return (
            f"Assignment(name={self.name!r}, operator={self.operator!r}, "
            f"value={self.value!r})"
        )


class Increment(ASTNode):
    def __init__(self, name, operator, line=None, column=None):
        super().__init__(line, column)
        self.name = name
        self.operator = operator

    def __repr__(self):
        return f"Increment(name={self.name!r}, operator={self.operator!r})"


class Print(ASTNode):
    def __init__(self, value, newline=False, line=None, column=None):
        super().__init__(line, column)
        self.value = value
        self.newline = newline

    def __repr__(self):
        return f"Print(newline={self.newline!r}, value={self.value!r})"


class If(ASTNode):
    def __init__(self, condition, body, else_body=None, line=None, column=None):
        super().__init__(line, column)
        self.condition = condition
        self.body = body
        self.else_body = else_body

    def __repr__(self):
        return (
            f"If(condition={self.condition!r}, body={self.body!r}, "
            f"else_body={self.else_body!r})"
        )


class While(ASTNode):
    def __init__(self, condition, body, line=None, column=None):
        super().__init__(line, column)
        self.condition = condition
        self.body = body

    def __repr__(self):
        return f"While(condition={self.condition!r}, body={self.body!r})"


class For(ASTNode):
    def __init__(self, init, condition, update, body, line=None, column=None):
        super().__init__(line, column)
        self.init = init
        self.condition = condition
        self.update = update
        self.body = body

    def __repr__(self):
        return (
            f"For(init={self.init!r}, condition={self.condition!r}, "
            f"update={self.update!r}, body={self.body!r})"
        )


class FunctionDef(ASTNode):
    def __init__(self, return_type, name, parameters, body, line=None, column=None):
        super().__init__(line, column)
        self.return_type = return_type
        self.name = name
        self.parameters = parameters
        self.body = body

    def __repr__(self):
        return (
            f"FunctionDef(return_type={self.return_type!r}, name={self.name!r}, "
            f"parameters={self.parameters!r}, body={self.body!r})"
        )


class Return(ASTNode):
    def __init__(self, value=None, line=None, column=None):
        super().__init__(line, column)
        self.value = value

    def __repr__(self):
        return f"Return(value={self.value!r})"


class Break(ASTNode):
    """`break;`: leaves the innermost loop."""

    def __repr__(self):
        return "Break()"


class Continue(ASTNode):
    """`continue;`: goes on with the next round of the innermost loop."""

    def __repr__(self):
        return "Continue()"


class Import(ASTNode):
    """`import gexo.zen;`: the only import there is (an easter egg)."""

    def __init__(self, module, line=None, column=None):
        super().__init__(line, column)
        self.module = module

    def __repr__(self):
        return f"Import(module={self.module!r})"


class Program(ASTNode):
    def __init__(self, statements, line=None, column=None):
        super().__init__(line, column)
        self.statements = statements

    def __repr__(self):
        return f"Program(statements={self.statements!r})"


operator_symbols = {
    "PLUS": "+",
    "MINUS": "-",
    "STAR": "*",
    "SLASH": "/",
    "PERCENT": "%",
    "LESS": "<",
    "GREATER": ">",
    "LESS_EQUAL": "<=",
    "GREATER_EQUAL": ">=",
    "EQUAL_EQUAL": "==",
    "NOT_EQUAL": "!=",
    "AND": "AND",
    "OR": "OR",
    "NOT": "NOT",
}


def format_expression(node):
    if isinstance(node, Literal):
        return node.value

    if isinstance(node, Identifier):
        return node.name

    if isinstance(node, UnaryOp):
        operand = format_expression(node.operand)
        if isinstance(node.operand, BinaryOp):
            operand = f"({operand})"
        return f"{operator_symbols[node.operator]} {operand}"

    if isinstance(node, FunctionCall):
        formatted_arguments = []
        for argument in node.arguments:
            formatted_arguments.append(format_expression(argument))
        arguments_text = ", ".join(formatted_arguments)
        return f"{node.name}({arguments_text})"

    if isinstance(node, BinaryOp):
        left = format_expression(node.left)
        right = format_expression(node.right)
        if isinstance(node.left, BinaryOp):
            left = f"({left})"
        if isinstance(node.right, BinaryOp):
            right = f"({right})"
        return f"{left} {operator_symbols[node.operator]} {right}"

    raise ValueError(f"Unknown expression node: {node!r}")


def print_statement(statement, indent=0):
    padding = "    " * indent

    if isinstance(statement, Program):
        for inner in statement.statements:
            print_statement(inner, indent)
        return

    if isinstance(statement, FunctionDef):
        print(
            f"{padding}FunctionDef(return_type={statement.return_type!r}, "
            f"name={statement.name!r}, parameters={statement.parameters!r})"
        )
        for inner in statement.body:
            print_statement(inner, indent + 1)
        return

    if isinstance(statement, If):
        print(f"{padding}if {format_expression(statement.condition)}")
        for inner in statement.body:
            print_statement(inner, indent + 1)
        if statement.else_body is not None:
            print(f"{padding}else")
            for inner in statement.else_body:
                print_statement(inner, indent + 1)
        return

    if isinstance(statement, For):
        print(f"{padding}for {format_expression(statement.condition)}")
        print(f"{padding}  init:   ", end="")
        print_statement(statement.init)
        print(f"{padding}  update: ", end="")
        print_statement(statement.update)
        for inner in statement.body:
            print_statement(inner, indent + 1)
        return

    if isinstance(statement, While):
        print(f"{padding}while {format_expression(statement.condition)}")
        for inner in statement.body:
            print_statement(inner, indent + 1)
        return

    if isinstance(statement, VariableDeclaration):
        value = None
        if statement.value is not None:
            value = format_expression(statement.value)
        print(
            f"{padding}VariableDeclaration(type={statement.type!r}, "
            f"name={statement.name!r}, value={value!r}, "
            f"is_global={statement.is_global!r})"
        )
        return

    if isinstance(statement, Assignment):
        value = format_expression(statement.value)
        print(
            f"{padding}Assignment(name={statement.name!r}, "
            f"operator={statement.operator!r}, value={value!r})"
        )
        return

    if isinstance(statement, Increment):
        print(
            f"{padding}Increment(name={statement.name!r}, "
            f"operator={statement.operator!r})"
        )
        return

    if isinstance(statement, Print):
        value = None
        if statement.value is not None:
            value = format_expression(statement.value)
        print(f"{padding}Print(newline={statement.newline!r}, value={value!r})")
        return

    if isinstance(statement, Return):
        value = None
        if statement.value is not None:
            value = format_expression(statement.value)
        print(f"{padding}Return(value={value!r})")
        return

    if isinstance(statement, FunctionCall):
        formatted_arguments = [format_expression(a) for a in statement.arguments]
        print(
            f"{padding}FunctionCall(name={statement.name!r}, "
            f"arguments={formatted_arguments!r})"
        )
        return

    print(f"{padding}{statement!r}")


if __name__ == "__main__":
    from lexer import lex_example
    from parser import Parser
    from ast_nodes import print_statement

    tokens = lex_example()
    parser = Parser(tokens)
    try:
        program = parser.parse_program()
        print_statement(program)
    except SyntaxError as error:
        print(f"Syntax error: {error}")
