def _char_source(value):
    try:
        from compiler.lexer import char_source
    except ImportError:
        from lexer import char_source
    return char_source(value)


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


class Conversion(ASTNode):
    """`int(c)` or `char(n)`: a value turned into another type."""

    def __init__(self, type, value, line=None, column=None):
        super().__init__(line, column)
        self.type = type
        self.value = value

    def __repr__(self):
        return f"Conversion(type={self.type!r}, value={self.value!r})"


class VariableDeclaration(ASTNode):
    def __init__(self, type, name, value=None, is_global=False, line=None, column=None,
                 is_const=False):
        super().__init__(line, column)
        self.type = type
        self.name = name
        self.value = value
        self.is_global = is_global
        self.is_const = is_const

    def __repr__(self):
        const = ", is_const=True" if self.is_const else ""
        return (
            f"VariableDeclaration(type={self.type!r}, name={self.name!r}, "
            f"value={self.value!r}, is_global={self.is_global!r}{const})"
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


class ArrayLiteral(ASTNode):
    """`[1, 2, 3]`. The semantic check sets `resolved_type` (for `[]` it
    comes from where the value goes, e.g. `int[] e = [];`)."""

    def __init__(self, elements, line=None, column=None):
        super().__init__(line, column)
        self.elements = elements
        self.resolved_type = None

    def __repr__(self):
        return f"ArrayLiteral(elements={self.elements!r})"


class NewArray(ASTNode):
    """`new int[n]`: an array of `size` zero values of `element_type`."""

    def __init__(self, element_type, size, line=None, column=None):
        super().__init__(line, column)
        self.element_type = element_type
        self.size = size

    def __repr__(self):
        return f"NewArray(element_type={self.element_type!r}, size={self.size!r})"


class Index(ASTNode):
    """`xs[i]`."""

    def __init__(self, array, index, line=None, column=None):
        super().__init__(line, column)
        self.array = array
        self.index = index

    def __repr__(self):
        return f"Index(array={self.array!r}, index={self.index!r})"


class IndexAssignment(ASTNode):
    """`xs[i] = v;`, `xs[i] += v;` (`target` is an `Index`)."""

    def __init__(self, target, operator, value, line=None, column=None):
        super().__init__(line, column)
        self.target = target
        self.operator = operator
        self.value = value

    def __repr__(self):
        return (
            f"IndexAssignment(target={self.target!r}, operator={self.operator!r}, "
            f"value={self.value!r})"
        )


class IndexIncrement(ASTNode):
    """`xs[i]++;` and `xs[i]--;`."""

    def __init__(self, target, operator, line=None, column=None):
        super().__init__(line, column)
        self.target = target
        self.operator = operator

    def __repr__(self):
        return f"IndexIncrement(target={self.target!r}, operator={self.operator!r})"


class MethodCall(ASTNode):
    """`xs.push(v)`, `xs.pop()` (arrays) or `p.move(1)` (an object's method)."""

    def __init__(self, object, name, arguments, line=None, column=None):
        super().__init__(line, column)
        self.object = object
        self.name = name
        self.arguments = arguments

    def __repr__(self):
        return (
            f"MethodCall(object={self.object!r}, name={self.name!r}, "
            f"arguments={self.arguments!r})"
        )


class ForEach(ASTNode):
    """`for (int x : xs) { ... }`."""

    def __init__(self, type, name, iterable, body, line=None, column=None):
        super().__init__(line, column)
        self.type = type
        self.name = name
        self.iterable = iterable
        self.body = body

    def __repr__(self):
        return (
            f"ForEach(type={self.type!r}, name={self.name!r}, "
            f"iterable={self.iterable!r}, body={self.body!r})"
        )


class ClassDef(ASTNode):
    """`class Point { int x; Point(int x) { ... } int sum() { ... } }`.

    `fields` are VariableDeclarations (their value, if any, is the field's
    initializer); `constructor` is a FunctionDef (return type void) or
    None; `methods` are FunctionDefs. The parser names each method
    `Class.method` (the constructor `Class.new`); `member_name` is the
    part after the class name."""

    def __init__(self, name, fields, constructor, methods, line=None, column=None):
        super().__init__(line, column)
        self.name = name
        self.fields = fields
        self.constructor = constructor
        self.methods = methods

    def __repr__(self):
        return (
            f"ClassDef(name={self.name!r}, fields={self.fields!r}, "
            f"constructor={self.constructor!r}, methods={self.methods!r})"
        )


class NewObject(ASTNode):
    """`new Point(1, 2)`: a new object of `class_name`, made by its constructor."""

    def __init__(self, class_name, arguments, line=None, column=None):
        super().__init__(line, column)
        self.class_name = class_name
        self.arguments = arguments

    def __repr__(self):
        return f"NewObject(class_name={self.class_name!r}, arguments={self.arguments!r})"


class FieldAccess(ASTNode):
    """`p.x`, `this.x`, `a.next.value`."""

    def __init__(self, object, name, line=None, column=None):
        super().__init__(line, column)
        self.object = object
        self.name = name

    def __repr__(self):
        return f"FieldAccess(object={self.object!r}, name={self.name!r})"


class FieldAssignment(ASTNode):
    """`p.x = v;`, `p.x += v;` (`target` is a `FieldAccess`)."""

    def __init__(self, target, operator, value, line=None, column=None):
        super().__init__(line, column)
        self.target = target
        self.operator = operator
        self.value = value

    def __repr__(self):
        return (
            f"FieldAssignment(target={self.target!r}, operator={self.operator!r}, "
            f"value={self.value!r})"
        )


class FieldIncrement(ASTNode):
    """`p.x++;` and `p.x--;`."""

    def __init__(self, target, operator, line=None, column=None):
        super().__init__(line, column)
        self.target = target
        self.operator = operator

    def __repr__(self):
        return f"FieldIncrement(target={self.target!r}, operator={self.operator!r})"


class This(ASTNode):
    """`this`: the object a method or constructor runs for."""

    def __repr__(self):
        return "This()"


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


type_keywords = {
    "INT_TYPE": "int",
    "FLOAT_TYPE": "float",
    "STRING_TYPE": "string",
    "BOOL_TYPE": "bool",
    "CHAR_TYPE": "char",
}


def format_expression(node):
    if isinstance(node, This):
        return "this"

    if isinstance(node, Literal):
        if node.type == "CHAR":
            return _char_source(node.value)
        return node.value

    if isinstance(node, Conversion):
        return f"{type_keywords.get(node.type, node.type)}({format_expression(node.value)})"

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

    if isinstance(node, ArrayLiteral):
        return "[" + ", ".join(str(format_expression(e)) for e in node.elements) + "]"

    if isinstance(node, NewArray):
        return f"new {node.element_type}[{format_expression(node.size)}]"

    if isinstance(node, Index):
        return f"{format_expression(node.array)}[{format_expression(node.index)}]"

    if isinstance(node, MethodCall):
        arguments_text = ", ".join(str(format_expression(a)) for a in node.arguments)
        return f"{format_expression(node.object)}.{node.name}({arguments_text})"

    if isinstance(node, FieldAccess):
        return f"{format_expression(node.object)}.{node.name}"

    if isinstance(node, NewObject):
        arguments_text = ", ".join(str(format_expression(a)) for a in node.arguments)
        return f"new {node.class_name}({arguments_text})"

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
