//! GVM — the Gexo Virtual Machine.
//!
//! Runs bytecode made by the Gexo compiler (`gexo build`):
//!
//!     gvm program.gxb      run a .gxb file
//!     gvm -                read the bytecode from stdin (used by `gexo run file.gx`)
//!
//! How it is fast: before running, `load` turns every name into a number.
//! Opcodes become an enum, local variables become slot numbers, globals become
//! indexes into one array and calls point straight at the function. The main
//! loop in `execute` then never looks up a string.

use std::fmt;
use std::io::{self, IsTerminal, Read, Write};
use std::process;
use std::rc::Rc;

use serde_json::Value as Json;

const BYTECODE_FORMAT: &str = "gxb";
const BYTECODE_VERSION: i64 = 3;
const MAX_FRAMES: usize = 1000;

// ---------------------------------------------------------------- values

#[derive(Clone, Debug)]
enum Value {
    Int(i64),
    Float(f64),
    Bool(bool),
    Str(Rc<str>),
    Null,
    /// A variable slot that was never stored to.
    Undefined,
}

impl Value {
    fn is_number(&self) -> bool {
        matches!(self, Value::Int(_) | Value::Float(_))
    }

    fn as_f64(&self) -> f64 {
        match self {
            Value::Int(i) => *i as f64,
            Value::Float(f) => *f,
            Value::Bool(b) => *b as i64 as f64,
            _ => 0.0,
        }
    }

    fn truthy(&self) -> bool {
        match self {
            Value::Bool(b) => *b,
            Value::Int(i) => *i != 0,
            Value::Float(f) => *f != 0.0,
            Value::Str(s) => !s.is_empty(),
            Value::Null | Value::Undefined => false,
        }
    }

    fn type_name(&self) -> &'static str {
        match self {
            Value::Int(_) => "int",
            Value::Float(_) => "float",
            Value::Bool(_) => "bool",
            Value::Str(_) => "string",
            Value::Null | Value::Undefined => "nothing",
        }
    }
}

impl fmt::Display for Value {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        match self {
            Value::Int(i) => write!(f, "{}", i),
            Value::Float(x) => f.write_str(&format_float(*x)),
            Value::Bool(b) => f.write_str(if *b { "true" } else { "false" }),
            Value::Str(s) => f.write_str(s),
            Value::Null | Value::Undefined => f.write_str("None"),
        }
    }
}

/// Prints a float the way the Gexo docs show it: always with a decimal point
/// (`3.0`, `0.1`), and with an exponent only for very big or small numbers
/// (`1e+16`, `1.5e-05`).
fn format_float(x: f64) -> String {
    if x.is_nan() {
        return "nan".into();
    }
    if x.is_infinite() {
        return if x > 0.0 { "inf" } else { "-inf" }.into();
    }
    if x == 0.0 {
        return if x.is_sign_negative() { "-0.0" } else { "0.0" }.into();
    }
    // `{:e}` gives the shortest digits that read back as the same number.
    let sci = format!("{:e}", x);
    let (mantissa, exp) = sci.split_once('e').unwrap();
    let exp: i32 = exp.parse().unwrap();
    let sign = if x < 0.0 { "-" } else { "" };
    let digits: String = mantissa.chars().filter(|c| c.is_ascii_digit()).collect();
    let n = digits.len() as i32;

    if (-4..16).contains(&exp) {
        let point = exp + 1; // digits before the decimal point
        if point <= 0 {
            format!("{}0.{}{}", sign, "0".repeat((-point) as usize), digits)
        } else if point >= n {
            format!("{}{}{}.0", sign, digits, "0".repeat((point - n) as usize))
        } else {
            let p = point as usize;
            format!("{}{}.{}", sign, &digits[..p], &digits[p..])
        }
    } else {
        let m = if n == 1 { digits.clone() } else { format!("{}.{}", &digits[..1], &digits[1..]) };
        format!("{}{}e{}{:02}", sign, m, if exp < 0 { '-' } else { '+' }, exp.abs())
    }
}

// ---------------------------------------------------------------- program

/// One instruction, with every name already turned into a number.
#[derive(Debug)]
enum Op {
    Push(Value),
    Pop,
    LoadLocal(usize),
    StoreLocal(usize),
    LoadGlobal(usize),
    StoreGlobal(usize),
    Add,
    Sub,
    Mul,
    Div,
    Mod,
    Neg,
    Eq,
    Ne,
    Lt,
    Gt,
    Le,
    Ge,
    Not,
    Jump(usize),
    JumpIfFalse(usize),
    Call { function: usize, argc: usize },
    CallUnknown { name: Rc<str>, argc: usize },
    Return(bool),
    Print,
    Println,
    PrintlnEmpty,
    Halt,
    /// A broken instruction. It only fails if the program reaches it.
    Invalid(String),
}

struct Function {
    name: Rc<str>,
    params: usize,
    /// Names of all local slots (parameters first), for error messages.
    locals: Vec<Rc<str>>,
    code: Vec<Op>,
}

struct Program {
    functions: Vec<Function>,
    main: usize,
    globals: Vec<Rc<str>>,
}

// ---------------------------------------------------------------- loading

fn python_repr(v: &Json) -> String {
    match v {
        Json::Null => "None".into(),
        Json::Bool(true) => "True".into(),
        Json::Bool(false) => "False".into(),
        Json::String(s) => format!("'{}'", s),
        other => other.to_string(),
    }
}

fn json_to_value(v: &Json) -> Option<Value> {
    Some(match v {
        Json::Null => Value::Null,
        Json::Bool(b) => Value::Bool(*b),
        Json::String(s) => Value::Str(Rc::from(s.as_str())),
        Json::Number(n) => match n.as_i64() {
            Some(i) => Value::Int(i),
            None => Value::Float(n.as_f64()?),
        },
        _ => return None,
    })
}

fn index_of(names: &mut Vec<Rc<str>>, name: &str) -> usize {
    match names.iter().position(|n| &**n == name) {
        Some(i) => i,
        None => {
            names.push(Rc::from(name));
            names.len() - 1
        }
    }
}

fn load(text: &str, file: &str) -> Result<Program, String> {
    let invalid = || format!("'{}' is not a valid .gxb file", file);
    let data: Json = serde_json::from_str(text).map_err(|_| invalid())?;
    if data.get("format").and_then(Json::as_str) != Some(BYTECODE_FORMAT) {
        return Err(invalid());
    }
    let version = data.get("version").cloned().unwrap_or(Json::Null);
    if version.as_i64() != Some(BYTECODE_VERSION) {
        return Err(format!(
            "'{}' has bytecode version {}, but this GVM runs version {}; build it again",
            file,
            python_repr(&version),
            BYTECODE_VERSION
        ));
    }
    let functions = data.get("functions").and_then(Json::as_object).ok_or_else(invalid)?;
    if !functions.contains_key("<main>") {
        return Err("Program must be a dict containing a '<main>' function".into());
    }

    // Number every function first, so calls can point at them.
    let names: Vec<&String> = functions.keys().collect();
    let function_index = |name: &str| names.iter().position(|n| n.as_str() == name);

    let mut globals: Vec<Rc<str>> = Vec::new();
    let mut program_functions = Vec::with_capacity(names.len());

    for name in &names {
        let body = &functions[name.as_str()];
        let mut locals: Vec<Rc<str>> = Vec::new();
        let params = body.get("params").and_then(Json::as_array).cloned().unwrap_or_default();
        for p in &params {
            locals.push(Rc::from(p.as_str().ok_or_else(invalid)?));
        }
        let code_json = body.get("code").and_then(Json::as_array).ok_or_else(invalid)?;
        let length = code_json.len();
        let mut code = Vec::with_capacity(length);

        for instr in code_json {
            let pair = instr.as_array().filter(|a| a.len() == 2);
            let Some(pair) = pair else {
                code.push(Op::Invalid(format!("Invalid instruction: {}", instr)));
                continue;
            };
            let (op, arg) = (pair[0].as_str().unwrap_or(""), &pair[1]);
            let name_arg = || arg.as_str();
            let jump = |make: fn(usize) -> Op| match arg.as_u64() {
                Some(t) if (t as usize) <= length => make(t as usize),
                _ => Op::Invalid(format!("Invalid jump target: {}", python_repr(arg))),
            };
            let bad_name = || Op::Invalid(format!("Invalid instruction: {}", instr));

            code.push(match op {
                "PUSH" => match json_to_value(arg) {
                    Some(v) => Op::Push(v),
                    None => Op::Invalid(format!("Invalid PUSH value: {}", arg)),
                },
                "POP" => Op::Pop,
                "LOAD_LOCAL" => name_arg().map_or_else(bad_name, |n| Op::LoadLocal(index_of(&mut locals, n))),
                "STORE_LOCAL" => name_arg().map_or_else(bad_name, |n| Op::StoreLocal(index_of(&mut locals, n))),
                "LOAD_GLOBAL" => name_arg().map_or_else(bad_name, |n| Op::LoadGlobal(index_of(&mut globals, n))),
                "STORE_GLOBAL" => name_arg().map_or_else(bad_name, |n| Op::StoreGlobal(index_of(&mut globals, n))),
                "ADD" => Op::Add,
                "SUB" => Op::Sub,
                "MUL" => Op::Mul,
                "DIV" => Op::Div,
                "MOD" => Op::Mod,
                "NEG" => Op::Neg,
                "EQ" => Op::Eq,
                "NE" => Op::Ne,
                "LT" => Op::Lt,
                "GT" => Op::Gt,
                "LE" => Op::Le,
                "GE" => Op::Ge,
                "NOT" => Op::Not,
                "JUMP" => jump(Op::Jump),
                "JUMP_IF_FALSE" => jump(Op::JumpIfFalse),
                "CALL" => {
                    let call = arg.as_array().filter(|a| a.len() == 2);
                    match call.and_then(|a| Some((a[0].as_str()?, a[1].as_u64()? as usize))) {
                        Some((callee, argc)) => match function_index(callee) {
                            Some(function) => Op::Call { function, argc },
                            None => Op::CallUnknown { name: Rc::from(callee), argc },
                        },
                        None => Op::Invalid(format!("Invalid CALL argument: {}", arg)),
                    }
                }
                "RETURN" => Op::Return(json_to_value(arg).map_or(false, |v| v.truthy())),
                "PRINT" => Op::Print,
                "PRINTLN" => Op::Println,
                "PRINTLN_EMPTY" => Op::PrintlnEmpty,
                "HALT" => Op::Halt,
                other => Op::Invalid(format!("Unknown instruction: {}", other)),
            });
        }

        program_functions.push(Function {
            name: Rc::from(name.as_str()),
            params: params.len(),
            locals,
            code,
        });
    }

    Ok(Program {
        main: function_index("<main>").unwrap(),
        functions: program_functions,
        globals,
    })
}

// ---------------------------------------------------------------- running

struct Frame {
    function: usize,
    ip: usize,
    base: usize,
}

fn overflow() -> String {
    "Integer overflow (the number is too big for an int)".into()
}

fn numbers_only(a: &Value, b: &Value, op: &str) -> Result<(), String> {
    if a.is_number() && b.is_number() {
        Ok(())
    } else {
        Err(format!("Operator '{}' requires numbers", op))
    }
}

fn add(a: Value, b: Value) -> Result<Value, String> {
    match (&a, &b) {
        (Value::Int(x), Value::Int(y)) => x.checked_add(*y).map(Value::Int).ok_or_else(overflow),
        (Value::Str(x), Value::Str(y)) => {
            let mut s = String::with_capacity(x.len() + y.len());
            s.push_str(x);
            s.push_str(y);
            Ok(Value::Str(Rc::from(s)))
        }
        _ if a.is_number() && b.is_number() => Ok(Value::Float(a.as_f64() + b.as_f64())),
        (Value::Bool(_), _) | (_, Value::Bool(_))
            if matches!(a, Value::Int(_) | Value::Float(_) | Value::Bool(_))
                && matches!(b, Value::Int(_) | Value::Float(_) | Value::Bool(_)) =>
        {
            Err("Operator 'ADD' cannot be applied to booleans".into())
        }
        _ => Err("Operator 'ADD' requires two numbers or two strings".into()),
    }
}

fn arith(a: Value, b: Value, op: &str) -> Result<Value, String> {
    numbers_only(&a, &b, op)?;
    if let (Value::Int(x), Value::Int(y)) = (&a, &b) {
        let r = if op == "SUB" { x.checked_sub(*y) } else { x.checked_mul(*y) };
        return r.map(Value::Int).ok_or_else(overflow);
    }
    let (x, y) = (a.as_f64(), b.as_f64());
    Ok(Value::Float(if op == "SUB" { x - y } else { x * y }))
}

fn divide(a: Value, b: Value, modulo: bool) -> Result<Value, String> {
    numbers_only(&a, &b, if modulo { "MOD" } else { "DIV" })?;
    if b.as_f64() == 0.0 {
        return Err("Division by zero".into());
    }
    if let (Value::Int(x), Value::Int(y)) = (&a, &b) {
        // Rust's / and % already round toward zero, like Gexo.
        return if modulo {
            Ok(Value::Int(if *y == -1 { 0 } else { x % y }))
        } else {
            x.checked_div(*y).map(Value::Int).ok_or_else(overflow)
        };
    }
    let (x, y) = (a.as_f64(), b.as_f64());
    if modulo {
        // Float % takes the sign of the right side.
        let mut r = x % y;
        if r != 0.0 && (r < 0.0) != (y < 0.0) {
            r += y;
        } else if r == 0.0 {
            r = 0.0f64.copysign(y);
        }
        Ok(Value::Float(r))
    } else {
        Ok(Value::Float(x / y))
    }
}

fn equal(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => x == y,
        (Value::Str(x), Value::Str(y)) => x == y,
        (Value::Bool(x), Value::Bool(y)) => x == y,
        (Value::Null, Value::Null) => true,
        _ if matches!(a, Value::Int(_) | Value::Float(_) | Value::Bool(_))
            && matches!(b, Value::Int(_) | Value::Float(_) | Value::Bool(_)) =>
        {
            a.as_f64() == b.as_f64()
        }
        _ => false,
    }
}

/// `<`, `>`, `<=` and `>=`. `want` lists which orderings make it true.
fn compare(a: &Value, b: &Value, op: &str, want: [bool; 3]) -> Result<Value, String> {
    use std::cmp::Ordering::*;
    let order = match (a, b) {
        (Value::Int(x), Value::Int(y)) => Some(x.cmp(y)),
        (Value::Str(x), Value::Str(y)) => Some(x.cmp(y)),
        _ if !matches!(a, Value::Str(_) | Value::Null | Value::Undefined)
            && !matches!(b, Value::Str(_) | Value::Null | Value::Undefined) =>
        {
            a.as_f64().partial_cmp(&b.as_f64())
        }
        _ => {
            return Err(format!(
                "Operator '{}' cannot compare {} and {}",
                op,
                a.type_name(),
                b.type_name()
            ))
        }
    };
    Ok(Value::Bool(match order {
        Some(Less) => want[0],
        Some(Equal) => want[1],
        Some(Greater) => want[2],
        None => false, // NaN
    }))
}

fn execute(program: &Program, out: &mut dyn Write) -> Result<(), String> {
    let mut stack: Vec<Value> = Vec::with_capacity(256);
    let mut locals: Vec<Value> = Vec::with_capacity(1024);
    let mut globals: Vec<Value> = vec![Value::Undefined; program.globals.len()];
    let mut frames: Vec<Frame> = Vec::with_capacity(64);

    // The running function's state lives in local variables (fast);
    // it is saved into `frames` only when calling another function.
    let mut func = &program.functions[program.main];
    let mut ip = 0usize;
    let mut base = 0usize;
    locals.resize(func.locals.len(), Value::Undefined);
    frames.push(Frame { function: program.main, ip: 0, base: 0 });

    macro_rules! pop {
        () => {
            match stack.pop() {
                Some(v) => v,
                None => return Err("Stack underflow".into()),
            }
        };
    }
    macro_rules! write_out {
        ($($t:tt)*) => {
            // A closed output (e.g. `| head`) just stops the program quietly.
            if write!(out, $($t)*).is_err() {
                return Ok(());
            }
        };
    }

    loop {
        let Some(op) = func.code.get(ip) else {
            return Err(format!("Instruction pointer out of range in '{}': {}", func.name, ip));
        };
        ip += 1;

        match op {
            Op::Push(v) => stack.push(v.clone()),
            Op::Pop => {
                pop!();
            }
            Op::LoadLocal(slot) => match &locals[base + slot] {
                Value::Undefined => {
                    return Err(format!("Undefined local variable '{}'", func.locals[*slot]))
                }
                v => stack.push(v.clone()),
            },
            Op::StoreLocal(slot) => locals[base + slot] = pop!(),
            Op::LoadGlobal(slot) => match &globals[*slot] {
                Value::Undefined => {
                    return Err(format!("Undefined global variable '{}'", program.globals[*slot]))
                }
                v => stack.push(v.clone()),
            },
            Op::StoreGlobal(slot) => globals[*slot] = pop!(),

            Op::Add => {
                let b = pop!();
                let a = pop!();
                stack.push(match (a, b) {
                    (Value::Int(x), Value::Int(y)) => Value::Int(x.checked_add(y).ok_or_else(overflow)?),
                    (a, b) => add(a, b)?,
                });
            }
            Op::Sub => {
                let b = pop!();
                let a = pop!();
                stack.push(match (a, b) {
                    (Value::Int(x), Value::Int(y)) => Value::Int(x.checked_sub(y).ok_or_else(overflow)?),
                    (a, b) => arith(a, b, "SUB")?,
                });
            }
            Op::Mul => {
                let b = pop!();
                let a = pop!();
                stack.push(arith(a, b, "MUL")?);
            }
            Op::Div => {
                let b = pop!();
                let a = pop!();
                stack.push(divide(a, b, false)?);
            }
            Op::Mod => {
                let b = pop!();
                let a = pop!();
                stack.push(divide(a, b, true)?);
            }
            Op::Neg => {
                let v = match pop!() {
                    Value::Int(i) => Value::Int(i.checked_neg().ok_or_else(overflow)?),
                    Value::Float(f) => Value::Float(-f),
                    _ => return Err("Operator 'NEG' requires a number".into()),
                };
                stack.push(v);
            }

            Op::Eq | Op::Ne => {
                let b = pop!();
                let a = pop!();
                let same = equal(&a, &b);
                stack.push(Value::Bool(if matches!(op, Op::Eq) { same } else { !same }));
            }
            Op::Lt | Op::Gt | Op::Le | Op::Ge => {
                let b = pop!();
                let a = pop!();
                let result = match (&a, &b, op) {
                    (Value::Int(x), Value::Int(y), Op::Lt) => Value::Bool(x < y),
                    (_, _, Op::Lt) => compare(&a, &b, "LT", [true, false, false])?,
                    (_, _, Op::Gt) => compare(&a, &b, "GT", [false, false, true])?,
                    (_, _, Op::Le) => compare(&a, &b, "LE", [true, true, false])?,
                    _ => compare(&a, &b, "GE", [false, true, true])?,
                };
                stack.push(result);
            }
            Op::Not => {
                let v = pop!();
                stack.push(Value::Bool(!v.truthy()));
            }

            Op::Jump(target) => ip = *target,
            Op::JumpIfFalse(target) => {
                if !pop!().truthy() {
                    ip = *target;
                }
            }

            Op::Call { function, argc } => {
                let argc = *argc;
                if stack.len() < argc {
                    return Err("Stack underflow on CALL".into());
                }
                if frames.len() >= MAX_FRAMES {
                    return Err("Maximum call depth exceeded".into());
                }
                let callee = &program.functions[*function];
                if argc != callee.params {
                    return Err(format!(
                        "Function '{}' expected {} argument(s), got {}",
                        callee.name, callee.params, argc
                    ));
                }
                frames.last_mut().unwrap().ip = ip;
                let new_base = locals.len();
                let first_arg = stack.len() - argc;
                locals.extend(stack.drain(first_arg..));
                locals.resize(new_base + callee.locals.len(), Value::Undefined);
                frames.push(Frame { function: *function, ip: 0, base: new_base });
                func = callee;
                ip = 0;
                base = new_base;
            }
            Op::CallUnknown { name, argc } => {
                if stack.len() < *argc {
                    return Err("Stack underflow on CALL".into());
                }
                return Err(format!("Unknown function '{}'", name));
            }
            Op::Return(has_value) => {
                let value = if *has_value { Some(pop!()) } else { None };
                frames.pop();
                locals.truncate(base);
                let Some(caller) = frames.last() else {
                    return Ok(()); // returned from <main>
                };
                func = &program.functions[caller.function];
                ip = caller.ip;
                base = caller.base;
                if let Some(v) = value {
                    stack.push(v);
                }
            }

            Op::Print => {
                let v = pop!();
                write_out!("{}", v);
            }
            Op::Println => {
                let v = pop!();
                write_out!("{}\n", v);
            }
            Op::PrintlnEmpty => write_out!("\n"),
            Op::Halt => return Ok(()),
            Op::Invalid(message) => return Err(message.clone()),
        }
    }
}

// ---------------------------------------------------------------- main

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 2 {
        println!("Usage: gvm <file.gxb>");
        println!("       gvm -          (read bytecode from stdin)");
        process::exit(1);
    }
    let file = &args[1];

    let (text, shown_name) = if file == "-" {
        let mut text = String::new();
        if io::stdin().read_to_string(&mut text).is_err() {
            println!("Runtime error: could not read bytecode from stdin");
            process::exit(1);
        }
        (text, "<stdin>".to_string())
    } else {
        match std::fs::read(file) {
            Ok(bytes) => (String::from_utf8_lossy(&bytes).into_owned(), file.clone()),
            Err(_) => {
                println!("GEXO: file '{}' not found", file);
                process::exit(1);
            }
        }
    };

    let program = match load(&text, &shown_name) {
        Ok(p) => p,
        Err(e) => {
            println!("Runtime error: {}", e);
            process::exit(1);
        }
    };

    // Buffered output: line by line in a terminal, in big blocks otherwise.
    let stdout = io::stdout();
    let mut out: Box<dyn Write> = if stdout.is_terminal() {
        Box::new(io::LineWriter::new(stdout.lock()))
    } else {
        Box::new(io::BufWriter::with_capacity(64 * 1024, stdout.lock()))
    };

    let result = execute(&program, &mut *out);
    let _ = out.flush();
    drop(out);
    if let Err(e) = result {
        println!("Runtime error: {}", e);
        process::exit(1);
    }
}
