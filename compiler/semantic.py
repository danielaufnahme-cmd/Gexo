try:
    from compiler.ast_nodes import (
        Assignment,
        BinaryOp,
        For,
        FunctionCall,
        FunctionDef,
        Identifier,
        If,
        Increment,
        Literal,
        Print,
        Program,
        Return,
        UnaryOp,
        VariableDeclaration,
        While,
    )
except ImportError:
    from ast_nodes import (
        Assignment,
        BinaryOp,
        For,
        FunctionCall,
        FunctionDef,
        Identifier,
        If,
        Increment,
        Literal,
        Print,
        Program,
        Return,
        UnaryOp,
        VariableDeclaration,
        While,
    )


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


class SemanticError(Exception):
    pass


class SemanticAnalyzer:
    def __init__(self):
        self.functions = {}
        self.global_variables = {}
        self.scopes = []
        self.current_function_return_type = None

    def analyze(self, program):
        if not isinstance(program, Program):
            raise SemanticError("Expected a Program AST node")
        self.register_functions(program)
        for statement in program.statements:
            self.check_statement(statement)

    def register_functions(self, program):
        for statement in program.statements:
            if isinstance(statement, FunctionDef):
                if statement.name in self.functions:
                    raise SemanticError(
                        f"Function '{statement.name}' is already defined "
                        f"at line {statement.line}, column {statement.column}"
                    )
                seen_names = []
                parameter_types = []
                for param in statement.parameters:
                    if param["name"] in seen_names:
                        raise SemanticError(
                            f"Duplicate parameter '{param['name']}' "
                            f"at line {statement.line}, column {statement.column}"
                        )
                    seen_names.append(param["name"])
                    parameter_types.append(param["type"])
                self.functions[statement.name] = {
                    "param_types": parameter_types,
                    "return_type": statement.return_type,
                }

    def check_block(self, body):
        self.scopes.append({})
        for inner in body:
            self.check_statement(inner)
        self.scopes.pop()

    def lookup_variable(self, name, node):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if name in self.global_variables:
            return self.global_variables[name]
        raise SemanticError(
            f"Variable '{name}' does not exist "
            f"at line {node.line}, column {node.column}"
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

    def check_expression(self, node, allow_void=False):
        if isinstance(node, Literal):
            return literal_to_type[node.type]

        if isinstance(node, Identifier):
            return self.lookup_variable(node.name, node)

        if isinstance(node, FunctionCall):
            if node.name not in self.functions:
                raise SemanticError(
                    f"Function '{node.name}' is not defined "
                    f"at line {node.line}, column {node.column}"
                )
            signature = self.functions[node.name]
            parameter_types = signature["param_types"]
            return_type = signature["return_type"]

            if len(node.arguments) != len(parameter_types):
                raise SemanticError(
                    f"Function '{node.name}' expects {len(parameter_types)} "
                    f"argument(s), but got {len(node.arguments)} "
                    f"at line {node.line}, column {node.column}"
                )

            for argument, expected_type in zip(node.arguments, parameter_types):
                actual_type = self.check_expression(argument)
                if actual_type != expected_type:
                    raise SemanticError(
                        f"Function '{node.name}' expects {expected_type}, "
                        f"but got {actual_type} "
                        f"at line {argument.line}, column {argument.column}"
                    )

            if return_type == "VOID_TYPE" and not allow_void:
                raise SemanticError(
                    f"Void function '{node.name}' cannot be used as a value "
                    f"at line {node.line}, column {node.column}"
                )

            return return_type

        if isinstance(node, UnaryOp):
            operand_type = self.check_expression(node.operand)
            if node.operator == "NOT":
                if operand_type != "BOOL_TYPE":
                    raise SemanticError(
                        f"Operator '!' requires BOOL_TYPE, but got {operand_type} "
                        f"at line {node.line}, column {node.column}"
                    )
                return "BOOL_TYPE"

            if node.operator == "MINUS":
                if operand_type not in numeric_types:
                    raise SemanticError(
                        f"Operator '-' requires INT_TYPE or FLOAT_TYPE, "
                        f"but got {operand_type} "
                        f"at line {node.line}, column {node.column}"
                    )
                return operand_type

            raise SemanticError(
                f"Unknown unary operator '{node.operator}' "
                f"at line {node.line}, column {node.column}"
            )

        if isinstance(node, BinaryOp):
            left_type = self.check_expression(node.left)
            right_type = self.check_expression(node.right)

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
                raise SemanticError(
                    f"Operator '{node.operator}' cannot be applied to "
                    f"{left_type} and {right_type} "
                    f"at line {node.line}, column {node.column}"
                )

            if node.operator in ordering_operators:
                if left_type in numeric_types and right_type in numeric_types:
                    return "BOOL_TYPE"
                raise SemanticError(
                    f"Operator '{node.operator}' requires numeric types, "
                    f"but got {left_type} and {right_type} "
                    f"at line {node.line}, column {node.column}"
                )

            if node.operator in equality_operators:
                if left_type == right_type or (
                    left_type in numeric_types and right_type in numeric_types
                ):
                    return "BOOL_TYPE"
                raise SemanticError(
                    f"Operator '{node.operator}' cannot compare "
                    f"{left_type} and {right_type} "
                    f"at line {node.line}, column {node.column}"
                )

            if node.operator in logic_operators:
                if left_type == "BOOL_TYPE" and right_type == "BOOL_TYPE":
                    return "BOOL_TYPE"
                raise SemanticError(
                    f"Operator '{node.operator}' requires BOOL_TYPE on both sides, "
                    f"but got {left_type} and {right_type} "
                    f"at line {node.line}, column {node.column}"
                )

            raise SemanticError(
                f"Unknown binary operator '{node.operator}' "
                f"at line {node.line}, column {node.column}"
            )

        raise SemanticError(f"Unknown expression node: {node!r}")

    def check_statement(self, node):
        if isinstance(node, VariableDeclaration):
            if node.value is not None:
                value_type = self.check_expression(node.value)
                if value_type != node.type:
                    raise SemanticError(
                        f"Cannot assign {value_type} to variable '{node.name}' "
                        f"of type {node.type} "
                        f"at line {node.line}, column {node.column}"
                    )

            if node.is_global or not self.scopes:
                visible_scopes = [self.global_variables]
            else:
                visible_scopes = self.scopes

            for scope in visible_scopes:
                if node.name in scope:
                    raise SemanticError(
                        f"Variable '{node.name}' is already declared "
                        f"at line {node.line}, column {node.column}"
                    )
            visible_scopes[-1][node.name] = node.type
            return

        if isinstance(node, Assignment):
            var_type = self.lookup_variable(node.name, node)
            value_type = self.check_expression(node.value)

            if node.operator == "EQUALS":
                if value_type != var_type:
                    raise SemanticError(
                        f"Cannot assign {value_type} to variable '{node.name}' "
                        f"of type {var_type} "
                        f"at line {node.line}, column {node.column}"
                    )
                return

            if node.operator == "PLUS_EQUALS":
                if var_type == "STRING_TYPE" and value_type == "STRING_TYPE":
                    return
                if var_type not in numeric_types or value_type != var_type:
                    raise SemanticError(
                        f"Operator '{node.operator}' cannot assign {value_type} "
                        f"to '{node.name}' of type {var_type} "
                        f"at line {node.line}, column {node.column}"
                    )
                return

            if node.operator in compound_assignment_operators:
                if var_type not in numeric_types or value_type != var_type:
                    raise SemanticError(
                        f"Operator '{node.operator}' cannot assign {value_type} "
                        f"to '{node.name}' of type {var_type} "
                        f"at line {node.line}, column {node.column}"
                    )
                return

            raise SemanticError(
                f"Unknown assignment operator '{node.operator}' "
                f"at line {node.line}, column {node.column}"
            )

        if isinstance(node, Increment):
            var_type = self.lookup_variable(node.name, node)
            if var_type not in numeric_types:
                raise SemanticError(
                    f"Increment operator '{node.operator}' requires INT_TYPE or "
                    f"FLOAT_TYPE, but '{node.name}' is {var_type} "
                    f"at line {node.line}, column {node.column}"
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
            condition_type = self.check_expression(node.condition)
            if condition_type != "BOOL_TYPE":
                raise SemanticError(
                    f"'if' condition must be BOOL_TYPE, but got {condition_type} "
                    f"at line {node.line}, column {node.column}"
                )
            self.check_block(node.body)
            if node.else_body is not None:
                self.check_block(node.else_body)
            return

        if isinstance(node, While):
            condition_type = self.check_expression(node.condition)
            if condition_type != "BOOL_TYPE":
                raise SemanticError(
                    f"'while' condition must be BOOL_TYPE, but got {condition_type} "
                    f"at line {node.line}, column {node.column}"
                )
            self.check_block(node.body)
            return

        if isinstance(node, For):
            self.scopes.append({})
            self.check_statement(node.init)
            condition_type = self.check_expression(node.condition)
            if condition_type != "BOOL_TYPE":
                raise SemanticError(
                    f"'for' condition must be BOOL_TYPE, but got {condition_type} "
                    f"at line {node.line}, column {node.column}"
                )
            self.check_statement(node.update)
            self.check_block(node.body)
            self.scopes.pop()
            return

        if isinstance(node, FunctionDef):
            if self.current_function_return_type is not None:
                raise SemanticError(
                    f"Nested functions are not allowed "
                    f"at line {node.line}, column {node.column}"
                )
            outer_scopes = self.scopes
            self.current_function_return_type = node.return_type
            self.scopes = [{}]
            for param in node.parameters:
                self.scopes[0][param["name"]] = param["type"]
            for inner in node.body:
                self.check_statement(inner)
            self.scopes = outer_scopes
            self.current_function_return_type = None
            if node.return_type != "VOID_TYPE" and not self.check_return_paths(node.body):
                raise SemanticError(
                    f"Function '{node.name}' must return a value on all paths "
                    f"at line {node.line}, column {node.column}"
                )
            return

        if isinstance(node, Return):
            if self.current_function_return_type is None:
                raise SemanticError(
                    f"'return' outside of a function "
                    f"at line {node.line}, column {node.column}"
                )
            if self.current_function_return_type == "VOID_TYPE":
                if node.value is not None:
                    raise SemanticError(
                        f"A void function cannot return a value "
                        f"at line {node.line}, column {node.column}"
                    )
                return
            if node.value is None:
                raise SemanticError(
                    f"A non-void function must return a value "
                    f"at line {node.line}, column {node.column}"
                )
            value_type = self.check_expression(node.value)
            if value_type != self.current_function_return_type:
                raise SemanticError(
                    f"Return type mismatch: expected {self.current_function_return_type}, "
                    f"but got {value_type} "
                    f"at line {node.line}, column {node.column}"
                )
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
