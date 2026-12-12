//! The GVM as a library: loads `.gxb` bytecode and runs it.
//!
//! The `gvm` program (`main.rs`) is a thin command-line wrapper around this.
//! A browser playground can use [`run_bytecode`]: it runs a program with the
//! interpreter (no JIT, no files, no process exit) and gives back a runtime
//! error with its place in the source. Built with `--no-default-features`
//! the library compiles for `wasm32-unknown-unknown`.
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
//!   call. So the main loops can skip those checks (see the `unsafe` notes).
//! * `verify.rs` works out the type of every register at every instruction.
//!   When that succeeds (always for compiler output), `fast.rs` runs the
//!   program with untagged 8-byte registers and no type checks. Otherwise
//!   `execute_checked` below runs it with tagged values, checking each type.
//! * Calls copy nothing: the caller computes the arguments right where the
//!   called function's parameters will be.
//!
//! Faster still, with the feature `native` (on by default): a program the
//! fast loop can run is compiled to machine code with Cranelift (the JIT,
//! `src/native/`), or written as a standalone executable.

use std::fmt;
use std::io::Write;
use std::rc::Rc;

use serde_json::Value as Json;

pub mod builtins;
pub mod errors;
pub mod fast;
pub mod ffi_py;
pub mod ffi_c;
pub mod heap;
#[cfg(feature = "native")]
pub mod native;
#[cfg(test)]
mod tests;
pub mod verify;

pub use errors::{RunError, RuntimeErrorInfo, Site, StackFrame};
use errors::{CALL_DEPTH, DIV_ZERO, INVALID_CHAR};

const BYTECODE_FORMAT: &str = "gxb";
pub const BYTECODE_VERSION: i64 = 7;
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
    /// An array: its handle in the heap (`heap.rs`).
    Arr(u32),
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
            Value::Arr(_) => true,
            Value::Null | Value::Undefined => false,
        }
    }

    fn type_name(&self) -> &'static str {
        match self {
            Value::Int(_) => "int",
            Value::Float(_) => "float",
            Value::Bool(_) => "bool",
            Value::Str(_) => "string",
            Value::Arr(_) => "array",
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
            // Printed with the heap by the checked loop; never shown here.
            Value::Arr(h) => write!(f, "<array {}>", h),
            Value::Null | Value::Undefined => f.write_str("None"),
        }
    }
}

/// Prints a float like Python's `repr`: always with a decimal point (`3.0`,
/// `0.1`), and with an exponent only for very big or small numbers
/// (`1e+16`, `1.5e-05`). The same code (in the runtime crate) prints floats
/// in compiled code, so the JIT and the interpreters always agree.
fn format_float(x: f64) -> String {
    let mut buf = [0u8; 64];
    let n = gexo_rt::format_float_to(x, &mut buf);
    String::from_utf8_lossy(&buf[..n]).into_owned()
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
    /// `d = s` as a char: fails unless `s` is a Unicode scalar value. A char
    /// is an int (its code point) in a register.
    IntToChar { d: Reg, s: Reg },
    /// `d` = the one-character string of the char (code point) in `s`.
    CharToString { d: Reg, s: Reg },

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
    /// A standard library function the GVM provides (`builtins::BUILTINS[b]`),
    /// with its arguments in `first ..`; `d` is NO_REGISTER for none.
    Builtin { b: u16, first: Reg, d: Reg },
    /// A C function (`ffi_c.rs`, `Program::c_functions[c]`), with its
    /// arguments in `first ..`; `d` is NO_REGISTER for none.
    CCall { c: u16, first: Reg, d: Reg },
    Return { s: Reg },
    ReturnVoid,

    Print { s: Reg },
    Println { s: Reg },
    PrintlnEmpty,
    Halt,
    /// Arrays (`heap.rs`). `kind` is an element kind (`gexo_rt::ARR_*`).
    /// `d = new kind[n]`; for `ARR_ARR` each element is a new empty array
    /// of kind `inner`.
    ArrNew { d: Reg, n: Reg, kind: u8, inner: u8 },
    /// `d = [first, first + 1, ..., first + count - 1]`
    ArrLit { d: Reg, first: Reg, count: u16, kind: u8 },
    /// `d = a[i]`, `a` an array of `kind` (`ARR_GET_INT` etc.).
    ArrGet { d: Reg, a: Reg, i: Reg, kind: u8 },
    /// `a[i] = s`
    ArrSet { a: Reg, i: Reg, s: Reg },
    ArrLen { d: Reg, a: Reg },
    ArrPush { a: Reg, s: Reg },
    /// `d = a.pop()`, `a` an array of `kind`.
    ArrPop { d: Reg, a: Reg, kind: u8 },
    /// Objects (`heap.rs`). `class` indexes `Program::classes`; `kind` is
    /// the field's element kind (`ARR_INT` ... `ARR_STR`, `ARR_ARR` for an
    /// object or an array), known from the class when the file is loaded.
    ObjNew { d: Reg, class: u32 },
    ObjNull { d: Reg },
    /// `d = o.field`
    ObjGet { d: Reg, o: Reg, class: u32, field: u16, kind: u8 },
    /// `o.field = s`
    ObjSet { o: Reg, s: Reg, class: u32, field: u16, kind: u8 },
    /// Fails with "null object" unless `o` is an object of `class`.
    ObjCheck { o: Reg, class: u32 },
    /// A Python instruction (`PY_*`): `Program::py[info]` says which, the
    /// registers it reads and its result type; `d` gets the result
    /// (NO_REGISTER: none).
    Py { d: Reg, info: u32 },

    /// A broken instruction, or one that always fails. It only fails if the
    /// program reaches it. `m` indexes `Program::messages`.
    Fail { m: u32 },
}

const _: () = assert!(std::mem::size_of::<Instr>() == 16);

pub struct Function {
    name: Rc<str>,
    params: usize,
    /// Number of registers; every register in `code` is below this.
    registers: usize,
    /// Names of the first registers (parameters and local variables).
    names: Vec<Rc<str>>,
    /// Always ends with a `Fail`, so running off the end is caught.
    code: Vec<Instr>,
    /// Where instructions that can fail come from in the source, sorted by
    /// instruction index (the bytecode's line table).
    lines: Vec<(u32, Site)>,
}

impl Function {
    /// The source site of instruction `ip`, if the line table has one.
    pub fn site(&self, ip: usize) -> Option<&Site> {
        let i = self.lines.binary_search_by_key(&(ip as u32), |(pc, _)| *pc).ok()?;
        Some(&self.lines[i].1)
    }
}

/// One class of the program: its fields in order (`"classes"` in the
/// bytecode).
pub struct ClassInfo {
    pub name: Rc<str>,
    pub fields: Vec<FieldInfo>,
}

pub struct FieldInfo {
    pub name: Rc<str>,
    /// `ARR_INT` ... `ARR_STR`, or `ARR_ARR` for an object or an array.
    pub kind: u8,
    /// The field's type is `char` (or `char[]`, ...): print as characters.
    pub chars: bool,
}

/// A loaded program, ready to run.
pub struct Program {
    functions: Vec<Function>,
    classes: Rc<Vec<ClassInfo>>,
    main: usize,
    /// The first `globals` registers of `<main>` are the global variables.
    globals: usize,
    strings: Vec<Rc<String>>,
    messages: Vec<String>,
    /// The source file the bytecode was built from (`"source"`), if known.
    source: Option<String>,
    /// Site ids (used by compiled code): instruction `ip` of function `f`
    /// is `site_base[f] + ip`.
    site_base: Vec<u32>,
    /// The Python instructions (`Instr::Py`), see ffi_py.rs.
    pub py: Vec<ffi_py::PyInfo>,
    /// The Python the compiler used (the bytecode's `"python"`), in the
    /// layout the runtime reads (`gexo_rt` pyffi.rs `Config`).
    pub python: Option<Vec<u8>>,
    /// The C functions the program calls (`"c_functions"`).
    pub c_functions: Vec<ffi_c::CFunc>,
}

impl Program {
    /// The program-wide id of instruction `ip` of function `function`.
    pub fn site_id(&self, function: usize, ip: usize) -> u32 {
        self.site_base[function] + ip as u32
    }

    /// The function and instruction of a site id.
    pub fn site_of_id(&self, id: u32) -> Option<(u32, u32)> {
        let f = self.site_base.partition_point(|&base| base <= id).checked_sub(1)?;
        let ip = id - self.site_base[f];
        ((ip as usize) < self.functions[f].code.len()).then_some((f as u32, ip))
    }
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
    errors::OVERFLOW.into()
}

/// Turns the JSON instructions of one function into `Instr`s, checking every
/// register, jump target and call. Anything wrong becomes a `Fail`.
struct Loader<'a> {
    function_names: &'a [String],
    classes: &'a [ClassInfo],
    function_params: &'a [usize],
    global_names: &'a [Rc<str>],
    c_functions: &'a [ffi_c::CFunc],
    strings: Vec<Rc<String>>,
    messages: Vec<String>,
    py: Vec<ffi_py::PyInfo>,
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
            "DIV_INT_K" | "MOD_INT_K" if int(2) == Ok(0) => return Err(DIV_ZERO.into()),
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
            "DIV_FLOAT_K" if float(2) == Ok(0.0) => return Err(DIV_ZERO.into()),
            "DIV_FLOAT_K" => float_k!(DivFloatK),
            "RSUB_FLOAT_K" => float_k!(RSubFloatK),
            "RDIV_FLOAT_K" => float_k!(RDivFloatK),
            "INT_TO_FLOAT" => two!(IntToFloat),
            "INT_TO_CHAR" => two!(IntToChar),
            "CHAR_TO_STRING" => two!(CharToString),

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
                if first >= NO_REGISTER as u64 || first as usize + params > registers {
                    return Err(format!("Invalid CALL argument: {}", arg));
                }
                let d = if list[3].is_null() { NO_REGISTER } else { reg(3)? };
                Instr::Call { function: function as u32, first: first as Reg, d }
            }
            "BUILTIN" => {
                arity(4)?;
                let invalid = || format!("Invalid BUILTIN argument: {}", arg);
                let name = list[0].as_str().ok_or_else(invalid)?;
                let first = list[1].as_u64().ok_or_else(invalid)?;
                let argc = list[2].as_u64().ok_or_else(invalid)?;
                let Some(b) = builtins::find(name) else {
                    return Err(format!("Unknown builtin '{}'", name));
                };
                let entry = &builtins::BUILTINS[b as usize];
                if argc as usize != entry.params.len() {
                    return Err(format!(
                        "Builtin '{}' expected {} argument(s), got {}",
                        name,
                        entry.params.len(),
                        argc
                    ));
                }
                if first >= NO_REGISTER as u64 || first as usize + entry.params.len() > registers {
                    return Err(invalid());
                }
                let d = if list[3].is_null() { NO_REGISTER } else { reg(3)? };
                if d != NO_REGISTER && entry.result == builtins::Ty::Void {
                    return Err(format!("Builtin '{}' returns nothing", name));
                }
                Instr::Builtin { b, first: first as Reg, d }
            }
            "C_CALL" => {
                arity(4)?;
                let invalid = || format!("Invalid C_CALL argument: {}", arg);
                let name = list[0].as_str().ok_or_else(invalid)?;
                let first = list[1].as_u64().ok_or_else(invalid)?;
                let argc = list[2].as_u64().ok_or_else(invalid)?;
                let Some(c) = ffi_c::find(self.c_functions, name) else {
                    return Err(format!("Unknown C function '{}'", name));
                };
                let entry = &self.c_functions[c as usize];
                if argc as usize != entry.params.len() {
                    return Err(format!(
                        "C function '{}' expected {} argument(s), got {}",
                        name,
                        entry.params.len(),
                        argc
                    ));
                }
                if first >= NO_REGISTER as u64 || first as usize + entry.params.len() > registers {
                    return Err(invalid());
                }
                let d = if list[3].is_null() { NO_REGISTER } else { reg(3)? };
                if d != NO_REGISTER && entry.result == gexo_rt::cffi::CType::Void {
                    return Err(format!("C function '{}' returns nothing", name));
                }
                Instr::CCall { c, first: first as Reg, d }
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
            "ARR_NEW" | "ARR_LIT" | "ARR_GET_INT" | "ARR_GET_FLOAT" | "ARR_GET_BOOL" | "ARR_GET_STR"
            | "ARR_GET_ARR" | "ARR_SET" | "ARR_LEN" | "ARR_PUSH" | "ARR_POP_INT" | "ARR_POP_FLOAT"
            | "ARR_POP_BOOL" | "ARR_POP_STR" | "ARR_POP_ARR" => {
                array_instruction(op, list, &reg, registers, self.classes).ok_or_else(bad)?
            }
            "OBJ_NEW" | "OBJ_NULL" | "OBJ_GET_INT" | "OBJ_GET_FLOAT" | "OBJ_GET_BOOL" | "OBJ_GET_STR"
            | "OBJ_GET_REF" | "OBJ_SET" | "OBJ_CHECK" => object_instruction(op, list, &reg, self.classes).ok_or_else(bad)?,
            _ if op.starts_with("PY_") => {
                let (d, info) = py_instruction(op, list, &reg_of).ok_or_else(bad)?;
                self.py.push(info);
                Instr::Py { d, info: (self.py.len() - 1) as u32 }
            }
            other => return Err(format!("Unknown instruction: {}", other)),
        })
    }
}

/// The element kind of an array of `name` (`"int"`, `"string"`, `"int[]"`,
/// a class `"Point"`: its elements are references, like arrays').
fn array_kind(name: &str, classes: &[ClassInfo]) -> Option<u8> {
    use gexo_rt::*;
    Some(match name {
        "int" => ARR_INT,
        "float" => ARR_FLOAT,
        "bool" => ARR_BOOL,
        "string" => ARR_STR,
        // A Python value is a reference (`null` is None), like an object.
        "py" => ARR_ARR,
        n if n.len() > 2 && n.ends_with("[]") && array_kind(&n[..n.len() - 2], classes).is_some() => ARR_ARR,
        n if class_index(classes, n).is_some() => ARR_ARR,
        _ => return None,
    })
}

fn class_index(classes: &[ClassInfo], name: &str) -> Option<u32> {
    classes.iter().position(|c| &*c.name == name).map(|i| i as u32)
}

/// Decodes an object instruction (`None`: malformed). A field must exist
/// and an `OBJ_GET_<kind>` must name the field's kind.
fn object_instruction(op: &str, list: &[Json], reg: &impl Fn(usize) -> Result<Reg, String>, classes: &[ClassInfo]) -> Option<Instr> {
    let r = |i: usize| reg(i).ok();
    let arity = |n: usize| (list.len() == n).then_some(());
    let class = |i: usize| class_index(classes, list.get(i)?.as_str()?);
    let field = |c: u32, i: usize| -> Option<(u16, u8)> {
        let f = list.get(i)?.as_u64()? as usize;
        Some((f as u16, classes[c as usize].fields.get(f)?.kind))
    };
    Some(match op {
        "OBJ_NEW" => {
            arity(2)?;
            Instr::ObjNew { d: r(0)?, class: class(1)? }
        }
        "OBJ_NULL" => {
            arity(1)?;
            Instr::ObjNull { d: r(0)? }
        }
        "OBJ_SET" => {
            // [o, "Class", field, s]
            arity(4)?;
            let c = class(1)?;
            let (field, kind) = field(c, 2)?;
            Instr::ObjSet { o: r(0)?, s: r(3)?, class: c, field, kind }
        }
        "OBJ_CHECK" => {
            arity(2)?;
            Instr::ObjCheck { o: r(0)?, class: class(1)? }
        }
        _ => {
            // OBJ_GET_<kind> [d, o, "Class", field]
            arity(4)?;
            let c = class(2)?;
            let (field, kind) = field(c, 3)?;
            let wanted = match &op[8..] {
                "INT" => gexo_rt::ARR_INT,
                "FLOAT" => gexo_rt::ARR_FLOAT,
                "BOOL" => gexo_rt::ARR_BOOL,
                "STR" => gexo_rt::ARR_STR,
                _ => gexo_rt::ARR_ARR,
            };
            if wanted != kind {
                return None;
            }
            Instr::ObjGet { d: r(0)?, o: r(1)?, class: c, field, kind }
        }
    })
}

/// Decodes a Python instruction (`None`: malformed): its result register
/// (NO_REGISTER for `null`) and what it does. See bytecode.md, "Python".
fn py_instruction(op: &str, list: &[Json], reg_of: &impl Fn(&Json) -> Result<Reg, String>) -> Option<(Reg, ffi_py::PyInfo)> {
    use gexo_rt::*;
    let r = |i: usize| reg_of(list.get(i)?).ok();
    let text = |i: usize| list.get(i)?.as_str();
    let ty = |v: &Json| ffi_py::type_code(v.as_str()?);
    // A result type: a Python value or a Gexo int, float, bool or string.
    let ret = |i: usize| -> Option<u8> {
        let t = ty(list.get(i)?)?;
        matches!(t, PY_T_INT | PY_T_FLOAT | PY_T_BOOL | PY_T_STR | PY_T_PY).then_some(t)
    };
    // `[register, "type"]`
    let typed = |v: &Json| -> Option<(Reg, u8)> {
        let pair = v.as_array().filter(|p| p.len() == 2)?;
        Some((reg_of(&pair[0]).ok()?, ty(&pair[1])?))
    };
    let typed_list = |i: usize| -> Option<Vec<(Reg, u8)>> { list.get(i)?.as_array()?.iter().map(typed).collect() };
    let arity = |n: usize| (list.len() == n).then_some(());
    let d = match list.first()? {
        Json::Null => NO_REGISTER,
        v => reg_of(v).ok()?,
    };
    let (code, args, ret, name): (u8, Vec<(Reg, u8)>, u8, &str) = match op {
        "PY_IMPORT" => {
            arity(2)?;
            (PY_IMPORT, Vec::new(), PY_T_PY, text(1)?)
        }
        "PY_GETATTR" => {
            arity(4)?;
            (PY_GETATTR, vec![(r(1)?, PY_T_PY)], ret(3)?, text(2)?)
        }
        "PY_CALL" => {
            arity(4)?;
            let mut args = vec![(r(1)?, PY_T_PY)];
            args.extend(typed_list(2)?);
            (PY_CALL, args, ret(3)?, "")
        }
        "PY_CALL_METHOD" => {
            arity(5)?;
            let mut args = vec![(r(1)?, PY_T_PY)];
            args.extend(typed_list(3)?);
            (PY_CALL_METHOD, args, ret(4)?, text(2)?)
        }
        "PY_GETITEM" => {
            arity(4)?;
            (PY_GETITEM, vec![(r(1)?, PY_T_PY), typed(list.get(2)?)?], ret(3)?, "")
        }
        "PY_FROM" => {
            arity(2)?;
            (PY_FROM, vec![typed(&list[1])?], PY_T_PY, "")
        }
        "PY_TO" => {
            arity(3)?;
            (PY_TO, vec![(r(1)?, PY_T_PY)], ret(2)?, "")
        }
        "PY_LIST" => {
            arity(2)?;
            (PY_LIST, vec![(r(1)?, PY_T_PY)], PY_T_PY, "")
        }
        "PY_LEN" => {
            arity(2)?;
            (PY_LEN, vec![(r(1)?, PY_T_PY)], PY_T_INT, "")
        }
        "PY_EQ" => {
            arity(3)?;
            (PY_EQ, vec![(r(1)?, PY_T_PY), (r(2)?, PY_T_PY)], PY_T_BOOL, "")
        }
        _ => return None,
    };
    if args.len() > 255 || ((code == PY_IMPORT || code == PY_GETATTR || code == PY_CALL_METHOD) && name.is_empty()) {
        return None;
    }
    let mut name = name.as_bytes().to_vec();
    if name.contains(&0) {
        return None;
    }
    if !name.is_empty() {
        name.push(0);
    }
    Some((d, ffi_py::PyInfo { op: code, args, ret, name, cache: std::cell::Cell::new(0) }))
}

/// Reads the bytecode's `"python"`: `{"lib": ..., "home": ..., "executable":
/// ..., "version": "3.13", "path": [...], "site": [...]}`, into the layout
/// the runtime reads (NUL-terminated strings, see pyffi.rs `Config`).
fn load_python(data: &Json) -> Result<Option<Vec<u8>>, String> {
    let Some(python) = data.get("python") else {
        return Ok(None);
    };
    let bad = || "Invalid python section".to_string();
    let mut blob = Vec::new();
    let mut put = |text: &str| -> Result<(), String> {
        if text.contains('\0') {
            return Err(bad());
        }
        blob.extend_from_slice(text.as_bytes());
        blob.push(0);
        Ok(())
    };
    for key in ["lib", "home", "executable", "version"] {
        put(python.get(key).and_then(Json::as_str).unwrap_or(""))?;
    }
    for key in ["path", "site"] {
        for entry in python.get(key).and_then(Json::as_array).map_or(&[][..], |a| a.as_slice()) {
            let text = entry.as_str().ok_or_else(bad)?;
            if !text.is_empty() {
                put(text)?;
            }
        }
        put("")?;
    }
    Ok(Some(blob))
}

/// Reads the `"classes"` table: `{"Point": {"fields": [["x", "int"], ...]}}`.
/// A field's type is a Gexo type: `int`, `char`, `float`, `bool`, `string`,
/// a class, or an array of any of these.
fn load_classes(data: &Json) -> Result<Vec<ClassInfo>, String> {
    let bad = || "Invalid class table".to_string();
    let Some(table) = data.get("classes") else {
        return Ok(Vec::new());
    };
    let table = table.as_object().ok_or_else(bad)?;
    let mut classes: Vec<ClassInfo> =
        table.keys().map(|name| ClassInfo { name: Rc::from(name.as_str()), fields: Vec::new() }).collect();
    for (i, body) in table.values().enumerate() {
        let mut fields = Vec::new();
        for field in body.get("fields").and_then(Json::as_array).ok_or_else(bad)? {
            let pair = field.as_array().filter(|p| p.len() == 2).ok_or_else(bad)?;
            let name = pair[0].as_str().ok_or_else(bad)?;
            let ty = pair[1].as_str().ok_or_else(bad)?;
            let base = ty.trim_end_matches("[]");
            let chars = base == "char";
            let base_kind = if chars { Some(gexo_rt::ARR_INT) } else { array_kind(base, &classes) };
            let Some(base_kind) = base_kind else {
                return Err(format!("Unknown type '{}' of the field '{}' of class '{}'", ty, name, classes[i].name));
            };
            let kind = if base.len() < ty.len() || class_index(&classes, base).is_some() { gexo_rt::ARR_ARR } else { base_kind };
            fields.push(FieldInfo { name: Rc::from(name), kind, chars });
        }
        classes[i].fields = fields;
    }
    Ok(classes)
}

/// Decodes an array instruction (`None`: malformed).
fn array_instruction(
    op: &str,
    list: &[Json],
    reg: &impl Fn(usize) -> Result<Reg, String>,
    registers: usize,
    classes: &[ClassInfo],
) -> Option<Instr> {
    let r = |i: usize| reg(i).ok();
    let arity = |n: usize| (list.len() == n).then_some(());
    let get_kind = |suffix: &str| -> u8 {
        use gexo_rt::*;
        match suffix {
            "INT" => ARR_INT,
            "FLOAT" => ARR_FLOAT,
            "BOOL" => ARR_BOOL,
            "STR" => ARR_STR,
            _ => ARR_ARR,
        }
    };
    Some(match op {
        "ARR_NEW" => {
            // [d, "type", n]
            arity(3)?;
            let name = list[1].as_str()?;
            let kind = array_kind(name, classes)?;
            let inner = if !name.ends_with("[]") && kind == gexo_rt::ARR_ARR {
                gexo_rt::ARR_NULL // objects: every element starts as null
            } else if kind == gexo_rt::ARR_ARR {
                array_kind(&name[..name.len() - 2], classes)?
            } else {
                0
            };
            Instr::ArrNew { d: r(0)?, n: r(2)?, kind, inner }
        }
        "ARR_LIT" => {
            // [d, "type", first, count]
            arity(4)?;
            let kind = array_kind(list[1].as_str()?, classes)?;
            let first = list[2].as_u64()?;
            let count = list[3].as_u64()?;
            if first + count > registers as u64 || count >= NO_REGISTER as u64 {
                return None;
            }
            Instr::ArrLit { d: r(0)?, first: first as Reg, count: count as u16, kind }
        }
        "ARR_SET" => {
            arity(3)?;
            Instr::ArrSet { a: r(0)?, i: r(1)?, s: r(2)? }
        }
        "ARR_LEN" => {
            arity(2)?;
            Instr::ArrLen { d: r(0)?, a: r(1)? }
        }
        "ARR_PUSH" => {
            arity(2)?;
            Instr::ArrPush { a: r(0)?, s: r(1)? }
        }
        _ if op.starts_with("ARR_GET_") => {
            arity(3)?;
            Instr::ArrGet { d: r(0)?, a: r(1)?, i: r(2)?, kind: get_kind(&op[8..]) }
        }
        _ => {
            arity(2)?;
            Instr::ArrPop { d: r(0)?, a: r(1)?, kind: get_kind(&op[8..]) }
        }
    })
}

/// Reads a function's line table: `[[pc, line, column, length, extra?], ...]`.
fn line_table(body: &Json, length: usize) -> Result<Vec<(u32, Site)>, String> {
    let bad = || "Invalid line table".to_string();
    let mut lines = Vec::new();
    let Some(entries) = body.get("lines") else {
        return Ok(lines);
    };
    let num = |v: Option<&Json>| v.and_then(Json::as_u64).filter(|&n| n <= u32::MAX as u64).map(|n| n as u32).ok_or_else(bad);
    for entry in entries.as_array().ok_or_else(bad)? {
        let e = entry.as_array().filter(|e| e.len() == 4 || e.len() == 5).ok_or_else(bad)?;
        let pc = num(e.first())?;
        let mut site = Site { line: num(e.get(1))?, col: num(e.get(2))?, len: num(e.get(3))?, ..Site::default() };
        if let Some(extra) = e.get(4) {
            if let Some(zero) = extra.get("zero") {
                let z = zero.as_array().filter(|z| z.len() == 4).ok_or_else(bad)?;
                let text = z[3].as_str().ok_or_else(bad)?.to_string();
                site.zero = Some((num(z.first())?, num(z.get(1))?, num(z.get(2))?, text));
            }
            if let Some(inlined) = extra.get("inlined") {
                for call in inlined.as_array().ok_or_else(bad)? {
                    let c = call.as_array().filter(|c| c.len() == 4 || c.len() == 5).ok_or_else(bad)?;
                    let name = c[0].as_str().ok_or_else(bad)?.to_string();
                    let file = match c.get(4) {
                        Some(f) => Some(f.as_str().ok_or_else(bad)?.to_string()),
                        None => None,
                    };
                    site.inlined.push((name, num(c.get(1))?, num(c.get(2))?, num(c.get(3))?, file));
                }
            }
            // Code from an imported module's file names it.
            if let Some(file) = extra.get("file") {
                site.file = Some(file.as_str().ok_or_else(bad)?.to_string());
            }
        }
        // An entry past the end describes nothing (a hand-edited file).
        if (pc as usize) < length {
            lines.push((pc, site));
        }
    }
    lines.sort_by_key(|(pc, _)| *pc);
    lines.dedup_by_key(|(pc, _)| *pc);
    Ok(lines)
}

/// Reads and checks a `.gxb` document. `file` is the name used in messages.
pub fn load(text: &str, file: &str) -> Result<Program, String> {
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
    let classes = Rc::new(load_classes(&data)?);
    let c_functions = ffi_c::load_table(&data)?;

    let mut loader = Loader {
        function_names: &names,
        classes: &classes[..],
        function_params: &params,
        global_names: &global_names,
        c_functions: &c_functions,
        strings: Vec::new(),
        messages: Vec::new(),
        py: Vec::new(),
    };
    let mut program_functions = Vec::with_capacity(names.len());
    let mut site_base = Vec::with_capacity(names.len());
    let mut sites: u64 = 0;
    for (i, name) in names.iter().enumerate() {
        let body = &functions[name.as_str()];
        let code_json = body.get("code").and_then(Json::as_array).ok_or_else(invalid)?;
        let code = loader.function(name, registers[i], code_json);
        let lines = line_table(body, code_json.len())?;
        site_base.push(sites as u32);
        sites += code.len() as u64;
        if sites >= u32::MAX as u64 {
            return Err(format!("Function '{}' is too long", name));
        }
        program_functions.push(Function {
            name: Rc::from(name.as_str()),
            params: params[i],
            registers: registers[i],
            names: std::mem::take(&mut register_names[i]),
            code,
            lines,
        });
    }
    let source = data.get("source").and_then(Json::as_str).map(str::to_string);
    let python = load_python(&data)?;

    Ok(Program {
        main,
        functions: program_functions,
        classes: classes.clone(),
        globals,
        strings: loader.strings,
        messages: loader.messages,
        source,
        site_base,
        py: loader.py,
        python,
        c_functions,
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

/// The char with code point `x`, if there is one (a Unicode scalar value:
/// 0 to 0x10FFFF, without the surrogates 0xD800 to 0xDFFF).
fn to_char(x: i64) -> Option<char> {
    u32::try_from(x).ok().and_then(char::from_u32)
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
        // Arrays are equal only if they are the same array.
        (Value::Arr(x), Value::Arr(y)) => x == y,
        (Value::Null, Value::Null) => true,
        _ => match (number(a), number(b)) {
            (Some(x), Some(y)) => x == y,
            _ => false,
        },
    }
}

/// The error for a failure at instruction `ip - 1` of `function` (`ip` has
/// already moved on), with the calls that are waiting below it.
#[cold]
#[inline(never)]
fn checked_error(message: String, function: usize, ip: usize, frames: &[Frame]) -> RunError {
    let mut at = vec![(function as u32, ip.saturating_sub(1) as u32)];
    at.extend(frames.iter().rev().map(|f| (f.function as u32, f.ip.saturating_sub(1) as u32)));
    RunError { message, frames: at }
}

/// Runs the program with every type checked at run time. Used for programs
/// that `verify` could not prove well typed (only hand-written .gxb files);
/// the others run with `fast::execute`.
#[inline(never)]
fn execute_checked(program: &Program, out: &mut dyn Write, heap: &mut heap::Heap) -> Result<(), RunError> {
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
    macro_rules! int {
        ($op:expr, $i:expr) => {
            match *reg!($i) {
                Value::Int(x) => x,
                ref v => {
                    fail!(type_error(program, function, $op, &[($i, v)]));
                }
            }
        };
    }
    macro_rules! ints {
        ($op:expr, $a:expr, $b:expr) => {
            match (reg!($a), reg!($b)) {
                (Value::Int(x), Value::Int(y)) => (*x, *y),
                (x, y) => {
                    fail!(type_error(program, function, $op, &[($a, x), ($b, y)]));
                }
            }
        };
    }
    macro_rules! float {
        ($op:expr, $i:expr) => {
            match *reg!($i) {
                Value::Float(x) => x,
                ref v => {
                    fail!(type_error(program, function, $op, &[($i, v)]));
                }
            }
        };
    }
    macro_rules! floats {
        ($op:expr, $a:expr, $b:expr) => {
            match (reg!($a), reg!($b)) {
                (Value::Float(x), Value::Float(y)) => (*x, *y),
                (x, y) => {
                    fail!(type_error(program, function, $op, &[($a, x), ($b, y)]));
                }
            }
        };
    }
    macro_rules! checked {
        ($e:expr) => {
            match $e {
                Some(v) => Value::Int(v),
                None => fail!(overflow()),
            }
        };
    }
    macro_rules! checked_int {
        ($e:expr) => {
            match $e {
                Some(v) => v,
                None => fail!(overflow()),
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

    // An array handle in a register (or a type error).
    macro_rules! arr {
        ($op:expr, $i:expr) => {
            match *reg!($i) {
                Value::Arr(h) => h as u64,
                ref v => {
                    fail!(type_error(program, function, $op, &[($i, v)]));
                }
            }
        };
    }
    macro_rules! heap_try {
        ($e:expr) => {
            match $e {
                Ok(v) => v,
                Err(message) => fail!(message),
            }
        };
    }
    // Before an allocation: collects if it is time. The roots are every
    // register of every running function (`base + registers` is the top).
    macro_rules! maybe_collect {
        () => {
            if heap.wants_collection() {
                let top = base + program.functions[function].registers;
                // SAFETY: `top <= registers.len()` (see `Instr::Call`); only read.
                let live = unsafe { std::slice::from_raw_parts(bottom as *const Value, top) };
                heap.collect(live.iter().filter_map(|v| match v {
                    Value::Arr(h) => Some(*h as u64),
                    _ => None,
                }));
            }
        };
    }

    let message: String = 'run: loop {
        // A runtime error leaves the loop with its message; where it happened
        // is worked out after the loop (one cold exit, like a plain return).
        macro_rules! fail {
            ($message:expr) => {
                break 'run String::from($message)
            };
        }

        #[cfg(test)]
        crate::tests::burn_fuel()?;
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
                    fail!(format!("Undefined global variable '{}'", main.names[g as usize]));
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
                    fail!(DIV_ZERO);
                }
                // Rust's / rounds toward zero, like Gexo. MIN / -1 overflows.
                set!(d, checked!(x.checked_div(y)));
            }
            Instr::ModInt { d, a, b } => {
                let (x, y) = ints!("MOD_INT", a, b);
                if y == 0 {
                    fail!(DIV_ZERO);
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
                    fail!(DIV_ZERO);
                }
                set!(d, Value::Float(x / y));
            }
            Instr::ModFloat { d, a, b } => {
                let (x, y) = floats!("MOD_FLOAT", a, b);
                if y == 0.0 {
                    fail!(DIV_ZERO);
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
                    fail!(DIV_ZERO);
                }
                set!(d, Value::Float(k / x));
            }
            Instr::IntToFloat { d, s } => {
                let x = int!("INT_TO_FLOAT", s);
                set!(d, Value::Float(x as f64));
            }
            Instr::IntToChar { d, s } => {
                let x = int!("INT_TO_CHAR", s);
                if to_char(x).is_none() {
                    fail!(INVALID_CHAR);
                }
                set!(d, Value::Int(x));
            }
            Instr::CharToString { d, s } => {
                let x = int!("CHAR_TO_STRING", s);
                let Some(c) = to_char(x) else {
                    fail!(INVALID_CHAR);
                };
                set!(d, Value::Str(Rc::new(c.to_string())));
            }

            Instr::Concat { d, a, b } => {
                let (x, y) = match (reg!(a), reg!(b)) {
                    (Value::Str(x), Value::Str(y)) => (x, y),
                    (x, y) => {
                        fail!(type_error(program, function, "CONCAT", &[(a, x), (b, y)]));
                    }
                };
                #[cfg(test)]
                crate::tests::string_limit(x.len() + y.len())?;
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
                        fail!(type_error(program, function, "CONCAT_K", &[(a, x)]));
                    }
                };
                #[cfg(test)]
                crate::tests::string_limit(x.len() + y.len())?;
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
                    fail!(CALL_DEPTH);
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

            Instr::Builtin { b, first, d } => {
                let entry = &builtins::BUILTINS[b as usize];
                let mut args: Vec<builtins::Arg> = Vec::with_capacity(entry.params.len());
                for (i, ty) in entry.params.iter().enumerate() {
                    let register = first + i as Reg;
                    let value = reg!(register);
                    args.push(match (ty, value) {
                        (builtins::Ty::Int, Value::Int(x)) => builtins::Arg::Int(*x),
                        (builtins::Ty::Float, Value::Float(x)) => builtins::Arg::Float(*x),
                        (builtins::Ty::Bool, Value::Bool(x)) => builtins::Arg::Bool(*x),
                        (builtins::Ty::Str, Value::Str(x)) => builtins::Arg::Str(x.as_str()),
                        _ => fail!(type_error(program, function, entry.name, &[(register, value)])),
                    });
                }
                let result = builtins::call(b, &args, out);
                drop(args);
                match result {
                    Err(message) => fail!(message),
                    Ok(value) if d != NO_REGISTER => set!(
                        d,
                        match value {
                            builtins::Ret::Int(x) => Value::Int(x),
                            builtins::Ret::Float(x) => Value::Float(x),
                            builtins::Ret::Bool(x) => Value::Bool(x),
                            builtins::Ret::Str(x) => Value::Str(Rc::new(x)),
                            builtins::Ret::Void => Value::Null,
                        }
                    ),
                    Ok(_) => {}
                }
            }
            Instr::CCall { c, first, d } => {
                let entry = &program.c_functions[c as usize];
                let mut args: Vec<builtins::Arg> = Vec::with_capacity(entry.params.len());
                for (i, &ty) in entry.params.iter().enumerate() {
                    let register = first + i as Reg;
                    let value = reg!(register);
                    args.push(match (ffi_c::gexo_type(ty), value) {
                        (builtins::Ty::Int, Value::Int(x)) => builtins::Arg::Int(*x),
                        (builtins::Ty::Float, Value::Float(x)) => builtins::Arg::Float(*x),
                        (builtins::Ty::Bool, Value::Bool(x)) => builtins::Arg::Bool(*x),
                        (builtins::Ty::Str, Value::Str(x)) => builtins::Arg::Str(x.as_str()),
                        _ => fail!(type_error(program, function, &entry.name, &[(register, value)])),
                    });
                }
                let result = ffi_c::call(entry, &args);
                drop(args);
                match result {
                    Err(message) => fail!(message),
                    Ok(value) if d != NO_REGISTER => set!(
                        d,
                        match value {
                            builtins::Ret::Int(x) => Value::Int(x),
                            builtins::Ret::Float(x) => Value::Float(x),
                            builtins::Ret::Bool(x) => Value::Bool(x),
                            builtins::Ret::Str(x) => Value::Str(Rc::new(x)),
                            builtins::Ret::Void => Value::Null,
                        }
                    ),
                    Ok(_) => {}
                }
            }
            Instr::Print { s } | Instr::Println { s } => {
                let end = if matches!(instr, Instr::Println { .. }) { "\n" } else { "" };
                if let Value::Arr(h) = *reg!(s) {
                    let mut text = String::new();
                    heap_try!(heap.format(h as u64, &mut text));
                    write_out!("{}{}", text, end);
                } else {
                    write_out!("{}{}", reg!(s), end);
                }
            }

            Instr::ArrNew { d, n, kind, inner } => {
                let n = int!("ARR_NEW", n);
                maybe_collect!();
                let h = heap_try!(heap.new_array(kind, inner, n));
                set!(d, Value::Arr(h as u32));
            }
            Instr::ArrLit { d, first, count, kind } => {
                use gexo_rt::*;
                let mut words = Vec::new();
                let mut strs = Vec::new();
                for i in first..first + count {
                    match (kind, reg!(i)) {
                        (ARR_INT, Value::Int(x)) => words.push(*x as u64),
                        (ARR_FLOAT, Value::Float(x)) => words.push(x.to_bits()),
                        (ARR_BOOL, Value::Bool(x)) => words.push(*x as u64),
                        (ARR_ARR, Value::Arr(h)) => words.push(*h as u64),
                        (ARR_STR, Value::Str(x)) => strs.push(x.clone()),
                        (_, v) => fail!(type_error(program, function, "ARR_LIT", &[(i, v)])),
                    }
                }
                maybe_collect!();
                let elems = if kind == ARR_STR { heap::Elems::Strs(strs) } else { heap::Elems::Words(words) };
                let h = heap.alloc(heap::Array { kind, elems });
                set!(d, Value::Arr(h as u32));
            }
            Instr::ArrGet { d, a, i, kind } => {
                let op = gexo_rt::array_op_name(gexo_rt::array_get_op(kind));
                let h = arr!(op, a);
                let i = int!(op, i);
                let v = match kind {
                    gexo_rt::ARR_STR => Value::Str(heap_try!(heap.get_str(h, i, op)).clone()),
                    _ => {
                        let w = heap_try!(heap.get_word(h, i, kind, op));
                        word_value(kind, w)
                    }
                };
                set!(d, v);
            }
            Instr::ArrSet { a, i, s } => {
                let h = arr!("ARR_SET", a);
                let i = int!("ARR_SET", i);
                match reg!(s) {
                    Value::Str(x) => {
                        let x = x.clone();
                        heap_try!(heap.set_str(h, i, x))
                    }
                    v => match value_word(v) {
                        Some((kind, w)) => heap_try!(heap.set_word(h, i, kind, w)),
                        None => fail!(type_error(program, function, "ARR_SET", &[(s, v)])),
                    },
                }
            }
            Instr::ArrLen { d, a } => {
                let h = arr!("ARR_LEN", a);
                let n = heap_try!(heap.len(h));
                set!(d, Value::Int(n as i64));
            }
            Instr::ArrPush { a, s } => {
                let h = arr!("ARR_PUSH", a);
                maybe_collect!();
                match reg!(s) {
                    Value::Str(x) => {
                        let x = x.clone();
                        heap_try!(heap.push_str(h, x))
                    }
                    v => match value_word(v) {
                        Some((kind, w)) => heap_try!(heap.push_word(h, kind, w)),
                        None => fail!(type_error(program, function, "ARR_PUSH", &[(s, v)])),
                    },
                }
            }
            Instr::ArrPop { d, a, kind } => {
                let op = gexo_rt::array_op_name(7 + gexo_rt::array_get_op(kind));
                let h = arr!(op, a);
                let v = match kind {
                    gexo_rt::ARR_STR => Value::Str(heap_try!(heap.pop_str(h, op))),
                    _ => {
                        let w = heap_try!(heap.pop_word(h, kind, op));
                        word_value(kind, w)
                    }
                };
                set!(d, v);
            }
            Instr::ObjNew { d, class } => {
                maybe_collect!();
                let h = heap.new_object(class);
                set!(d, Value::Arr(h as u32));
            }
            Instr::ObjNull { d } => set!(d, Value::Arr(heap::NULL as u32)),
            Instr::ObjGet { d, o, class, field, kind } => {
                let op = gexo_rt::array_get_op(kind);
                let h = arr!(gexo_rt::object_op_name(op), o);
                let v = match heap_try!(heap.field(h, class, field, op)) {
                    heap::Field::S(x) => Value::Str(x.clone()),
                    heap::Field::R(x) => Value::Arr(*x as u32),
                    heap::Field::W(x) => word_value(kind, *x),
                };
                set!(d, v);
            }
            Instr::ObjSet { o, s, class, field, kind } => {
                let h = arr!("OBJ_SET", o);
                let v = match (kind, reg!(s)) {
                    (gexo_rt::ARR_STR, Value::Str(x)) => heap::Field::S(x.clone()),
                    (gexo_rt::ARR_ARR, Value::Arr(x)) => heap::Field::R(*x as u64),
                    (_, v) => match value_word(v) {
                        Some((k, w)) if k == kind => heap::Field::W(w),
                        _ => fail!(type_error(program, function, "OBJ_SET", &[(s, v)])),
                    },
                };
                heap_try!(heap.set_field(h, class, field, v));
            }
            Instr::ObjCheck { o, class } => {
                let h = arr!("OBJ_CHECK", o);
                heap_try!(heap.check_object(h, class));
            }
            Instr::Py { d, info } => {
                let info = &program.py[info as usize];
                let mut args: Vec<ffi_py::Arg> = Vec::with_capacity(info.args.len());
                for &(register, code) in &info.args {
                    let value = reg!(register);
                    args.push(match (verify_bits(code), value) {
                        (verify::INT, Value::Int(x)) => ffi_py::Arg::Word(*x as u64),
                        (verify::FLOAT, Value::Float(x)) => ffi_py::Arg::Word(x.to_bits()),
                        (verify::BOOL, Value::Bool(x)) => ffi_py::Arg::Word(*x as u64),
                        (verify::STR, Value::Str(x)) => ffi_py::Arg::Str(x.as_str()),
                        (verify::ARR, Value::Arr(h)) => ffi_py::Arg::Word(*h as u64),
                        _ => fail!(type_error(program, function, "PY", &[(register, value)])),
                    });
                }
                let result = ffi_py::exec(program, info, &args, heap, out);
                drop(args);
                let result = heap_try!(result);
                if d == NO_REGISTER {
                    continue; // a thrown-away result (a Python value is freed here)
                }
                let v = match result {
                    ffi_py::Ret::Word(w) => match info.ret {
                        gexo_rt::PY_T_INT => Value::Int(w as i64),
                        gexo_rt::PY_T_FLOAT => Value::Float(f64::from_bits(w)),
                        gexo_rt::PY_T_BOOL => Value::Bool(w != 0),
                        _ => Value::Arr(w as u32),
                    },
                    ffi_py::Ret::Str(x) => Value::Str(Rc::new(x)),
                    ffi_py::Ret::Obj(o) => {
                        maybe_collect!();
                        Value::Arr(heap.alloc_py(o) as u32)
                    }
                };
                set!(d, v);
            }
            Instr::PrintlnEmpty => write_out!("\n"),
            Instr::Halt => return Ok(()),
            Instr::Fail { m } => fail!(program.messages[m as usize].clone()),
        }
    };
    Err(checked_error(message, function, ip, &frames))
}

/// The `verify` type of a Python argument of type `code`.
fn verify_bits(code: u8) -> u8 {
    ffi_py::type_bits(code)
}

/// A value read from a word slot of an array of `kind`.
fn word_value(kind: u8, w: u64) -> Value {
    match kind {
        gexo_rt::ARR_INT => Value::Int(w as i64),
        gexo_rt::ARR_FLOAT => Value::Float(f64::from_bits(w)),
        gexo_rt::ARR_BOOL => Value::Bool(w != 0),
        _ => Value::Arr(w as u32),
    }
}

/// The array kind and word of a value stored into an array (not strings).
fn value_word(v: &Value) -> Option<(u8, u64)> {
    Some(match v {
        Value::Int(x) => (gexo_rt::ARR_INT, *x as u64),
        Value::Float(x) => (gexo_rt::ARR_FLOAT, x.to_bits()),
        Value::Bool(x) => (gexo_rt::ARR_BOOL, *x as u64),
        Value::Arr(h) => (gexo_rt::ARR_ARR, *h as u64),
        _ => return None,
    })
}

/// Runs a loaded program: with the fast loop if `verify` proves it well
/// typed, else with the checked loop. `mode` (the `GVM_MODE` environment
/// variable) is for tests: `checked` always uses the checked loop, `fast`
/// refuses a program that cannot use the fast one.
pub fn run(program: &Program, mode: &str, out: &mut dyn Write) -> Result<(), RunError> {
    builtins::reset();
    let fast = match mode {
        "checked" => None,
        _ => verify::analyze(program).and_then(|analysis| fast::lower(program, &analysis)),
    };
    // Declared before the heap, so the heap (and its Python values) goes
    // first and the GIL is given back after.
    let _python = ffi_py::Session;
    let mut heap = heap::Heap::for_program(program);
    let result = match fast {
        Some(fast) => fast::execute(&fast, program, out, &mut heap),
        None if mode == "fast" => Err(RunError::from("GVM_MODE=fast, but the program is not proven well typed".to_string())),
        None => execute_checked(program, out, &mut heap),
    };
    heap::set_last_stats(heap.stats);
    result
}


// ---------------------------------------------------------------- library API

/// Runs a `.gxb` document (its JSON text) with the interpreter and writes
/// the program's output to `out`. A runtime error (or a document that cannot
/// be loaded) comes back as `Err`, with its place in the source when the
/// bytecode has a line table. Everything printed before the error is
/// already in `out`. Never exits the process; uses no files or environment.
// The error is made once, at the end of a run: its size does not matter.
#[allow(clippy::result_large_err)]
pub fn run_bytecode(json: &str, out: &mut dyn Write) -> Result<(), RuntimeErrorInfo> {
    let program = load(json, "<input>").map_err(RuntimeErrorInfo::without_place)?;
    let result = run(&program, "interp", out);
    let _ = out.flush();
    result.map_err(|e| errors::describe(&program, &e))
}
