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
    )
    from compiler.diagnostics import Diagnostic, Note, closest_name, make_error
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
    )
    from diagnostics import Diagnostic, Note, closest_name, make_error


literal_to_type = {
    "INTEGER": "INT_TYPE",
    "FLOAT": "FLOAT_TYPE",
    "STRING": "STRING_TYPE",
    "TRUE": "BOOL_TYPE",
    "FALSE": "BOOL_TYPE",
}

numeric_types = ["INT_TYPE", "FLOAT_TYPE"]

math_operators = ["PLUS", "MINUS", "STAR", "SLASH", "PERCENT"]

ordering_operators = ["LESS", "GREATER", "LESS_EQUAL", "GREATER_EQUAL"]

equality_operators = ["EQUAL_EQUAL", "NOT_EQUAL"]

logic_operators = ["AND", "OR"]

compound_assignment_operators = [
    "PLUS_EQUALS",
    "MINUS_EQUALS",
    "STAR_EQUALS",
    "SLASH_EQUALS",
]



type_names = {
    "INT_TYPE": "int",
    "FLOAT_TYPE": "float",
    "STRING_TYPE": "string",
    "BOOL_TYPE": "bool",
    "VOID_TYPE": "void",
}

sample_values = {
    "INT_TYPE": "5",
    "FLOAT_TYPE": "1.5",
    "STRING_TYPE": '"text"',
    "BOOL_TYPE": "true",
}

symbols = {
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
    "AND": "&&",
    "OR": "||",
    "NOT": "!",
    "EQUALS": "=",
    "PLUS_EQUALS": "+=",
    "MINUS_EQUALS": "-=",
    "STAR_EQUALS": "*=",
    "SLASH_EQUALS": "/=",
    "PLUS_PLUS": "++",
    "MINUS_MINUS": "--",
}

builtin_functions = ["print", "println"]


def type_name(type_token):
    return type_names.get(type_token, type_token)


def a_type(type_token):
    if type_token == "VOID_TYPE":
        return "nothing (void)"
    name = type_name(type_token)
    article = "an" if name[0] in "aeiou" else "a"
    return f"{article} {name}"


def expression_text(node):
    """Source-like text of an expression, for help messages."""
    if isinstance(node, Literal):
        if node.type == "STRING":
            return f'"{node.value}"'
        return node.value
    if isinstance(node, Identifier):
        return node.name
    if isinstance(node, FunctionCall):
        arguments = ", ".join(expression_text(a) for a in node.arguments)
        return f"{node.name}({arguments})"
    if isinstance(node, UnaryOp):
        operand = expression_text(node.operand)
        if isinstance(node.operand, BinaryOp):
            operand = f"({operand})"
        return f"{symbols.get(node.operator, node.operator)}{operand}"
    if isinstance(node, BinaryOp):
        left = expression_text(node.left)
        right = expression_text(node.right)
        if isinstance(node.left, BinaryOp):
            left = f"({left})"
        if isinstance(node.right, BinaryOp):
            right = f"({right})"
        return f"{left} {symbols.get(node.operator, node.operator)} {right}"
    return "..."


def location(node):
    """(line, column, length) of a node's source text; length covers the first line."""
    span = getattr(node, "span", None)
    if span is None:
        return (node.line, node.column, 1)
    line, column, end_line, end_column = span
    if end_line != line:
        return (line, column, 10**6)
    return (line, column, max(1, end_column - column))


def bool_help(type_token, node, keyword=None):
    """How to turn a non-bool into a bool, e.g. for an `if` condition."""
    text = expression_text(node)
    comparisons = {
        "INT_TYPE": f"{text} != 0",
        "FLOAT_TYPE": f"{text} != 0.0",
        "STRING_TYPE": f'{text} != ""',
    }
    if type_token not in comparisons:
        return None
    if keyword:
        return f"compare it to get a bool, for example `{keyword} ({comparisons[type_token]})`"
    return f"compare it to get a bool, for example `{comparisons[type_token]}`"


def mismatch_help(expected, actual, node, example_prefix=""):
    """A concrete fix for a value of type `actual` where `expected` is needed."""
    literal = node if isinstance(node, Literal) else None
    value = literal.value if literal else None
    if literal:
        if expected == "FLOAT_TYPE" and actual == "INT_TYPE":
            return f"write `{value}.0` to make it a float"
        if expected == "INT_TYPE" and actual == "FLOAT_TYPE":
            whole = value.split(".")[0] or "0"
            return f"write `{whole}`; Gexo does not turn floats into ints automatically"
        if expected in ("INT_TYPE", "FLOAT_TYPE") and actual == "STRING_TYPE":
            if value.strip().replace(".", "", 1).lstrip("-").isdigit():
                return f"remove the quotes: `{value.strip()}`"
        if expected == "STRING_TYPE" and actual in ("INT_TYPE", "FLOAT_TYPE", "BOOL_TYPE"):
            return f'put it in quotes: `"{value}"`'
        if expected == "BOOL_TYPE" and actual == "STRING_TYPE" and value in ("true", "false"):
            return f"remove the quotes: `{value}`"
        if expected == "BOOL_TYPE" and actual == "INT_TYPE" and value in ("0", "1"):
            return "use `true` or `false`"
    if expected == "BOOL_TYPE":
        help = bool_help(actual, node)
        if help:
            return help
    if {expected, actual} == {"INT_TYPE", "FLOAT_TYPE"}:
        return (
            f"Gexo does not convert between int and float automatically; "
            f"use {a_type(expected)} value here"
        )
    if expected == "STRING_TYPE" and actual in numeric_types:
        return "Gexo does not turn numbers into strings automatically; use a string here"
    if expected in sample_values:
        return (
            f"use {a_type(expected)} value, for example "
            f"`{example_prefix}{sample_values[expected]}{';' if example_prefix else ''}`"
        )
    return None


class SemanticError(Exception):
    pass


class SemanticAnalyzer:
    def __init__(self):
        self.functions = {}
        self.global_variables = {}
        self.scopes = []
        self.current_function_return_type = None
        # Positions for messages, kept apart from the tables above (they are printed).
        self.function_nodes = {}
        self.global_positions = {}
        self.scope_positions = []
        self.current_function = None
        # How many loops the statement being checked is inside (for `break`).
        self.loop_depth = 0
        self.declarations = []

    # ---------------------------------------------------------------- helpers

    def error(self, message, where=None, label=None, help=None, notes=None):
        if where is None:
            return SemanticError(message)
        if not isinstance(where, tuple):
            where = location(where)
        line, column, length = where
        if line is None:
            return SemanticError(message)
        return make_error(
            SemanticError,
            Diagnostic("semantic", message, line, column, length, label, help, notes),
        )

    def signature_note(self, name, message=None):
        node = self.function_nodes.get(name)
        if node is None or not hasattr(node, "signature_span"):
            return []
        line, column, end_line, end_column = node.signature_span
        length = end_column - column if end_line == line else 10**6
        return [Note(message or f"`{name}` is defined here", line, column, length)]

    def name_position(self, node):
        line = getattr(node, "name_line", node.line)
        column = getattr(node, "name_column", node.column)
        return (line, column, len(node.name))

    def collect_declarations(self, statements, function):
        """Every variable declaration in the program, for "declared later" hints."""
        for node in statements:
            if isinstance(node, VariableDeclaration):
                self.declarations.append((node, function))
            elif isinstance(node, FunctionDef):
                self.collect_declarations(node.body, node.name)
            elif isinstance(node, If):
                self.collect_declarations(node.body, function)
                if node.else_body is not None:
                    self.collect_declarations(node.else_body, function)
            elif isinstance(node, While):
                self.collect_declarations(node.body, function)
            elif isinstance(node, For):
                self.collect_declarations([node.init], function)
                self.collect_declarations(node.body, function)

    def visible_variable_names(self):
        names = list(self.global_variables)
        for scope in self.scopes:
            names.extend(scope)
        return names

    # ------------------------------------------------------------ the checks

    def analyze(self, program):
        if not isinstance(program, Program):
            raise SemanticError("Expected a Program AST node")
        self.collect_declarations(program.statements, None)
        self.register_functions(program)
        for statement in program.statements:
            self.check_statement(statement)

    def register_functions(self, program):
        for statement in program.statements:
            if isinstance(statement, FunctionDef):
                if statement.name in self.functions:
                    first = self.function_nodes[statement.name]
                    raise self.error(
                        f"function `{statement.name}` is already defined",
                        self.name_position(statement),
                        "defined again here",
                        "rename one of them; Gexo has no overloading "
                        "(two functions cannot share a name)",
                        [Note("first defined here", *self.name_position(first))],
                    )
                seen_names = []
                parameter_types = []
                positions = getattr(statement, "parameter_positions", None)
                for index, param in enumerate(statement.parameters):
                    if param["name"] in seen_names:
                        where = (statement.line, statement.column, 1)
                        notes = []
                        if positions:
                            where = positions[index]
                            first = positions[seen_names.index(param["name"])]
                            notes = [Note("first used here", *first)]
                        raise self.error(
                            f"duplicate parameter `{param['name']}` in `{statement.name}`",
                            where,
                            "used again here",
                            "every parameter needs its own name",
                            notes,
                        )
                    seen_names.append(param["name"])
                    parameter_types.append(param["type"])
                self.functions[statement.name] = {
                    "param_types": parameter_types,
                    "return_type": statement.return_type,
                }
                self.function_nodes[statement.name] = statement

    def check_block(self, body):
        self.scopes.append({})
        self.scope_positions.append({})
        for inner in body:
            self.check_statement(inner)
        self.scopes.pop()
        self.scope_positions.pop()

    def lookup_variable(self, name, node, where=None, assigned_value=None):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if name in self.global_variables:
            return self.global_variables[name]
        raise self.unknown_variable_error(name, node, where, assigned_value)

    def unknown_variable_error(self, name, node, where, assigned_value):
        if where is None:
            where = (node.line, node.column, len(name))
        message = f"cannot find variable `{name}` in this scope"
        label = "not found"
        if name in ("True", "False", "TRUE", "FALSE"):
            return self.error(message, where, label, f"booleans are lowercase: `{name.lower()}`")
        if name in ("None", "null", "NULL", "nil", "undefined", "nullptr"):
            return self.error(
                message, where, label, "Gexo has no null value; give the variable a real value"
            )
        if name in self.functions:
            return self.error(
                f"`{name}` is a function, not a variable",
                where,
                "this is a function",
                f"call it with parentheses: `{name}(...)`",
            )

        use = (where[0], where[1])
        same_function = [
            decl for decl, function in self.declarations
            if decl.name == name and function == self.current_function
        ]
        later = [d for d in same_function if self.name_position(d)[:2] > use]
        earlier = [d for d in same_function if self.name_position(d)[:2] < use]
        if later:
            decl = later[0]
            return self.error(
                f"variable `{name}` is used before it is declared",
                where,
                "used here",
                "move the declaration above this line",
                [Note(f"`{name}` is declared here, later", *self.name_position(decl))],
            )
        if earlier:
            decl = earlier[-1]
            return self.error(
                message,
                where,
                label,
                f"declare `{name}` before that block (outside its `{{ }}`) "
                "to use it here",
                [Note(
                    f"`{name}` was declared here, inside a block that has already ended",
                    *self.name_position(decl),
                )],
            )
        elsewhere = [
            (decl, function) for decl, function in self.declarations
            if decl.name == name and function != self.current_function and function
        ]
        if elsewhere and self.current_function is not None:
            decl, function = elsewhere[0]
            return self.error(
                message,
                where,
                label,
                "variables are local to their function; pass it as a parameter, "
                "or declare it at the top level with `global`",
                [Note(f"a `{name}` exists in the function `{function}`", *self.name_position(decl))],
            )

        suggestion = closest_name(name, self.visible_variable_names())
        if suggestion is not None:
            return self.error(message, where, label, f"did you mean `{suggestion}`?")
        if assigned_value is not None:
            try:
                value_type = self.check_expression(assigned_value)
            except SemanticError:
                value_type = None
            type_word = type_name(value_type) if value_type in sample_values else "int"
            return self.error(
                message,
                where,
                label,
                f"to create a new variable, give it a type: "
                f"`{type_word} {name} = {expression_text(assigned_value)};`",
            )
        return self.error(
            message, where, label, f"declare it first, for example `int {name} = 0;`"
        )

    def check_return_paths(self, body):
        for statement in body:
            if isinstance(statement, Return):
                return True
            elif isinstance(statement, If):
                if (
                    statement.else_body is not None
                    and self.check_return_paths(statement.body)
                    and self.check_return_paths(statement.else_body)
                ):
                    return True
        return False

    def check_function_call(self, node, allow_void):
        if node.name not in self.functions:
            where = (node.line, node.column, len(node.name))
            if node.name == "not":
                raise self.error(
                    "Gexo writes `not` as `!`", where, "use `!` here",
                    "write `!(...)`",
                )
            for scope in [self.global_variables] + self.scopes:
                if node.name in scope:
                    raise self.error(
                        f"`{node.name}` is a variable, not a function",
                        where,
                        "this is a variable",
                        f"use it without parentheses: `{node.name}`",
                    )
            suggestion = closest_name(node.name, list(self.functions) + builtin_functions)
            if suggestion is not None:
                help = f"did you mean `{suggestion}`?"
            else:
                help = (
                    "functions must be defined in this file, for example "
                    f"`int {node.name}(int a) {{ ... }}`"
                )
            raise self.error(
                f"cannot find function `{node.name}`", where, "not found", help
            )
        signature = self.functions[node.name]
        parameter_types = signature["param_types"]
        return_type = signature["return_type"]
        definition = self.function_nodes[node.name]

        if len(node.arguments) != len(parameter_types):
            expected = len(parameter_types)
            given = len(node.arguments)
            plural = "argument" if expected == 1 else "arguments"
            names = ", ".join(p["name"] for p in definition.parameters)
            raise self.error(
                f"`{node.name}` expects {expected} {plural}, but {given} "
                f"{'was' if given == 1 else 'were'} given",
                node,
                f"{given} given here",
                f"call it like `{node.name}({names})`",
                self.signature_note(node.name),
            )

        positions = getattr(definition, "parameter_positions", None)
        for index, (argument, expected_type) in enumerate(
            zip(node.arguments, parameter_types)
        ):
            actual_type = self.check_expression(argument)
            if actual_type != expected_type:
                parameter = definition.parameters[index]["name"]
                notes = []
                if positions:
                    notes = [Note(
                        f"parameter `{parameter}` is declared as {type_name(expected_type)} here",
                        *positions[index],
                    )]
                raise self.error(
                    f"mismatched types: `{node.name}` expects {a_type(expected_type)} "
                    f"for `{parameter}`, but got {a_type(actual_type)}",
                    argument,
                    f"this is {a_type(actual_type)}",
                    mismatch_help(expected_type, actual_type, argument),
                    notes,
                )

        if return_type == "VOID_TYPE" and not allow_void:
            raise self.error(
                f"`{node.name}` returns nothing (void), so it cannot be used as a value",
                node,
                "this call has no value",
                f"call it as a statement on its own line: `{expression_text(node)};`, "
                "or give the function a return type",
                self.signature_note(node.name),
            )

        return return_type

    def check_expression(self, node, allow_void=False):
        if isinstance(node, Literal):
            return literal_to_type[node.type]

        if isinstance(node, Identifier):
            return self.lookup_variable(node.name, node)

        if isinstance(node, FunctionCall):
            return self.check_function_call(node, allow_void)

        if isinstance(node, UnaryOp):
            operand_type = self.check_expression(node.operand)
            if node.operator == "NOT":
                if operand_type != "BOOL_TYPE":
                    raise self.error(
                        f"`!` needs a bool, but this is {a_type(operand_type)}",
                        node.operand,
                        f"this is {a_type(operand_type)}",
                        bool_help(operand_type, node.operand),
                    )
                return "BOOL_TYPE"

            if node.operator == "MINUS":
                if operand_type not in numeric_types:
                    raise self.error(
                        f"`-` needs an int or a float, but this is {a_type(operand_type)}",
                        node.operand,
                        f"this is {a_type(operand_type)}",
                        "only numbers can be negated",
                    )
                return operand_type

            raise self.error(
                f"Unknown unary operator '{node.operator}'", node, "unknown operator"
            )

        if isinstance(node, BinaryOp):
            left_type = self.check_expression(node.left)
            right_type = self.check_expression(node.right)
            return self.check_binary(node, left_type, right_type)

        raise SemanticError(f"Unknown expression node: {node!r}")

    def check_binary(self, node, left_type, right_type):
        symbol = symbols.get(node.operator, node.operator)
        label = f"{type_name(left_type)} {symbol} {type_name(right_type)}"
        left_text = expression_text(node.left)
        right_text = expression_text(node.right)

        if node.operator in math_operators:
            if (
                node.operator == "PLUS"
                and left_type == "STRING_TYPE"
                and right_type == "STRING_TYPE"
            ):
                return "STRING_TYPE"
            if left_type in numeric_types and right_type in numeric_types:
                if left_type == "FLOAT_TYPE" or right_type == "FLOAT_TYPE":
                    return "FLOAT_TYPE"
                return "INT_TYPE"
            if node.operator == "PLUS" and "STRING_TYPE" in (left_type, right_type):
                help = (
                    "Gexo does not turn other values into strings automatically; "
                    f"print the parts one after another: `print({left_text}); "
                    f"println({right_text});`"
                )
            elif left_type == "STRING_TYPE" and right_type == "STRING_TYPE":
                help = "the only math on strings is `+`, which joins them"
            else:
                help = "math works on int and float values (and `+` joins two strings)"
            left_words, right_words = a_type(left_type), a_type(right_type)
            phrases = {
                "PLUS": f"add {left_words} and {right_words}",
                "MINUS": f"subtract {right_words} from {left_words}",
                "STAR": f"multiply {left_words} by {right_words}",
                "SLASH": f"divide {left_words} by {right_words}",
                "PERCENT": f"use `%` on {left_words} and {right_words}",
            }
            raise self.error(
                f"mismatched types: cannot {phrases[node.operator]}",
                node,
                label,
                help,
            )

        if node.operator in ordering_operators:
            if left_type in numeric_types and right_type in numeric_types:
                return "BOOL_TYPE"
            help = f"`{symbol}` compares numbers only"
            if left_type == right_type:
                help += "; to check if two values are equal, use `==`"
            raise self.error(
                f"cannot compare {a_type(left_type)} and {a_type(right_type)} with `{symbol}`",
                node,
                label,
                help,
            )

        if node.operator in equality_operators:
            if left_type == right_type or (
                left_type in numeric_types and right_type in numeric_types
            ):
                return "BOOL_TYPE"
            help = mismatch_help(left_type, right_type, node.right)
            if help is None or "for example" in help:
                help = mismatch_help(right_type, left_type, node.left)
            if help is None or "for example" in help:
                help = f"both sides of `{symbol}` must have the same type"
            raise self.error(
                f"mismatched types: cannot compare {a_type(left_type)} with "
                f"{a_type(right_type)} using `{symbol}`",
                node,
                label,
                help,
            )

        if node.operator in logic_operators:
            if left_type == "BOOL_TYPE" and right_type == "BOOL_TYPE":
                return "BOOL_TYPE"
            if left_type != "BOOL_TYPE":
                side, side_type, side_node = "left", left_type, node.left
            else:
                side, side_type, side_node = "right", right_type, node.right
            raise self.error(
                f"`{symbol}` needs a bool on both sides, but the {side} side is "
                f"{a_type(side_type)}",
                side_node,
                f"this is {a_type(side_type)}",
                bool_help(side_type, side_node),
            )

        raise self.error(
            f"Unknown binary operator '{node.operator}'", node, "unknown operator"
        )

    def check_condition(self, keyword, node):
        condition_type = self.check_expression(node.condition)
        if condition_type != "BOOL_TYPE":
            raise self.error(
                f"the `{keyword}` condition must be a bool, but this is "
                f"{a_type(condition_type)}",
                node.condition,
                f"this is {a_type(condition_type)}",
                bool_help(condition_type, node.condition, keyword),
            )

    def declared_at(self, name):
        for positions in reversed(self.scope_positions):
            if name in positions:
                return positions[name]
        return self.global_positions.get(name)

    def check_declaration(self, node):
        if node.value is not None:
            value_type = self.check_expression(node.value)
            if value_type != node.type:
                raise self.error(
                    f"mismatched types: `{node.name}` is declared as "
                    f"{type_name(node.type)}, but the value is {a_type(value_type)}",
                    node.value,
                    f"this is {a_type(value_type)}",
                    mismatch_help(
                        node.type,
                        value_type,
                        node.value,
                        f"{type_name(node.type)} {node.name} = ",
                    ),
                )

        if node.is_global or not self.scopes:
            visible_scopes = [self.global_variables]
            visible_positions = [self.global_positions]
        else:
            visible_scopes = self.scopes
            visible_positions = self.scope_positions

        for index, scope in enumerate(visible_scopes):
            if node.name in scope:
                first = visible_positions[index].get(node.name)
                notes = []
                if first is not None:
                    notes = [Note(first[3], *first[:3])]
                if index == len(visible_scopes) - 1:
                    help = (
                        f"to change its value, leave out the type: `{node.name} = ...;`, "
                        "or pick another name"
                    )
                else:
                    help = (
                        "a block cannot reuse a name from an outer block of the same "
                        "function; pick another name"
                    )
                raise self.error(
                    f"variable `{node.name}` is already declared",
                    self.name_position(node),
                    "declared again here",
                    help,
                    notes,
                )
        visible_scopes[-1][node.name] = node.type
        visible_positions[-1][node.name] = self.name_position(node) + (
            "first declared here",
        )

    def check_assignment(self, node):
        name_where = (node.line, node.column, len(node.name))
        var_type = self.lookup_variable(
            node.name,
            node,
            name_where,
            node.value if node.operator == "EQUALS" else None,
        )
        value_type = self.check_expression(node.value)
        symbol = symbols.get(node.operator, node.operator)
        declared = self.declared_at(node.name)
        notes = []
        if declared is not None:
            notes = [Note(
                f"`{node.name}` is declared as {type_name(var_type)} here", *declared[:3]
            )]

        if node.operator == "EQUALS":
            if value_type != var_type:
                raise self.error(
                    f"mismatched types: cannot assign {a_type(value_type)} to "
                    f"`{node.name}`, which is {a_type(var_type)}",
                    node.value,
                    f"this is {a_type(value_type)}",
                    mismatch_help(var_type, value_type, node.value, f"{node.name} = "),
                    notes,
                )
            return

        if node.operator not in compound_assignment_operators:
            raise self.error(
                f"Unknown assignment operator '{node.operator}'", node, "unknown operator"
            )

        if node.operator == "PLUS_EQUALS" and var_type == "STRING_TYPE":
            if value_type == "STRING_TYPE":
                return
            raise self.error(
                f"mismatched types: `+=` on the string `{node.name}` needs a string, "
                f"but this is {a_type(value_type)}",
                node.value,
                f"this is {a_type(value_type)}",
                mismatch_help("STRING_TYPE", value_type, node.value),
                notes,
            )
        if var_type not in numeric_types:
            operator_where = getattr(node, "operator_position", name_where)
            raise self.error(
                f"`{symbol}` only works on numbers, but `{node.name}` is {a_type(var_type)}",
                operator_where,
                f"`{node.name}` is {a_type(var_type)}",
                "`+=` also joins strings; `-=`, `*=` and `/=` need an int or a float",
                notes,
            )
        if value_type != var_type:
            value_words = a_type(value_type)
            phrases = {
                "PLUS_EQUALS": f"add {value_words} to `{node.name}`",
                "MINUS_EQUALS": f"subtract {value_words} from `{node.name}`",
                "STAR_EQUALS": f"multiply `{node.name}` by {value_words}",
                "SLASH_EQUALS": f"divide `{node.name}` by {value_words}",
            }
            raise self.error(
                f"mismatched types: cannot {phrases[node.operator]} with `{symbol}`, "
                f"because `{node.name}` is {a_type(var_type)}",
                node.value,
                f"this is {a_type(value_type)}",
                mismatch_help(var_type, value_type, node.value, f"{node.name} {symbol} "),
                notes,
            )

    def check_function_def(self, node):
        if self.current_function_return_type is not None:
            outer = self.function_nodes.get(self.current_function)
            notes = []
            if outer is not None:
                notes = [Note(f"inside `{outer.name}`, defined here", *self.name_position(outer))]
            raise self.error(
                "functions cannot be defined inside other functions",
                self.name_position(node),
                "nested function",
                f"move `{node.name}` out of `{self.current_function}`, to the top "
                "level of the file",
                notes,
            )
        outer_scopes = self.scopes
        outer_positions = self.scope_positions
        self.current_function_return_type = node.return_type
        self.current_function = node.name
        outer_loop_depth = self.loop_depth
        self.loop_depth = 0
        self.scopes = [{}]
        self.scope_positions = [{}]
        positions = getattr(node, "parameter_positions", None)
        for index, param in enumerate(node.parameters):
            self.scopes[0][param["name"]] = param["type"]
            if positions:
                self.scope_positions[0][param["name"]] = positions[index] + (
                    f"`{param['name']}` is a parameter of `{node.name}`",
                )
        for inner in node.body:
            self.check_statement(inner)
        self.scopes = outer_scopes
        self.scope_positions = outer_positions
        self.loop_depth = outer_loop_depth
        self.current_function_return_type = None
        self.current_function = None
        if node.return_type != "VOID_TYPE" and not self.check_return_paths(node.body):
            raise self.missing_return_error(node)

    def missing_return_error(self, node):
        notes = []
        help = f"add `return ...;` at the end of `{node.name}`"
        last = node.body[-1] if node.body else None
        if isinstance(last, If) and last.else_body is None and self.check_return_paths(last.body):
            help = (
                "this `if` has no `else`, so the function can get past it without "
                "returning; add a `return` after it, or an `else` that returns"
            )
            notes.append(Note("returns only when this condition is true", *location(last.condition)))
        elif isinstance(last, (While, For)):
            help = (
                "a loop might stop (or never run) without returning; "
                f"add a `return` after the loop"
            )
        if hasattr(node, "close_line"):
            notes.append(Note(
                "the function can reach its end here without a `return`",
                node.close_line,
                node.close_column,
                1,
            ))
        return self.error(
            f"function `{node.name}` must return a value on all paths",
            self.name_position(node),
            f"must return {a_type(node.return_type)}",
            help,
            notes,
        )

    def check_return(self, node):
        keyword_where = (node.line, node.column, 6)
        if self.current_function_return_type is None:
            raise self.error(
                "`return` outside of a function",
                keyword_where,
                "not inside a function",
                "`return` can only be used inside a function body",
            )
        name = self.current_function
        if self.current_function_return_type == "VOID_TYPE":
            if node.value is not None:
                try:
                    value_type = self.check_expression(node.value, allow_void=True)
                except SemanticError:
                    value_type = None
                if value_type in sample_values:
                    help = (
                        f"write `return;`, or change the return type of `{name}` "
                        f"to {type_name(value_type)}"
                    )
                else:
                    help = "write `return;`"
                raise self.error(
                    f"`{name}` returns nothing (void), so `return` cannot give a value",
                    node.value,
                    "remove this value",
                    help,
                    self.signature_note(name),
                )
            return
        expected = self.current_function_return_type
        if node.value is None:
            raise self.error(
                f"`{name}` must return {a_type(expected)}, but this `return` has no value",
                keyword_where,
                "no value",
                f"write `return {sample_values.get(expected, '...')};` "
                "(with the value you want to return)",
                self.signature_note(name),
            )
        value_type = self.check_expression(node.value)
        if value_type != expected:
            raise self.error(
                f"mismatched types: `{name}` returns {a_type(expected)}, but this is "
                f"{a_type(value_type)}",
                node.value,
                f"this is {a_type(value_type)}",
                mismatch_help(expected, value_type, node.value, "return "),
                self.signature_note(name, f"the return type is set here"),
            )

    def check_statement(self, node):
        if isinstance(node, VariableDeclaration):
            self.check_declaration(node)
            return

        if isinstance(node, Assignment):
            self.check_assignment(node)
            return

        if isinstance(node, Increment):
            var_type = self.lookup_variable(
                node.name, node, (node.line, node.column, len(node.name))
            )
            if var_type not in numeric_types:
                symbol = symbols.get(node.operator, node.operator)
                raise self.error(
                    f"`{symbol}` only works on int and float, but `{node.name}` is "
                    f"{a_type(var_type)}",
                    node,
                    f"`{node.name}` is {a_type(var_type)}",
                    None,
                )
            return

        if isinstance(node, Print):
            if node.value is not None:
                self.check_expression(node.value)
            return

        if isinstance(node, FunctionCall):
            self.check_expression(node, allow_void=True)
            return

        if isinstance(node, If):
            self.check_condition("if", node)
            self.check_block(node.body)
            if node.else_body is not None:
                self.check_block(node.else_body)
            return

        if isinstance(node, While):
            self.check_condition("while", node)
            self.loop_depth += 1
            self.check_block(node.body)
            self.loop_depth -= 1
            return

        if isinstance(node, For):
            self.scopes.append({})
            self.scope_positions.append({})
            self.check_statement(node.init)
            self.check_condition("for", node)
            self.check_statement(node.update)
            self.loop_depth += 1
            self.check_block(node.body)
            self.loop_depth -= 1
            self.scopes.pop()
            self.scope_positions.pop()
            return

        if isinstance(node, (Break, Continue)):
            if self.loop_depth == 0:
                word = "break" if isinstance(node, Break) else "continue"
                if self.current_function is not None:
                    help = (
                        f"`{word}` only works inside a `while` or `for` loop of the same "
                        f"function; to leave `{self.current_function}`, use `return`"
                    )
                else:
                    help = f"`{word}` only works inside a `while` or `for` loop"
                raise self.error(
                    f"`{word}` outside of a loop",
                    (node.line, node.column, len(word)),
                    "not inside a loop",
                    help,
                )
            return

        if isinstance(node, FunctionDef):
            self.check_function_def(node)
            return

        if isinstance(node, Return):
            self.check_return(node)
            return

        if isinstance(node, Import):
            # The parser only makes these for `import gexo.zen;` at the top level.
            if node.module != "gexo.zen" or self.scopes:
                raise SemanticError(f"Unknown import: {node.module}")
            return

        raise SemanticError(f"Unknown statement node: {node!r}")


if __name__ == "__main__":
    from lexer import lex_example
    from parser import Parser

    tokens = lex_example()
    parser = Parser(tokens)
    try:
        program = parser.parse_program()
        analyzer = SemanticAnalyzer()
        analyzer.analyze(program)
        print("Semantic check passed")
        print(f"functions: {analyzer.functions}")
        print(f"global variables: {analyzer.global_variables}")
    except SyntaxError as error:
        print(f"Syntax error: {error}")
    except SemanticError as error:
        print(f"Semantic error: {error}")
