//! GVM — the Gexo Virtual Machine.
//!
//! Runs bytecode made by the Gexo compiler (`gexo build`):
//!
//!     gvm program.gxb      run a .gxb file
//!     gvm -                read the bytecode from stdin (used by `gexo run file.gx`)
//!
//! How it is fast:
//!
//! * It is a register machine. Every function has numbered registers (its
//!   parameters, locals and temporaries), and an instruction names them
//!   directly: `ADD_INT [x, y, z]` is `x = y + z` in one step.
//! * Instructions are typed. The compiler knows the types, so `ADD_INT` only
//!   has to add two ints; it never has to work out what kind of `+` it is.
//! * Common pairs are one instruction: compare-and-jump, `x + 5`, `x < 100`.
//! * Before running, `load` checks every register number, jump target and
//!   call. So the main loop can skip those checks (see the `unsafe` notes).
//! * Calls copy nothing: the caller computes the arguments right where the
//!   called function's parameters will be.

use std::fmt;
use std::io::{self, IsTerminal, Read, Write};
use std::process;
use std::rc::Rc;

use serde_json::Value as Json;

mod verify;

const BYTECODE_FORMAT: &str = "gxb";
const BYTECODE_VERSION: i64 = 4;
const MAX_FRAMES: usize = 1000;
/// `CALL` with this as the result register throws the result away.
const NO_REGISTER: u16 = u16::MAX;

// ---------------------------------------------------------------- values

/// One value. 16 bytes: a tag and 8 bytes of data.
#[derive(Clone, Debug)]
enum Value {
    Int(i64),
    Float(f64),
    Bool(bool),
    /// `Rc<String>` (not `Rc<str>`) so `s += "x"` can grow the string in place
    /// when nothing else shares it.
    Str(Rc<String>),
    Null,
    /// A register that was never written to.
    Undefined,
}

const _: () = assert!(std::mem::size_of::<Value>() == 16);

impl Value {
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

/// A register number inside the running function's frame.
type Reg = u16;

/// One instruction, with every name already turned into a number.
/// `d` is the register written, `a`/`b`/`s` registers read, `k` a constant,
/// `t` a jump target. 16 bytes each.
#[derive(Clone, Copy, Debug)]
enum Instr {
    Move { d: Reg, s: Reg },
    LoadInt { d: Reg, k: i64 },
    LoadFloat { d: Reg, k: f64 },
    LoadBool { d: Reg, k: bool },
    LoadStr { d: Reg, k: u32 },
    LoadNull { d: Reg },
    GetGlobal { d: Reg, g: u32 },
    SetGlobal { g: u32, s: Reg },

    AddInt { d: Reg, a: Reg, b: Reg },
    SubInt { d: Reg, a: Reg, b: Reg },
    MulInt { d: Reg, a: Reg, b: Reg },
    DivInt { d: Reg, a: Reg, b: Reg },
    ModInt { d: Reg, a: Reg, b: Reg },
    AddIntK { d: Reg, a: Reg, k: i64 },
    SubIntK { d: Reg, a: Reg, k: i64 },
    MulIntK { d: Reg, a: Reg, k: i64 },
    /// `k` is never 0: the loader turns a division by a constant 0 into `Fail`.
    DivIntK { d: Reg, a: Reg, k: i64 },
    ModIntK { d: Reg, a: Reg, k: i64 },

    AddFloat { d: Reg, a: Reg, b: Reg },
    SubFloat { d: Reg, a: Reg, b: Reg },
    MulFloat { d: Reg, a: Reg, b: Reg },
    DivFloat { d: Reg, a: Reg, b: Reg },
    ModFloat { d: Reg, a: Reg, b: Reg },
    AddFloatK { d: Reg, a: Reg, k: f64 },
    SubFloatK { d: Reg, a: Reg, k: f64 },
    MulFloatK { d: Reg, a: Reg, k: f64 },
    DivFloatK { d: Reg, a: Reg, k: f64 },
    /// `d = k - a`
    RSubFloatK { d: Reg, a: Reg, k: f64 },
    /// `d = k / a`
    RDivFloatK { d: Reg, a: Reg, k: f64 },
    IntToFloat { d: Reg, s: Reg },

    Concat { d: Reg, a: Reg, b: Reg },
    /// `d = a + strings[k]`
    ConcatK { d: Reg, a: Reg, k: u32 },
    NegInt { d: Reg, s: Reg },
    NegFloat { d: Reg, s: Reg },
    Not { d: Reg, s: Reg },

    LtInt { d: Reg, a: Reg, b: Reg },
    LeInt { d: Reg, a: Reg, b: Reg },
    EqInt { d: Reg, a: Reg, b: Reg },
    NeInt { d: Reg, a: Reg, b: Reg },
    LtFloat { d: Reg, a: Reg, b: Reg },
    LeFloat { d: Reg, a: Reg, b: Reg },
    EqFloat { d: Reg, a: Reg, b: Reg },
    NeFloat { d: Reg, a: Reg, b: Reg },
    Eq { d: Reg, a: Reg, b: Reg },
    Ne { d: Reg, a: Reg, b: Reg },

    Jump { t: u32 },
    JumpIfTrue { a: Reg, t: u32 },
    JumpIfFalse { a: Reg, t: u32 },
    JumpIfLtInt { a: Reg, b: Reg, t: u32 },
    JumpIfLeInt { a: Reg, b: Reg, t: u32 },
    JumpIfEqInt { a: Reg, b: Reg, t: u32 },
    JumpIfNeInt { a: Reg, b: Reg, t: u32 },
    JumpIfLtIntK { a: Reg, k: i64, t: u32 },
    JumpIfLeIntK { a: Reg, k: i64, t: u32 },
    JumpIfGtIntK { a: Reg, k: i64, t: u32 },
    JumpIfGeIntK { a: Reg, k: i64, t: u32 },
    JumpIfEqIntK { a: Reg, k: i64, t: u32 },
    JumpIfNeIntK { a: Reg, k: i64, t: u32 },
    /// Counting loops: `a += 1` (or `a -= 1`), then jump if `a < k` (etc.).
    IncJumpIfLtIntK { a: Reg, k: i64, t: u32 },
    IncJumpIfLeIntK { a: Reg, k: i64, t: u32 },
    DecJumpIfGtIntK { a: Reg, k: i64, t: u32 },
    DecJumpIfGeIntK { a: Reg, k: i64, t: u32 },
    IncJumpIfLtInt { a: Reg, b: Reg, t: u32 },
    IncJumpIfLeInt { a: Reg, b: Reg, t: u32 },
    DecJumpIfGtInt { a: Reg, b: Reg, t: u32 },
    DecJumpIfGeInt { a: Reg, b: Reg, t: u32 },

    /// The arguments are already in registers `first..first+argc`, which
    /// become the called function's first registers.
    Call { function: u32, first: Reg, d: Reg },
    Return { s: Reg },
    ReturnVoid,

    Print { s: Reg },
    Println { s: Reg },
    PrintlnEmpty,
    Halt,
    /// A broken instruction, or one that always fails. It only fails if the
    /// program reaches it. `m` indexes `Program::messages`.
    Fail { m: u32 },
}

const _: () = assert!(std::mem::size_of::<Instr>() == 16);

struct Function {
    name: Rc<str>,
    params: usize,
    /// Number of registers; every register in `code` is below this.
    registers: usize,
    /// Names of the first registers (parameters and local variables).
    names: Vec<Rc<str>>,
    /// Always ends with a `Fail`, so running off the end is caught.
    code: Vec<Instr>,
}

struct Program {
    functions: Vec<Function>,
    main: usize,
    /// The first `globals` registers of `<main>` are the global variables.
    globals: usize,
    strings: Vec<Rc<String>>,
    messages: Vec<String>,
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

fn overflow() -> String {
    "Integer overflow (the number is too big for an int)".into()
}

/// Turns the JSON instructions of one function into `Instr`s, checking every
/// register, jump target and call. Anything wrong becomes a `Fail`.
struct Loader<'a> {
    function_names: &'a [String],
    function_params: &'a [usize],
    global_names: &'a [Rc<str>],
    strings: Vec<Rc<String>>,
    messages: Vec<String>,
}

impl Loader<'_> {
    fn fail(&mut self, message: String) -> Instr {
        self.messages.push(message);
        Instr::Fail { m: (self.messages.len() - 1) as u32 }
    }

    fn function(&mut self, name: &str, registers: usize, code_json: &[Json]) -> Vec<Instr> {
        let length = code_json.len();
        let mut code = Vec::with_capacity(length + 1);
        for instr in code_json {
            let decoded = self.instruction(instr, registers, length);
            code.push(match decoded {
                Ok(i) => i,
                Err(message) => self.fail(message),
            });
        }
        // Running past the last instruction lands here.
        let end = self.fail(format!("Instruction pointer out of range in '{}': {}", name, length));
        code.push(end);
        code
    }

    fn instruction(&mut self, instr: &Json, registers: usize, length: usize) -> Result<Instr, String> {
        let bad = || format!("Invalid instruction: {}", instr);
        let pair = instr.as_array().filter(|a| a.len() == 2).ok_or_else(bad)?;
        let (op, arg) = (pair[0].as_str().unwrap_or(""), &pair[1]);
        let list: &[Json] = arg.as_array().map(|a| a.as_slice()).unwrap_or(&[]);

        // Readers for the parts of the argument.
        let reg_of = |v: &Json| -> Result<Reg, String> {
            match v.as_u64() {
                Some(r) if (r as usize) < registers => Ok(r as Reg),
                _ => Err(format!("Invalid register {} in {}", v, instr)),
            }
        };
        let reg = |i: usize| -> Result<Reg, String> { reg_of(list.get(i).ok_or_else(bad)?) };
        let int = |i: usize| -> Result<i64, String> { list.get(i).and_then(Json::as_i64).ok_or_else(bad) };
        let float = |i: usize| -> Result<f64, String> { list.get(i).and_then(Json::as_f64).ok_or_else(bad) };
        let target_of = |v: &Json| -> Result<u32, String> {
            match v.as_u64() {
                Some(t) if (t as usize) <= length => Ok(t as u32),
                _ => Err(format!("Invalid jump target: {}", python_repr(v))),
            }
        };
        let target = |i: usize| -> Result<u32, String> { target_of(list.get(i).ok_or_else(bad)?) };
        let arity = |n: usize| -> Result<(), String> { if list.len() == n { Ok(()) } else { Err(bad()) } };

        macro_rules! three {
            ($variant:ident) => {{
                arity(3)?;
                Instr::$variant { d: reg(0)?, a: reg(1)?, b: reg(2)? }
            }};
        }
        macro_rules! two {
            ($variant:ident) => {{
                arity(2)?;
                Instr::$variant { d: reg(0)?, s: reg(1)? }
            }};
        }
        macro_rules! int_k {
            ($variant:ident) => {{
                arity(3)?;
                Instr::$variant { d: reg(0)?, a: reg(1)?, k: int(2)? }
            }};
        }
        macro_rules! float_k {
            ($variant:ident) => {{
                arity(3)?;
                Instr::$variant { d: reg(0)?, a: reg(1)?, k: float(2)? }
            }};
        }
        macro_rules! jump_int {
            ($variant:ident) => {{
                arity(3)?;
                Instr::$variant { a: reg(0)?, b: reg(1)?, t: target(2)? }
            }};
        }
        macro_rules! jump_int_k {
            ($variant:ident) => {{
                arity(3)?;
                Instr::$variant { a: reg(0)?, k: int(1)?, t: target(2)? }
            }};
        }

        Ok(match op {
            "MOVE" => two!(Move),
            "LOAD_CONST" => {
                arity(2)?;
                let d = reg(0)?;
                match &list[1] {
                    Json::Null => Instr::LoadNull { d },
                    Json::Bool(k) => Instr::LoadBool { d, k: *k },
                    Json::String(s) => {
                        self.strings.push(Rc::new(s.clone()));
                        Instr::LoadStr { d, k: (self.strings.len() - 1) as u32 }
                    }
                    Json::Number(n) => match n.as_i64() {
                        Some(k) => Instr::LoadInt { d, k },
                        None if n.is_u64() => return Err(overflow()),
                        None => Instr::LoadFloat { d, k: n.as_f64().ok_or_else(bad)? },
                    },
                    _ => return Err(format!("Invalid LOAD_CONST value: {}", list[1])),
                }
            }
            "GET_GLOBAL" | "SET_GLOBAL" => {
                arity(2)?;
                let name_at = if op == "GET_GLOBAL" { 1 } else { 0 };
                let name = list[name_at].as_str().ok_or_else(bad)?;
                let Some(g) = self.global_names.iter().position(|n| &**n == name) else {
                    return Err(format!("Undefined global variable '{}'", name));
                };
                if op == "GET_GLOBAL" {
                    Instr::GetGlobal { d: reg(0)?, g: g as u32 }
                } else {
                    Instr::SetGlobal { g: g as u32, s: reg(1)? }
                }
            }

            "ADD_INT" => three!(AddInt),
            "SUB_INT" => three!(SubInt),
            "MUL_INT" => three!(MulInt),
            "DIV_INT" => three!(DivInt),
            "MOD_INT" => three!(ModInt),
            "ADD_INT_K" => int_k!(AddIntK),
            "SUB_INT_K" => int_k!(SubIntK),
            "MUL_INT_K" => int_k!(MulIntK),
            "DIV_INT_K" | "MOD_INT_K" if int(2) == Ok(0) => return Err("Division by zero".into()),
            "DIV_INT_K" => int_k!(DivIntK),
            "MOD_INT_K" => int_k!(ModIntK),

            "ADD_FLOAT" => three!(AddFloat),
            "SUB_FLOAT" => three!(SubFloat),
            "MUL_FLOAT" => three!(MulFloat),
            "DIV_FLOAT" => three!(DivFloat),
            "MOD_FLOAT" => three!(ModFloat),
            "ADD_FLOAT_K" => float_k!(AddFloatK),
            "SUB_FLOAT_K" => float_k!(SubFloatK),
            "MUL_FLOAT_K" => float_k!(MulFloatK),
            "DIV_FLOAT_K" if float(2) == Ok(0.0) => return Err("Division by zero".into()),
            "DIV_FLOAT_K" => float_k!(DivFloatK),
            "RSUB_FLOAT_K" => float_k!(RSubFloatK),
            "RDIV_FLOAT_K" => float_k!(RDivFloatK),
            "INT_TO_FLOAT" => two!(IntToFloat),

            "CONCAT" => three!(Concat),
            "CONCAT_K" => {
                arity(3)?;
                let (d, a) = (reg(0)?, reg(1)?);
                let text = list[2].as_str().ok_or_else(bad)?;
                self.strings.push(Rc::new(text.to_string()));
                Instr::ConcatK { d, a, k: (self.strings.len() - 1) as u32 }
            }
            "NEG_INT" => two!(NegInt),
            "NEG_FLOAT" => two!(NegFloat),
            "NOT" => two!(Not),

            "LT_INT" => three!(LtInt),
            "LE_INT" => three!(LeInt),
            "EQ_INT" => three!(EqInt),
            "NE_INT" => three!(NeInt),
            "LT_FLOAT" => three!(LtFloat),
            "LE_FLOAT" => three!(LeFloat),
            "EQ_FLOAT" => three!(EqFloat),
            "NE_FLOAT" => three!(NeFloat),
            "EQ" => three!(Eq),
            "NE" => three!(Ne),

            "JUMP" => Instr::Jump { t: target_of(arg)? },
            "JUMP_IF_TRUE" | "JUMP_IF_FALSE" => {
                arity(2)?;
                let (a, t) = (reg(0)?, target(1)?);
                if op == "JUMP_IF_TRUE" {
                    Instr::JumpIfTrue { a, t }
                } else {
                    Instr::JumpIfFalse { a, t }
                }
            }
            "JUMP_IF_LT_INT" => jump_int!(JumpIfLtInt),
            "JUMP_IF_LE_INT" => jump_int!(JumpIfLeInt),
            "JUMP_IF_EQ_INT" => jump_int!(JumpIfEqInt),
            "JUMP_IF_NE_INT" => jump_int!(JumpIfNeInt),
            "JUMP_IF_LT_INT_K" => jump_int_k!(JumpIfLtIntK),
            "JUMP_IF_LE_INT_K" => jump_int_k!(JumpIfLeIntK),
            "JUMP_IF_GT_INT_K" => jump_int_k!(JumpIfGtIntK),
            "JUMP_IF_GE_INT_K" => jump_int_k!(JumpIfGeIntK),
            "JUMP_IF_EQ_INT_K" => jump_int_k!(JumpIfEqIntK),
            "JUMP_IF_NE_INT_K" => jump_int_k!(JumpIfNeIntK),
            "INC_JUMP_IF_LT_INT_K" => jump_int_k!(IncJumpIfLtIntK),
            "INC_JUMP_IF_LE_INT_K" => jump_int_k!(IncJumpIfLeIntK),
            "DEC_JUMP_IF_GT_INT_K" => jump_int_k!(DecJumpIfGtIntK),
            "DEC_JUMP_IF_GE_INT_K" => jump_int_k!(DecJumpIfGeIntK),
            "INC_JUMP_IF_LT_INT" => jump_int!(IncJumpIfLtInt),
            "INC_JUMP_IF_LE_INT" => jump_int!(IncJumpIfLeInt),
            "DEC_JUMP_IF_GT_INT" => jump_int!(DecJumpIfGtInt),
            "DEC_JUMP_IF_GE_INT" => jump_int!(DecJumpIfGeInt),

            "CALL" => {
                arity(4)?;
                let callee = list[0].as_str().ok_or_else(|| format!("Invalid CALL argument: {}", arg))?;
                let first = list[1].as_u64().ok_or_else(|| format!("Invalid CALL argument: {}", arg))?;
                let argc = list[2].as_u64().ok_or_else(|| format!("Invalid CALL argument: {}", arg))?;
                let Some(function) = self.function_names.iter().position(|n| n == callee) else {
                    return Err(format!("Unknown function '{}'", callee));
                };
                let params = self.function_params[function];
                if argc as usize != params {
                    return Err(format!(
                        "Function '{}' expected {} argument(s), got {}",
                        callee, params, argc
                    ));
                }
                // The arguments must lie inside this function's registers.
                if first as usize + params > registers || first >= NO_REGISTER as u64 {
                    return Err(format!("Invalid CALL argument: {}", arg));
                }
                let d = if list[3].is_null() { NO_REGISTER } else { reg(3)? };
                Instr::Call { function: function as u32, first: first as Reg, d }
            }
            "RETURN" => {
                if arg.is_null() {
                    Instr::ReturnVoid
                } else {
                    Instr::Return { s: reg_of(arg)? }
                }
            }
            "PRINT" => Instr::Print { s: reg_of(arg)? },
            "PRINTLN" => Instr::Println { s: reg_of(arg)? },
            "PRINTLN_EMPTY" => Instr::PrintlnEmpty,
            "HALT" => Instr::Halt,
            "ERROR" => return Err(arg.as_str().ok_or_else(bad)?.to_string()),
            other => return Err(format!("Unknown instruction: {}", other)),
        })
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

    // First the shape of every function, so calls can be checked.
    let names: Vec<String> = functions.keys().cloned().collect();
    let mut params = Vec::with_capacity(names.len());
    let mut registers = Vec::with_capacity(names.len());
    let mut register_names = Vec::with_capacity(names.len());
    for name in &names {
        let body = &functions[name.as_str()];
        let count = body.get("params").and_then(Json::as_array).map_or(0, Vec::len);
        let regs = body.get("registers").and_then(Json::as_u64).ok_or_else(invalid)? as usize;
        if regs >= NO_REGISTER as usize || count > regs {
            return Err(format!("Function '{}' has too many registers", name));
        }
        let mut list: Vec<Rc<str>> = Vec::new();
        for n in body.get("locals").and_then(Json::as_array).map_or(&[][..], |a| a.as_slice()) {
            list.push(Rc::from(n.as_str().ok_or_else(invalid)?));
        }
        params.push(count);
        registers.push(regs);
        register_names.push(list);
    }
    let main = names.iter().position(|n| n == "<main>").unwrap();
    let globals = functions["<main>"].get("globals").and_then(Json::as_u64).unwrap_or(0) as usize;
    if globals > registers[main] || globals > register_names[main].len() {
        return Err(invalid());
    }
    let global_names: Vec<Rc<str>> = register_names[main][..globals].to_vec();

    let mut loader = Loader {
        function_names: &names,
        function_params: &params,
        global_names: &global_names,
        strings: Vec::new(),
        messages: Vec::new(),
    };
    let mut program_functions = Vec::with_capacity(names.len());
    for (i, name) in names.iter().enumerate() {
        let code_json = functions[name.as_str()].get("code").and_then(Json::as_array).ok_or_else(invalid)?;
        let code = loader.function(name, registers[i], code_json);
        program_functions.push(Function {
            name: Rc::from(name.as_str()),
            params: params[i],
            registers: registers[i],
            names: std::mem::take(&mut register_names[i]),
            code,
        });
    }

    Ok(Program {
        main,
        functions: program_functions,
        globals,
        strings: loader.strings,
        messages: loader.messages,
    })
}

// ---------------------------------------------------------------- running

/// A function that is waiting for a call to return.
struct Frame<'p> {
    code: &'p [Instr],
    function: usize,
    ip: usize,
    base: usize,
    /// Where the returned value goes in the caller (or NO_REGISTER).
    d: Reg,
}

/// The error for an instruction that got a value of the wrong type. The
/// compiler never makes such code; it can only come from a hand-written .gxb.
#[cold]
#[inline(never)]
fn type_error(program: &Program, function: usize, op: &str, operands: &[(Reg, &Value)]) -> String {
    let f = &program.functions[function];
    for (register, value) in operands {
        if let Value::Undefined = value {
            let r = *register as usize;
            return match f.names.get(r) {
                Some(name) if function == program.main && r < program.globals => {
                    format!("Undefined global variable '{}'", name)
                }
                Some(name) => format!("Undefined local variable '{}'", name),
                None => format!("Register {} in '{}' is used before it is set", r, f.name),
            };
        }
    }
    let types: Vec<&str> = operands.iter().map(|(_, v)| v.type_name()).collect();
    format!("Operator '{}' cannot be applied to {}", op, types.join(" and "))
}

/// `s += t` for strings: in place when nothing else shares `s`.
fn append(s: &mut Rc<String>, t: &str) {
    match Rc::get_mut(s) {
        Some(s) => s.push_str(t),
        None => {
            let mut new = String::with_capacity(2 * (s.len() + t.len()));
            new.push_str(s);
            new.push_str(t);
            *s = Rc::new(new);
        }
    }
}

fn float_mod(x: f64, y: f64) -> f64 {
    // Float % takes the sign of the right side, like Python.
    let mut r = x % y;
    if r != 0.0 && (r < 0.0) != (y < 0.0) {
        r += y;
    } else if r == 0.0 {
        r = 0.0f64.copysign(y);
    }
    r
}

fn equal(a: &Value, b: &Value) -> bool {
    let number = |v: &Value| match v {
        Value::Int(i) => Some(*i as f64),
        Value::Float(f) => Some(*f),
        Value::Bool(b) => Some(*b as i64 as f64),
        _ => None,
    };
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => x == y,
        (Value::Str(x), Value::Str(y)) => x == y,
        (Value::Bool(x), Value::Bool(y)) => x == y,
        (Value::Null, Value::Null) => true,
        _ => match (number(a), number(b)) {
            (Some(x), Some(y)) => x == y,
            _ => false,
        },
    }
}

/// Runs the program. With `TRUSTED`, `verify::is_well_typed` has proven that
/// every typed instruction gets the right type, so the type checks are left out.
#[inline(never)]
fn execute<const TRUSTED: bool>(program: &Program, out: &mut dyn Write) -> Result<(), String> {
    let main = &program.functions[program.main];
    // All registers of all running functions, one window per call.
    // `<main>` starts at 0, so the globals are registers 0, 1, 2, ...
    let mut registers: Vec<Value> = vec![Value::Undefined; main.registers.max(1024)];
    let mut frames: Vec<Frame> = Vec::with_capacity(MAX_FRAMES);

    // The running function's state lives in local variables (fast).
    let mut function = program.main;
    let mut code: &[Instr] = &main.code;
    let mut ip = 0usize;
    let mut base = 0usize;
    // `r` points at the running function's first register.
    // `bottom` points at register 0 of <main>: the globals.
    let mut bottom: *mut Value = registers.as_mut_ptr();
    let mut r: *mut Value = bottom;

    // SAFETY of the register macros: `load` checked that every register
    // number in the function's code is below `Function::registers`, and a
    // call always makes `registers` long enough for `base + registers` (see
    // `Instr::Call`), so `r.add(i)` stays inside the vector. `r` is set again
    // whenever the vector may move (it only grows in `Instr::Call`). No
    // reference made from `r` is kept across a write.
    macro_rules! reg {
        ($i:expr) => {
            unsafe { &*r.add($i as usize) }
        };
    }
    macro_rules! set {
        ($i:expr, $v:expr) => {{
            let v = $v;
            unsafe { *r.add($i as usize) = v }
        }};
    }
    // SAFETY: in a TRUSTED run, `verify::is_well_typed` proved that a typed
    // instruction never gets a value of the wrong type, so this arm is never
    // reached and the compiler may drop the check.
    macro_rules! wrong_type {
        () => {
            if TRUSTED {
                unsafe { std::hint::unreachable_unchecked() }
            }
        };
    }
    macro_rules! int {
        ($op:expr, $i:expr) => {
            match *reg!($i) {
                Value::Int(x) => x,
                ref v => {
                    wrong_type!();
                    return Err(type_error(program, function, $op, &[($i, v)]));
                }
            }
        };
    }
    macro_rules! ints {
        ($op:expr, $a:expr, $b:expr) => {
            match (reg!($a), reg!($b)) {
                (Value::Int(x), Value::Int(y)) => (*x, *y),
                (x, y) => {
                    wrong_type!();
                    return Err(type_error(program, function, $op, &[($a, x), ($b, y)]));
                }
            }
        };
    }
    macro_rules! float {
        ($op:expr, $i:expr) => {
            match *reg!($i) {
                Value::Float(x) => x,
                ref v => {
                    wrong_type!();
                    return Err(type_error(program, function, $op, &[($i, v)]));
                }
            }
        };
    }
    macro_rules! floats {
        ($op:expr, $a:expr, $b:expr) => {
            match (reg!($a), reg!($b)) {
                (Value::Float(x), Value::Float(y)) => (*x, *y),
                (x, y) => {
                    wrong_type!();
                    return Err(type_error(program, function, $op, &[($a, x), ($b, y)]));
                }
            }
        };
    }
    macro_rules! checked {
        ($e:expr) => {
            match $e {
                Some(v) => Value::Int(v),
                None => return Err(overflow()),
            }
        };
    }
    macro_rules! checked_int {
        ($e:expr) => {
            match $e {
                Some(v) => v,
                None => return Err(overflow()),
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
        // SAFETY: `load` checked that every jump target is at most the code
        // length, and every function ends with an extra `Fail` at that index,
        // so `ip` never goes past the end: the `Fail` stops the program.
        let instr = unsafe { *code.get_unchecked(ip) };
        ip += 1;

        match instr {
            Instr::Move { d, s } => {
                let v = reg!(s).clone();
                set!(d, v);
            }
            Instr::LoadInt { d, k } => set!(d, Value::Int(k)),
            Instr::LoadFloat { d, k } => set!(d, Value::Float(k)),
            Instr::LoadBool { d, k } => set!(d, Value::Bool(k)),
            Instr::LoadStr { d, k } => set!(d, Value::Str(program.strings[k as usize].clone())),
            Instr::LoadNull { d } => set!(d, Value::Null),
            Instr::GetGlobal { d, g } => {
                // Globals are the first registers of <main>, at the bottom.
                // SAFETY: `load` checked g < number of globals <= registers of <main>.
                let v = unsafe { (*bottom.add(g as usize)).clone() };
                if let Value::Undefined = v {
                    return Err(format!("Undefined global variable '{}'", main.names[g as usize]));
                }
                set!(d, v);
            }
            Instr::SetGlobal { g, s } => {
                let v = reg!(s).clone();
                // SAFETY: as for `GetGlobal`.
                unsafe { *bottom.add(g as usize) = v }
            }

            Instr::AddInt { d, a, b } => {
                let (x, y) = ints!("ADD_INT", a, b);
                set!(d, checked!(x.checked_add(y)));
            }
            Instr::SubInt { d, a, b } => {
                let (x, y) = ints!("SUB_INT", a, b);
                set!(d, checked!(x.checked_sub(y)));
            }
            Instr::MulInt { d, a, b } => {
                let (x, y) = ints!("MUL_INT", a, b);
                set!(d, checked!(x.checked_mul(y)));
            }
            Instr::DivInt { d, a, b } => {
                let (x, y) = ints!("DIV_INT", a, b);
                if y == 0 {
                    return Err("Division by zero".into());
                }
                // Rust's / rounds toward zero, like Gexo. MIN / -1 overflows.
                set!(d, checked!(x.checked_div(y)));
            }
            Instr::ModInt { d, a, b } => {
                let (x, y) = ints!("MOD_INT", a, b);
                if y == 0 {
                    return Err("Division by zero".into());
                }
                // The sign follows the left side. MIN % -1 is 0.
                set!(d, Value::Int(x.wrapping_rem(y)));
            }
            Instr::AddIntK { d, a, k } => {
                let x = int!("ADD_INT_K", a);
                set!(d, checked!(x.checked_add(k)));
            }
            Instr::SubIntK { d, a, k } => {
                let x = int!("SUB_INT_K", a);
                set!(d, checked!(x.checked_sub(k)));
            }
            Instr::MulIntK { d, a, k } => {
                let x = int!("MUL_INT_K", a);
                set!(d, checked!(x.checked_mul(k)));
            }
            Instr::DivIntK { d, a, k } => {
                let x = int!("DIV_INT_K", a);
                set!(d, checked!(x.checked_div(k)));
            }
            Instr::ModIntK { d, a, k } => {
                let x = int!("MOD_INT_K", a);
                set!(d, Value::Int(x.wrapping_rem(k)));
            }

            Instr::AddFloat { d, a, b } => {
                let (x, y) = floats!("ADD_FLOAT", a, b);
                set!(d, Value::Float(x + y));
            }
            Instr::SubFloat { d, a, b } => {
                let (x, y) = floats!("SUB_FLOAT", a, b);
                set!(d, Value::Float(x - y));
            }
            Instr::MulFloat { d, a, b } => {
                let (x, y) = floats!("MUL_FLOAT", a, b);
                set!(d, Value::Float(x * y));
            }
            Instr::DivFloat { d, a, b } => {
                let (x, y) = floats!("DIV_FLOAT", a, b);
                if y == 0.0 {
                    return Err("Division by zero".into());
                }
                set!(d, Value::Float(x / y));
            }
            Instr::ModFloat { d, a, b } => {
                let (x, y) = floats!("MOD_FLOAT", a, b);
                if y == 0.0 {
                    return Err("Division by zero".into());
                }
                set!(d, Value::Float(float_mod(x, y)));
            }
            Instr::AddFloatK { d, a, k } => {
                let x = float!("ADD_FLOAT_K", a);
                set!(d, Value::Float(x + k));
            }
            Instr::SubFloatK { d, a, k } => {
                let x = float!("SUB_FLOAT_K", a);
                set!(d, Value::Float(x - k));
            }
            Instr::MulFloatK { d, a, k } => {
                let x = float!("MUL_FLOAT_K", a);
                set!(d, Value::Float(x * k));
            }
            Instr::DivFloatK { d, a, k } => {
                let x = float!("DIV_FLOAT_K", a);
                set!(d, Value::Float(x / k));
            }
            Instr::RSubFloatK { d, a, k } => {
                let x = float!("RSUB_FLOAT_K", a);
                set!(d, Value::Float(k - x));
            }
            Instr::RDivFloatK { d, a, k } => {
                let x = float!("RDIV_FLOAT_K", a);
                if x == 0.0 {
                    return Err("Division by zero".into());
                }
                set!(d, Value::Float(k / x));
            }
            Instr::IntToFloat { d, s } => {
                let x = int!("INT_TO_FLOAT", s);
                set!(d, Value::Float(x as f64));
            }

            Instr::Concat { d, a, b } => {
                let (x, y) = match (reg!(a), reg!(b)) {
                    (Value::Str(x), Value::Str(y)) => (x, y),
                    (x, y) => {
                        wrong_type!();
                        return Err(type_error(program, function, "CONCAT", &[(a, x), (b, y)]));
                    }
                };
                if d == a && d != b {
                    // `s = s + t`: grow `s` in place if nothing else shares it.
                    let y = y.clone();
                    // SAFETY: as for `set!`; no other reference is alive here.
                    if let Value::Str(x) = unsafe { &mut *r.add(d as usize) } {
                        append(x, &y);
                    }
                } else {
                    let mut s = String::with_capacity(x.len() + y.len());
                    s.push_str(x);
                    s.push_str(y);
                    set!(d, Value::Str(Rc::new(s)));
                }
            }
            Instr::ConcatK { d, a, k } => {
                let y = &program.strings[k as usize];
                let x = match reg!(a) {
                    Value::Str(x) => x,
                    x => {
                        wrong_type!();
                        return Err(type_error(program, function, "CONCAT_K", &[(a, x)]));
                    }
                };
                if d == a {
                    // SAFETY: as for `set!`; `x` is not used after this.
                    if let Value::Str(x) = unsafe { &mut *r.add(d as usize) } {
                        append(x, y);
                    }
                } else {
                    let mut s = String::with_capacity(x.len() + y.len());
                    s.push_str(x);
                    s.push_str(y);
                    set!(d, Value::Str(Rc::new(s)));
                }
            }
            Instr::NegInt { d, s } => {
                let x = int!("NEG_INT", s);
                set!(d, checked!(x.checked_neg()));
            }
            Instr::NegFloat { d, s } => {
                let x = float!("NEG_FLOAT", s);
                set!(d, Value::Float(-x));
            }
            Instr::Not { d, s } => {
                let v = !reg!(s).truthy();
                set!(d, Value::Bool(v));
            }

            Instr::LtInt { d, a, b } => {
                let (x, y) = ints!("LT_INT", a, b);
                set!(d, Value::Bool(x < y));
            }
            Instr::LeInt { d, a, b } => {
                let (x, y) = ints!("LE_INT", a, b);
                set!(d, Value::Bool(x <= y));
            }
            Instr::EqInt { d, a, b } => {
                let (x, y) = ints!("EQ_INT", a, b);
                set!(d, Value::Bool(x == y));
            }
            Instr::NeInt { d, a, b } => {
                let (x, y) = ints!("NE_INT", a, b);
                set!(d, Value::Bool(x != y));
            }
            Instr::LtFloat { d, a, b } => {
                let (x, y) = floats!("LT_FLOAT", a, b);
                set!(d, Value::Bool(x < y));
            }
            Instr::LeFloat { d, a, b } => {
                let (x, y) = floats!("LE_FLOAT", a, b);
                set!(d, Value::Bool(x <= y));
            }
            Instr::EqFloat { d, a, b } => {
                let (x, y) = floats!("EQ_FLOAT", a, b);
                set!(d, Value::Bool(x == y));
            }
            Instr::NeFloat { d, a, b } => {
                let (x, y) = floats!("NE_FLOAT", a, b);
                set!(d, Value::Bool(x != y));
            }
            Instr::Eq { d, a, b } => {
                let v = equal(reg!(a), reg!(b));
                set!(d, Value::Bool(v));
            }
            Instr::Ne { d, a, b } => {
                let v = !equal(reg!(a), reg!(b));
                set!(d, Value::Bool(v));
            }

            Instr::Jump { t } => ip = t as usize,
            Instr::JumpIfTrue { a, t } => {
                let yes = match *reg!(a) {
                    Value::Bool(b) => b,
                    ref v => v.truthy(),
                };
                if yes {
                    ip = t as usize;
                }
            }
            Instr::JumpIfFalse { a, t } => {
                let yes = match *reg!(a) {
                    Value::Bool(b) => b,
                    ref v => v.truthy(),
                };
                if !yes {
                    ip = t as usize;
                }
            }
            Instr::JumpIfLtInt { a, b, t } => {
                let (x, y) = ints!("JUMP_IF_LT_INT", a, b);
                if x < y {
                    ip = t as usize;
                }
            }
            Instr::JumpIfLeInt { a, b, t } => {
                let (x, y) = ints!("JUMP_IF_LE_INT", a, b);
                if x <= y {
                    ip = t as usize;
                }
            }
            Instr::JumpIfEqInt { a, b, t } => {
                let (x, y) = ints!("JUMP_IF_EQ_INT", a, b);
                if x == y {
                    ip = t as usize;
                }
            }
            Instr::JumpIfNeInt { a, b, t } => {
                let (x, y) = ints!("JUMP_IF_NE_INT", a, b);
                if x != y {
                    ip = t as usize;
                }
            }
            Instr::JumpIfLtIntK { a, k, t } => {
                if int!("JUMP_IF_LT_INT_K", a) < k {
                    ip = t as usize;
                }
            }
            Instr::JumpIfLeIntK { a, k, t } => {
                if int!("JUMP_IF_LE_INT_K", a) <= k {
                    ip = t as usize;
                }
            }
            Instr::JumpIfGtIntK { a, k, t } => {
                if int!("JUMP_IF_GT_INT_K", a) > k {
                    ip = t as usize;
                }
            }
            Instr::JumpIfGeIntK { a, k, t } => {
                if int!("JUMP_IF_GE_INT_K", a) >= k {
                    ip = t as usize;
                }
            }
            Instr::JumpIfEqIntK { a, k, t } => {
                if int!("JUMP_IF_EQ_INT_K", a) == k {
                    ip = t as usize;
                }
            }
            Instr::JumpIfNeIntK { a, k, t } => {
                if int!("JUMP_IF_NE_INT_K", a) != k {
                    ip = t as usize;
                }
            }
            Instr::IncJumpIfLtIntK { a, k, t } => {
                let x = checked_int!(int!("INC_JUMP_IF_LT_INT_K", a).checked_add(1));
                set!(a, Value::Int(x));
                if x < k {
                    ip = t as usize;
                }
            }
            Instr::IncJumpIfLeIntK { a, k, t } => {
                let x = checked_int!(int!("INC_JUMP_IF_LE_INT_K", a).checked_add(1));
                set!(a, Value::Int(x));
                if x <= k {
                    ip = t as usize;
                }
            }
            Instr::DecJumpIfGtIntK { a, k, t } => {
                let x = checked_int!(int!("DEC_JUMP_IF_GT_INT_K", a).checked_sub(1));
                set!(a, Value::Int(x));
                if x > k {
                    ip = t as usize;
                }
            }
            Instr::DecJumpIfGeIntK { a, k, t } => {
                let x = checked_int!(int!("DEC_JUMP_IF_GE_INT_K", a).checked_sub(1));
                set!(a, Value::Int(x));
                if x >= k {
                    ip = t as usize;
                }
            }
            Instr::IncJumpIfLtInt { a, b, t } => {
                let (x, y) = ints!("INC_JUMP_IF_LT_INT", a, b);
                let x = checked_int!(x.checked_add(1));
                set!(a, Value::Int(x));
                if x < y {
                    ip = t as usize;
                }
            }
            Instr::IncJumpIfLeInt { a, b, t } => {
                let (x, y) = ints!("INC_JUMP_IF_LE_INT", a, b);
                let x = checked_int!(x.checked_add(1));
                set!(a, Value::Int(x));
                if x <= y {
                    ip = t as usize;
                }
            }
            Instr::DecJumpIfGtInt { a, b, t } => {
                let (x, y) = ints!("DEC_JUMP_IF_GT_INT", a, b);
                let x = checked_int!(x.checked_sub(1));
                set!(a, Value::Int(x));
                if x > y {
                    ip = t as usize;
                }
            }
            Instr::DecJumpIfGeInt { a, b, t } => {
                let (x, y) = ints!("DEC_JUMP_IF_GE_INT", a, b);
                let x = checked_int!(x.checked_sub(1));
                set!(a, Value::Int(x));
                if x >= y {
                    ip = t as usize;
                }
            }

            Instr::Call { function: callee_index, first, d } => {
                if frames.len() + 1 >= MAX_FRAMES {
                    return Err("Maximum call depth exceeded".into());
                }
                let callee = &program.functions[callee_index as usize];
                let new_base = base + first as usize;
                let top = new_base + callee.registers;
                if top > registers.len() {
                    registers.resize(top.max(2 * registers.len()), Value::Undefined);
                    bottom = registers.as_mut_ptr();
                }
                frames.push(Frame { code, function, ip, base, d });
                function = callee_index as usize;
                code = &callee.code;
                ip = 0;
                base = new_base;
                // SAFETY: `top <= registers.len()`, so the whole window of
                // the called function is inside the vector.
                r = unsafe { bottom.add(base) };
                // Registers after the parameters start out unset. The type
                // checker in verify.rs relies on this.
                for i in callee.params..callee.registers {
                    set!(i, Value::Undefined);
                }
            }
            Instr::Return { s } => {
                // The frame ends, so its register can give up the value.
                // SAFETY: as for `set!`.
                let v = unsafe { std::ptr::replace(r.add(s as usize), Value::Undefined) };
                let Some(caller) = frames.pop() else {
                    return Ok(()); // returned from <main>
                };
                function = caller.function;
                code = caller.code;
                ip = caller.ip;
                base = caller.base;
                r = unsafe { bottom.add(base) };
                if caller.d != NO_REGISTER {
                    set!(caller.d, v);
                }
            }
            Instr::ReturnVoid => {
                let Some(caller) = frames.pop() else {
                    return Ok(());
                };
                function = caller.function;
                code = caller.code;
                ip = caller.ip;
                base = caller.base;
                r = unsafe { bottom.add(base) };
                if caller.d != NO_REGISTER {
                    set!(caller.d, Value::Null);
                }
            }

            Instr::Print { s } => write_out!("{}", reg!(s)),
            Instr::Println { s } => write_out!("{}\n", reg!(s)),
            Instr::PrintlnEmpty => write_out!("\n"),
            Instr::Halt => return Ok(()),
            Instr::Fail { m } => return Err(program.messages[m as usize].clone()),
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

    let result = if verify::is_well_typed(&program) {
        execute::<true>(&program, &mut *out)
    } else {
        execute::<false>(&program, &mut *out)
    };
    let _ = out.flush();
    drop(out);
    if let Err(e) = result {
        println!("Runtime error: {}", e);
        process::exit(1);
    }
}
