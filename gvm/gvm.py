class GVMError(Exception):
    pass


def _is_bool(value):
    # bool is a subclass of int in Python; keep it distinct.
    return isinstance(value, bool)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _format_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        # Python str(float) gives '3.5' and '3.0' which is acceptable.
        return str(value)
    return str(value)


class GVM:
    def __init__(self, program, max_frames=1000):
        if not isinstance(program, dict) or "<main>" not in program:
            raise GVMError("Program must be a dict containing a '<main>' function")
        self.program = program
        self.stack = []
        self.globals = {}
        self.frames = []
        self.max_frames = max_frames
        self.output = []

    def run(self):
        self.stack = []
        self.globals = {}
        self.frames = []
        self.output = []
        self._call_function("<main>", [])
        self._execute()
        return self.output

    def _call_function(self, name, args):
        if name not in self.program:
            raise GVMError(f"Unknown function '{name}'")
        if len(self.frames) >= self.max_frames:
            raise GVMError("Maximum call depth exceeded")

        func = self.program[name]
        params = func.get("params", [])
        if len(args) != len(params):
            raise GVMError(
                f"Function '{name}' expected {len(params)} argument(s), got {len(args)}"
            )
        locals_dict = {}
        for pname, pval in zip(params, args):
            locals_dict[pname] = pval
        frame = {"name": name, "code": func["code"], "ip": 0, "locals": locals_dict}
        self.frames.append(frame)

    def _execute(self):
        while self.frames:
            frame = self.frames[-1]
            code = frame["code"]
            if frame["ip"] < 0 or frame["ip"] >= len(code):
                raise GVMError(
                    f"Instruction pointer out of range in '{frame['name']}': {frame['ip']}"
                )
            instr = code[frame["ip"]]
            frame["ip"] += 1

            if not isinstance(instr, tuple) or len(instr) != 2:
                raise GVMError(f"Invalid instruction: {instr!r}")
            op, arg = instr

            if op == "PUSH":
                self.stack.append(arg)
            elif op == "POP":
                self._pop()
            elif op == "LOAD_LOCAL":
                self._load_local(frame, arg)
            elif op == "STORE_LOCAL":
                self._store_local(frame, arg)
            elif op == "LOAD_GLOBAL":
                self._load_global(arg)
            elif op == "STORE_GLOBAL":
                self._store_global(arg)

            elif op == "ADD":
                self._bin_add()
            elif op == "SUB":
                self._bin_num(lambda a, b: a - b, "SUB")
            elif op == "MUL":
                self._bin_num(lambda a, b: a * b, "MUL")
            elif op == "DIV":
                self._bin_div()
            elif op == "MOD":
                self._bin_mod()
            elif op == "NEG":
                a = self._pop()
                self._check_number(a, "NEG")
                self.stack.append(-a)

            elif op == "EQ":
                b = self._pop(); a = self._pop(); self.stack.append(a == b)
            elif op == "NE":
                b = self._pop(); a = self._pop(); self.stack.append(a != b)
            elif op == "LT":
                b = self._pop(); a = self._pop(); self.stack.append(a < b)
            elif op == "GT":
                b = self._pop(); a = self._pop(); self.stack.append(a > b)
            elif op == "LE":
                b = self._pop(); a = self._pop(); self.stack.append(a <= b)
            elif op == "GE":
                b = self._pop(); a = self._pop(); self.stack.append(a >= b)
            elif op == "NOT":
                a = self._pop()
                self.stack.append(not a)

            elif op == "JUMP":
                frame["ip"] = self._jump_target(arg, frame)
            elif op == "JUMP_IF_FALSE":
                cond = self._pop()
                if not cond:
                    frame["ip"] = self._jump_target(arg, frame)

            elif op == "CALL":
                self._do_call(arg)
            elif op == "RETURN":
                self._do_return(arg)

            elif op == "PRINT":
                value = self._pop()
                text = _format_value(value)
                print(text, end="")
                self.output.append(text)
            elif op == "PRINTLN":
                value = self._pop()
                text = _format_value(value)
                print(text)
                self.output.append(text + "\n")
            elif op == "PRINTLN_EMPTY":
                print()
                self.output.append("\n")

            elif op == "HALT":
                return

            else:
                raise GVMError(f"Unknown instruction: {op}")

    # ---- stack/helpers ----

    def _pop(self):
        if not self.stack:
            raise GVMError("Stack underflow")
        return self.stack.pop()

    def _jump_target(self, target, frame):
        if not isinstance(target, int) or target < 0 or target > len(frame["code"]):
            raise GVMError(f"Invalid jump target: {target}")
        return target

    def _load_local(self, frame, name):
        if name not in frame["locals"]:
            raise GVMError(f"Undefined local variable '{name}'")
        self.stack.append(frame["locals"][name])

    def _store_local(self, frame, name):
        frame["locals"][name] = self._pop()

    def _load_global(self, name):
        if name not in self.globals:
            raise GVMError(f"Undefined global variable '{name}'")
        self.stack.append(self.globals[name])

    def _store_global(self, name):
        self.globals[name] = self._pop()

    def _check_number(self, value, op):
        if _is_bool(value) or not (_is_int(value) or isinstance(value, float)):
            raise GVMError(f"Operator '{op}' requires a number")

    def _bin_add(self):
        b = self._pop()
        a = self._pop()
        if isinstance(a, str) and isinstance(b, str):
            self.stack.append(a + b)
            return
        if (_is_int(a) or isinstance(a, float)) and (_is_int(b) or isinstance(b, float)):
            if _is_bool(a) or _is_bool(b):
                raise GVMError("Operator 'ADD' cannot be applied to booleans")
            self.stack.append(a + b)
            return
        raise GVMError("Operator 'ADD' requires two numbers or two strings")

    def _bin_num(self, fn, op):
        b = self._pop()
        a = self._pop()
        if _is_bool(a) or _is_bool(b) or not ((_is_int(a) or isinstance(a, float)) and (_is_int(b) or isinstance(b, float))):
            raise GVMError(f"Operator '{op}' requires numbers")
        self.stack.append(fn(a, b))

    def _bin_div(self):
        b = self._pop()
        a = self._pop()
        if _is_bool(a) or _is_bool(b) or not ((_is_int(a) or isinstance(a, float)) and (_is_int(b) or isinstance(b, float))):
            raise GVMError("Operator 'DIV' requires numbers")
        if b == 0 or b == 0.0:
            raise GVMError("Division by zero")
        if _is_int(a) and _is_int(b):
            sign = -1 if (a < 0) ^ (b < 0) else 1
            self.stack.append(sign * (abs(a) // abs(b)))
        else:
            self.stack.append(a / b)

    def _bin_mod(self):
        b = self._pop()
        a = self._pop()
        if _is_bool(a) or _is_bool(b) or not ((_is_int(a) or isinstance(a, float)) and (_is_int(b) or isinstance(b, float))):
            raise GVMError("Operator 'MOD' requires numbers")
        if b == 0 or b == 0.0:
            raise GVMError("Division by zero")
        if _is_int(a) and _is_int(b):
            sign = -1 if (a < 0) ^ (b < 0) else 1
            q = sign * (abs(a) // abs(b))
            self.stack.append(a - q * b)
        else:
            self.stack.append(a % b)

    def _do_call(self, arg):
        if not (isinstance(arg, tuple) and len(arg) == 2):
            raise GVMError(f"Invalid CALL argument: {arg!r}")
        name, argc = arg
        if not isinstance(argc, int) or argc < 0:
            raise GVMError(f"Invalid argument count: {argc}")
        if len(self.stack) < argc:
            raise GVMError("Stack underflow on CALL")
        args = []
        for _ in range(argc):
            args.append(self._pop())
        args.reverse()
        self._call_function(name, args)

    def _do_return(self, has_value):
        if not self.frames:
            raise GVMError("RETURN with no active frame")
        value = self._pop() if has_value else None
        # pop current frame
        self.frames.pop()
        if not self.frames:
            # Returning from main: just stop.
            return
        if has_value:
            self.stack.append(value)
        # if void return, push nothing


if __name__ == "__main__":
    import os
    import sys

    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)

    from compiler.lexer import lex
    from compiler.parser import Parser
    from compiler.semantic import SemanticAnalyzer
    from compiler.codegen import CodeGenerator

    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "examples", "hello.gnx")
    with open(path, "r") as f:
        source = f.read()
    tokens = lex(source)
    parser = Parser(tokens)
    program = parser.parse_program()
    analyzer = SemanticAnalyzer()
    analyzer.analyze(program)
    gen = CodeGenerator()
    bytecode = gen.generate(program)
    vm = GVM(bytecode)
    vm.run()
