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
        format_expression,
        print_statement,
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
        format_expression,
        print_statement,
    )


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


class Parser:
    def __init__(self, lexer_tokens):
        self.tokens = lexer_tokens
        self.position = 0

    def current_token(self):
        return self.tokens[self.position]

    def peek(self, offset=1):
        index = min(self.position + offset, len(self.tokens) - 1)
        return self.tokens[index]

    def advance(self):
        if self.position < len(self.tokens) - 1:
            self.position += 1
        return self.position

    def expect(self, expected_type):
        if self.current_token().type == expected_type:
            self.advance()
            token_expected = True
            return token_expected
        else:
            token = self.current_token()
            raise SyntaxError(
                f"Expected {expected_type}, but got {token.type} "
                f"at line {token.line}, column {token.column}"
            )

    def parse_function_call(self):
        token = self.current_token()
        name = token.value
        self.expect("IDENTIFIER")
        self.expect("LPAREN")
        arguments = self.parse_function_arguments()
        self.expect("RPAREN")
        return FunctionCall(name, arguments, line=token.line, column=token.column)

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
        if self.current_token().type != "SEMICOLON":
            value = self.parse_expression()
        self.expect("SEMICOLON")
        return Return(value, line=return_token.line, column=return_token.column)

    def parse_parameters(self):
        parameters = []
        if self.current_token().type not in type_tokens:
            return parameters
        type_token = self.current_token()
        if type_token.type in type_tokens:
            self.expect(type_token.type)
        else:
            raise SyntaxError(
                f"Expected a type, but got {type_token.type} "
                f"at line {type_token.line}, column {type_token.column}"
            )
        name_token = self.current_token()
        self.expect("IDENTIFIER")
        parameters.append({"type": type_token.type, "name": name_token.value})
        while self.current_token().type == "COMMA":
            self.expect("COMMA")
            type_token = self.current_token()
            if type_token.type in type_tokens:
                self.expect(type_token.type)
            else:
                raise SyntaxError(
                    f"Expected a type, but got {type_token.type} "
                    f"at line {type_token.line}, column {type_token.column}"
                )
            name_token = self.current_token()
            self.expect("IDENTIFIER")
            parameters.append({"type": type_token.type, "name": name_token.value})
        return parameters

    def parse_function(self):
        return_type_token = self.current_token()
        self.expect(return_type_token.type)
        name_token = self.current_token()
        self.expect("IDENTIFIER")
        self.expect("LPAREN")
        parameters = self.parse_parameters()
        self.expect("RPAREN")
        body = self.parse_block()
        return FunctionDef(
            return_type_token.type,
            name_token.value,
            parameters,
            body,
            line=return_type_token.line,
            column=return_type_token.column,
        )

    def parse_type_statement(self):
        if self.current_token().type == "GLOBAL":
            return self.parse_variable_declaration()
        name_token = self.peek(1)
        token = self.peek(2)
        if token.type == "EQUALS" or token.type == "SEMICOLON":
            return self.parse_variable_declaration()
        elif token.type == "LPAREN":
            return self.parse_function()
        elif name_token.type != "IDENTIFIER":
            raise SyntaxError(
                f"Expected IDENTIFIER, but got {name_token.type} "
                f"at line {name_token.line}, column {name_token.column}"
            )
        else:
            raise SyntaxError(
                f"Expected '=', ';', or '(' after '{name_token.value}', "
                f"but got {token.type} at line {token.line}, column {token.column}"
            )

    def parse_functioncall_or_identifier(self):
        token = self.peek(1)
        if token.type == "LPAREN":
            return self.parse_function_call_statement()
        elif token.type in assignment_operators or token.type in increment_operators:
            return self.parse_assignment()
        else:
            raise SyntaxError(
                f"Expected an assignment operator or '(' after the identifier, "
                f"but got {token.type} at line {token.line}, column {token.column}"
            )

    def parse_statement(self):
        token = self.current_token()
        if token.type in return_type_tokens or token.type == "GLOBAL":
            return self.parse_type_statement()
        if token.type == "IDENTIFIER":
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
        raise SyntaxError(
            f"Expected a statement, but got {token.type} "
            f"at line {token.line}, column {token.column}"
        )

    def parse_assignment(self, expect_semicolon=True):
        name_token = self.current_token()
        self.expect("IDENTIFIER")
        operator_token = self.current_token()

        if operator_token.type in assignment_operators:
            self.expect(operator_token.type)
            value = self.parse_expression()
            if expect_semicolon:
                self.expect("SEMICOLON")
            return Assignment(
                name_token.value,
                operator_token.type,
                value,
                line=name_token.line,
                column=name_token.column,
            )

        if operator_token.type in increment_operators:
            self.expect(operator_token.type)
            if expect_semicolon:
                self.expect("SEMICOLON")
            return Increment(
                name_token.value,
                operator_token.type,
                line=name_token.line,
                column=name_token.column,
            )

        raise SyntaxError(
            f"Expected an assignment after '{name_token.value}', "
            f"but got {operator_token.type} "
            f"at line {operator_token.line}, column {operator_token.column}"
        )

    def parse_block(self):
        open_token = self.current_token()
        self.expect("LBRACE")
        statements = []
        while self.current_token().type != "RBRACE":
            if self.current_token().type == "EOF":
                raise SyntaxError(
                    f"Expected RBRACE to close the block opened "
                    f"at line {open_token.line}, column {open_token.column}"
                )
            statements.append(self.parse_statement())
        self.expect("RBRACE")
        return statements

    def parse_for(self):
        for_token = self.current_token()
        self.expect("FOR")
        self.expect("LPAREN")

        token = self.current_token()
        if token.type in type_tokens:
            init = self.parse_variable_declaration()
        elif token.type == "IDENTIFIER":
            init = self.parse_assignment()
        else:
            raise SyntaxError(
                f"Expected a declaration or assignment in for-loop, "
                f"but got {token.type} at line {token.line}, column {token.column}"
            )

        condition = self.parse_expression()
        self.expect("SEMICOLON")
        update = self.parse_assignment(expect_semicolon=False)
        self.expect("RPAREN")
        body = self.parse_block()

        return For(
            init,
            condition,
            update,
            body,
            line=for_token.line,
            column=for_token.column,
        )

    def parse_while(self):
        while_token = self.current_token()
        self.expect("WHILE")
        self.expect("LPAREN")
        condition = self.parse_expression()
        self.expect("RPAREN")
        body = self.parse_block()

        return While(condition, body, line=while_token.line, column=while_token.column)

    def parse_if(self):
        if_token = self.current_token()
        self.expect("IF")
        self.expect("LPAREN")
        condition = self.parse_expression()
        self.expect("RPAREN")
        body = self.parse_block()

        else_body = None
        if self.current_token().type == "ELSE":
            self.expect("ELSE")
            if self.current_token().type == "IF":
                else_body = [self.parse_if()]
            else:
                else_body = self.parse_block()

        return If(
            condition,
            body,
            else_body,
            line=if_token.line,
            column=if_token.column,
        )

    def parse_print(self):
        print_token = self.current_token()
        self.expect(print_token.type)
        self.expect("LPAREN")

        value = None
        if print_token.type == "PRINT" or self.current_token().type != "RPAREN":
            value = self.parse_expression()

        self.expect("RPAREN")
        self.expect("SEMICOLON")
        return Print(
            value,
            newline=print_token.type == "PRINTLN",
            line=print_token.line,
            column=print_token.column,
        )

    def parse_variable_declaration(self):
        start_token = self.current_token()
        if start_token.type == "GLOBAL":
            self.expect("GLOBAL")
            is_global = True
        else:
            is_global = False

        type_token = self.current_token()
        if type_token.type in type_tokens:
            self.expect(type_token.type)
        else:
            raise SyntaxError(
                f"Expected a type, but got {type_token.type} "
                f"at line {type_token.line}, column {type_token.column}"
            )

        name_token = self.current_token()
        self.expect("IDENTIFIER")
        value = None
        if self.current_token().type == "EQUALS":
            self.expect("EQUALS")
            value = self.parse_expression()
        self.expect("SEMICOLON")

        return VariableDeclaration(
            type_token.type,
            name_token.value,
            value,
            is_global=is_global,
            line=start_token.line,
            column=start_token.column,
        )

    def parse_value(self):
        token = self.current_token()
        if token.type == "LPAREN":
            self.expect("LPAREN")
            node = self.parse_expression()
            self.expect("RPAREN")
            return node
        if token.type == "IDENTIFIER":
            if self.peek(1).type == "LPAREN":
                return self.parse_function_call()
            else:
                self.expect("IDENTIFIER")
                return Identifier(token.value, line=token.line, column=token.column)
        if token.type not in value_tokens:
            raise SyntaxError(
                f"Expected a value, but got {token.type} "
                f"at line {token.line}, column {token.column}"
            )
        self.expect(token.type)
        return Literal(token.value, token.type, line=token.line, column=token.column)

    def parse_unary(self):
        token = self.current_token()
        if token.type in unary_operators:
            self.expect(token.type)
            operand = self.parse_unary()
            return UnaryOp(token.type, operand, line=token.line, column=token.column)
        return self.parse_value()

    def parse_term(self):
        node = self.parse_unary()
        while self.current_token().type in higher_precedence_arithmetic_operators:
            operator_token = self.current_token()
            self.expect(operator_token.type)
            right = self.parse_unary()
            node = BinaryOp(
                node,
                operator_token.type,
                right,
                line=operator_token.line,
                column=operator_token.column,
            )
        return node

    def parse_additive(self):
        node = self.parse_term()
        while self.current_token().type in lower_precedence_arithmetic_operators:
            operator_token = self.current_token()
            self.expect(operator_token.type)
            right = self.parse_term()
            node = BinaryOp(
                node,
                operator_token.type,
                right,
                line=operator_token.line,
                column=operator_token.column,
            )
        return node

    def parse_comparison(self):
        node = self.parse_additive()
        while self.current_token().type in comparison_operators:
            operator_token = self.current_token()
            self.expect(operator_token.type)
            right = self.parse_additive()
            node = BinaryOp(
                node,
                operator_token.type,
                right,
                line=operator_token.line,
                column=operator_token.column,
            )
        return node

    def parse_and(self):
        node = self.parse_comparison()
        while self.current_token().type == "AND":
            operator_token = self.current_token()
            self.expect("AND")
            right = self.parse_comparison()
            node = BinaryOp(
                node,
                "AND",
                right,
                line=operator_token.line,
                column=operator_token.column,
            )
        return node

    def parse_or(self):
        node = self.parse_and()
        while self.current_token().type == "OR":
            operator_token = self.current_token()
            self.expect("OR")
            right = self.parse_and()
            node = BinaryOp(
                node,
                "OR",
                right,
                line=operator_token.line,
                column=operator_token.column,
            )
        return node

    def parse_expression(self):
        return self.parse_or()

    def parse_program(self):
        start_token = self.current_token()
        statements = []
        while self.current_token().type != "EOF":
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
