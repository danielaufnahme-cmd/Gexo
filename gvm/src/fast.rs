//! The fast main loop, for programs that `verify` has proven well typed.
//!
//! `verify` knows the type of every register at every instruction, so here a
//! register is a plain 8-byte word with no type tag: an `i64`, the bits of an
//! `f64`, a bool (0 or 1) or nothing (0). Strings live in a second register
//! file with the same numbering, as `Option<Rc<String>>` (also 8 bytes). A
//! register that holds a string uses its slot in the string file; every
//! other register uses its slot in the word file.
//!
//! Keeping strings apart makes memory safety independent of the type
//! checker: the word file holds plain bits, and the string file always holds
//! valid (or empty) reference-counted strings that are dropped when they are
//! overwritten or when the program ends. If `verify` were wrong, a program
//! could print a wrong number, but it could not read freed memory.
//!
//! `lower` turns each `Instr` into an `Op`. Instructions that work on any
//! type (`MOVE`, `PRINT`, `EQ`, `RETURN`, ...) become the version for the
//! type `verify` found, so the loop never looks at a type at run time.
//!
//! Calling convention (also the one a JIT would use):
//! * A function's registers are a window `base .. base + registers` of both
//!   files, plus one spare register at `base + registers` that takes the
//!   result of calls whose result is thrown away.
//! * `CALL [f, first, argc, d]`: the arguments are already in the caller's
//!   registers `first ..`; the called function's window starts there
//!   (`base + first`), so nothing is copied.
//! * The called function's other registers are not cleared: `verify` proved
//!   that it writes each one before reading it.
//! * `RETURN s` writes the value straight into the caller's register `d`.
//!   A function that ever holds a string empties its string slots on return,
//!   so strings are freed as soon as the call ends.

use std::io::Write;
use std::rc::Rc;

use crate::heap::Heap;
use crate::verify::{Analysis, ARR, BOOL, FLOAT, INT, NULL, STR, UNDEFINED};
use crate::errors::{CALL_DEPTH, DIV_ZERO, INVALID_CHAR};
use crate::{append, float_mod, format_float, overflow, to_char, Instr, Program, Reg, RunError, MAX_FRAMES, NO_REGISTER};

/// One typed instruction. Like `Instr`, but every instruction that works on
/// any type is split by the type `verify` found. 16 bytes each.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Op {
    /// Copy a word / a string / both (when the register may hold either).
    Move { d: Reg, s: Reg },
    MoveStr { d: Reg, s: Reg },
    MoveBoth { d: Reg, s: Reg },
    /// Any constant that is not a string: an int, the bits of a float, a bool, nothing.
    LoadWord { d: Reg, k: u64 },
    LoadStr { d: Reg, k: u32 },
    GetGlobal { d: Reg, g: u32 },
    GetGlobalStr { d: Reg, g: u32 },
    GetGlobalBoth { d: Reg, g: u32 },
    SetGlobal { g: u32, s: Reg },
    SetGlobalStr { g: u32, s: Reg },
    SetGlobalBoth { g: u32, s: Reg },

    AddInt { d: Reg, a: Reg, b: Reg },
    SubInt { d: Reg, a: Reg, b: Reg },
    MulInt { d: Reg, a: Reg, b: Reg },
    DivInt { d: Reg, a: Reg, b: Reg },
    ModInt { d: Reg, a: Reg, b: Reg },
    AddIntK { d: Reg, a: Reg, k: i64 },
    SubIntK { d: Reg, a: Reg, k: i64 },
    MulIntK { d: Reg, a: Reg, k: i64 },
    /// `k` is never 0 (the loader turns that into `Fail`).
    DivIntK { d: Reg, a: Reg, k: i64 },
    ModIntK { d: Reg, a: Reg, k: i64 },
    NegInt { d: Reg, s: Reg },

    AddFloat { d: Reg, a: Reg, b: Reg },
    SubFloat { d: Reg, a: Reg, b: Reg },
    MulFloat { d: Reg, a: Reg, b: Reg },
    DivFloat { d: Reg, a: Reg, b: Reg },
    ModFloat { d: Reg, a: Reg, b: Reg },
    AddFloatK { d: Reg, a: Reg, k: f64 },
    SubFloatK { d: Reg, a: Reg, k: f64 },
    MulFloatK { d: Reg, a: Reg, k: f64 },
    DivFloatK { d: Reg, a: Reg, k: f64 },
    RSubFloatK { d: Reg, a: Reg, k: f64 },
    RDivFloatK { d: Reg, a: Reg, k: f64 },
    NegFloat { d: Reg, s: Reg },
    IntToFloat { d: Reg, s: Reg },
    IntToChar { d: Reg, s: Reg },
    CharToString { d: Reg, s: Reg },

    Concat { d: Reg, a: Reg, b: Reg },
    ConcatK { d: Reg, a: Reg, k: u32 },
    Not { d: Reg, s: Reg },

    LtInt { d: Reg, a: Reg, b: Reg },
    LeInt { d: Reg, a: Reg, b: Reg },
    EqInt { d: Reg, a: Reg, b: Reg },
    NeInt { d: Reg, a: Reg, b: Reg },
    LtFloat { d: Reg, a: Reg, b: Reg },
    LeFloat { d: Reg, a: Reg, b: Reg },
    EqFloat { d: Reg, a: Reg, b: Reg },
    NeFloat { d: Reg, a: Reg, b: Reg },
    /// `==` / `!=` on two bools (compared as words) or two strings.
    EqWord { d: Reg, a: Reg, b: Reg },
    NeWord { d: Reg, a: Reg, b: Reg },
    EqStr { d: Reg, a: Reg, b: Reg },
    NeStr { d: Reg, a: Reg, b: Reg },

    Jump { t: i32 },
    JumpIfTrue { a: Reg, t: i32 },
    JumpIfFalse { a: Reg, t: i32 },
    JumpIfLtInt { a: Reg, b: Reg, t: i32 },
    JumpIfLeInt { a: Reg, b: Reg, t: i32 },
    JumpIfEqInt { a: Reg, b: Reg, t: i32 },
    JumpIfNeInt { a: Reg, b: Reg, t: i32 },
    JumpIfLtIntK { a: Reg, k: i64, t: i32 },
    JumpIfLeIntK { a: Reg, k: i64, t: i32 },
    JumpIfGtIntK { a: Reg, k: i64, t: i32 },
    JumpIfGeIntK { a: Reg, k: i64, t: i32 },
    JumpIfEqIntK { a: Reg, k: i64, t: i32 },
    JumpIfNeIntK { a: Reg, k: i64, t: i32 },
    IncJumpIfLtIntK { a: Reg, k: i64, t: i32 },
    IncJumpIfLeIntK { a: Reg, k: i64, t: i32 },
    DecJumpIfGtIntK { a: Reg, k: i64, t: i32 },
    DecJumpIfGeIntK { a: Reg, k: i64, t: i32 },
    IncJumpIfLtInt { a: Reg, b: Reg, t: i32 },
    IncJumpIfLeInt { a: Reg, b: Reg, t: i32 },
    DecJumpIfGtInt { a: Reg, b: Reg, t: i32 },
    DecJumpIfGeInt { a: Reg, b: Reg, t: i32 },

    /// `d` is never `NO_REGISTER`: a thrown-away result goes to the spare register.
    Call { function: u32, first: Reg, d: Reg },
    /// A standard library builtin (`crate::builtins`); `d` is never
    /// `NO_REGISTER` (a thrown-away result goes to the spare register).
    Builtin { b: u16, first: Reg, d: Reg },
    /// A C function (`Program::c_functions[c]`); `d` as for `Builtin`.
    CCall { c: u16, first: Reg, d: Reg },
    /// Return a word / a string / both / nothing (writes the word 0).
    /// `n`: how many string slots of the window to empty first (0 for a
    /// function that never holds a string).
    Return { s: Reg, n: Reg },
    ReturnStr { s: Reg, n: Reg },
    ReturnBoth { s: Reg, n: Reg },
    ReturnVoid { n: Reg },

    Print { s: Reg, kind: u8, newline: bool },
    PrintlnEmpty,
    Halt,
    Fail { m: u32 },
    /// An instruction `verify` found can never run.
    Unreachable,

    /// Arrays: a register holds an array's handle as a word (see heap.rs).
    /// `kind` is an element kind (`gexo_rt::ARR_*`).
    ArrNew { d: Reg, n: Reg, kind: u8, inner: u8 },
    ArrLit { d: Reg, first: Reg, count: u16, kind: u8 },
    ArrGetWord { d: Reg, a: Reg, i: Reg, kind: u8 },
    ArrGetStr { d: Reg, a: Reg, i: Reg },
    /// `kind`: the kind of the value `verify` found (checked against the array's).
    ArrSetWord { a: Reg, i: Reg, s: Reg, kind: u8 },
    ArrSetStr { a: Reg, i: Reg, s: Reg },
    ArrLen { d: Reg, a: Reg },
    ArrPushWord { a: Reg, s: Reg, kind: u8 },
    ArrPushStr { a: Reg, s: Reg },
    ArrPopWord { d: Reg, a: Reg, kind: u8 },
    ArrPopStr { d: Reg, a: Reg },

    /// Objects: a register holds an object's handle as a word, like an
    /// array's. `class` indexes `Program::classes`.
    ObjNew { d: Reg, class: u32 },
    ObjNull { d: Reg },
    /// An int, float or bool field, or a reference (`op` names the
    /// instruction for a mismatch: `gexo_rt::object_op_name`).
    ObjGetWord { d: Reg, o: Reg, class: u32, field: u16, op: u8 },
    ObjGetStr { d: Reg, o: Reg, class: u32, field: u16 },
    ObjSetWord { o: Reg, s: Reg, class: u32, field: u16 },
    ObjSetRef { o: Reg, s: Reg, class: u32, field: u16 },
    ObjSetStr { o: Reg, s: Reg, class: u32, field: u16 },
    ObjCheck { o: Reg, class: u32 },
    /// A Python instruction (`Program::py[info]`); `d` is never
    /// `NO_REGISTER` (a thrown-away result goes to the spare register).
    Py { d: Reg, info: u32 },
}

const _: () = assert!(std::mem::size_of::<Op>() == 16);

pub struct FastFunction {
    pub code: Vec<Op>,
    /// Size of the window: the function's registers plus the spare one.
    pub registers: usize,
    /// Registers that may hold an array: the garbage collector's roots in
    /// this function's window.
    pub arrays: Vec<Reg>,
}

pub struct FastProgram {
    pub functions: Vec<FastFunction>,
    pub main: usize,
}

#[derive(Clone, Copy, PartialEq)]
enum Class {
    Word,
    Str,
    Both,
}

/// Which register file(s) a value of these types uses.
fn class(types: u8) -> Class {
    if types & STR == 0 {
        Class::Word
    } else if types & !(STR | UNDEFINED) == 0 {
        Class::Str
    } else {
        Class::Both
    }
}

/// Turns the checked program into typed instructions. `None` if some
/// instruction that works on any type gets a value whose type is not known
/// exactly (for example `PRINT` of "an int or a string"); such programs run
/// with the checked loop.
pub fn lower(program: &Program, analysis: &Analysis) -> Option<FastProgram> {
    if !analysis.globals_always_set {
        return None;
    }
    let summary = &analysis.summary;
    if program.functions.iter().any(|f| f.code.len() >= i32::MAX as usize) {
        return None;
    }
    let mut functions = Vec::with_capacity(program.functions.len());
    for (index, f) in program.functions.iter().enumerate() {
        let spare = f.registers as Reg;
        let states = &analysis.states[index];
        let mut code = Vec::with_capacity(f.code.len());
        let mut has_strings = false;
        for (ip, instr) in f.code.iter().enumerate() {
            let state = match states.get(ip) {
                Some(Some(state)) if summary.called[index] => state,
                _ => {
                    code.push(Op::Unreachable);
                    continue;
                }
            };
            has_strings |= state.iter().any(|t| t & STR != 0);
            let t = |r: Reg| state[r as usize];
            // Jumps are stored relative to the next instruction.
            let rel = |target: u32| target as i32 - ip as i32 - 1;
            // A register with no possible type gets its value from a call
            // that never returns, so the instruction never runs.
            let never = |regs: &[Reg]| regs.iter().any(|&r| t(r) == 0);
            let op = match *instr {
                Instr::Not { s, .. } | Instr::Print { s } | Instr::Println { s } if never(&[s]) => Op::Unreachable,
                Instr::JumpIfTrue { a, .. } | Instr::JumpIfFalse { a, .. } if never(&[a]) => Op::Unreachable,
                Instr::Eq { a, b, .. } | Instr::Ne { a, b, .. } if never(&[a, b]) => Op::Unreachable,
                Instr::ArrSet { s, .. } | Instr::ArrPush { s, .. } if never(&[s]) => Op::Unreachable,
                Instr::Move { d, s } => match class(t(s)) {
                    Class::Word => Op::Move { d, s },
                    Class::Str => Op::MoveStr { d, s },
                    Class::Both => Op::MoveBoth { d, s },
                },
                Instr::LoadInt { d, k } => Op::LoadWord { d, k: k as u64 },
                Instr::LoadFloat { d, k } => Op::LoadWord { d, k: k.to_bits() },
                Instr::LoadBool { d, k } => Op::LoadWord { d, k: k as u64 },
                Instr::LoadNull { d } => Op::LoadWord { d, k: 0 },
                Instr::LoadStr { d, k } => {
                    has_strings = true;
                    Op::LoadStr { d, k }
                }
                Instr::GetGlobal { d, g } => match class(summary.globals[g as usize]) {
                    Class::Word => Op::GetGlobal { d, g },
                    Class::Str => Op::GetGlobalStr { d, g },
                    Class::Both => Op::GetGlobalBoth { d, g },
                },
                Instr::SetGlobal { g, s } => match class(t(s)) {
                    Class::Word => Op::SetGlobal { g, s },
                    Class::Str => Op::SetGlobalStr { g, s },
                    Class::Both => Op::SetGlobalBoth { g, s },
                },
                Instr::AddInt { d, a, b } => Op::AddInt { d, a, b },
                Instr::SubInt { d, a, b } => Op::SubInt { d, a, b },
                Instr::MulInt { d, a, b } => Op::MulInt { d, a, b },
                Instr::DivInt { d, a, b } => Op::DivInt { d, a, b },
                Instr::ModInt { d, a, b } => Op::ModInt { d, a, b },
                Instr::AddIntK { d, a, k } => Op::AddIntK { d, a, k },
                Instr::SubIntK { d, a, k } => Op::SubIntK { d, a, k },
                Instr::MulIntK { d, a, k } => Op::MulIntK { d, a, k },
                Instr::DivIntK { d, a, k } => Op::DivIntK { d, a, k },
                Instr::ModIntK { d, a, k } => Op::ModIntK { d, a, k },
                Instr::NegInt { d, s } => Op::NegInt { d, s },
                Instr::AddFloat { d, a, b } => Op::AddFloat { d, a, b },
                Instr::SubFloat { d, a, b } => Op::SubFloat { d, a, b },
                Instr::MulFloat { d, a, b } => Op::MulFloat { d, a, b },
                Instr::DivFloat { d, a, b } => Op::DivFloat { d, a, b },
                Instr::ModFloat { d, a, b } => Op::ModFloat { d, a, b },
                Instr::AddFloatK { d, a, k } => Op::AddFloatK { d, a, k },
                Instr::SubFloatK { d, a, k } => Op::SubFloatK { d, a, k },
                Instr::MulFloatK { d, a, k } => Op::MulFloatK { d, a, k },
                Instr::DivFloatK { d, a, k } => Op::DivFloatK { d, a, k },
                Instr::RSubFloatK { d, a, k } => Op::RSubFloatK { d, a, k },
                Instr::RDivFloatK { d, a, k } => Op::RDivFloatK { d, a, k },
                Instr::NegFloat { d, s } => Op::NegFloat { d, s },
                Instr::IntToFloat { d, s } => Op::IntToFloat { d, s },
                Instr::IntToChar { d, s } => Op::IntToChar { d, s },
                Instr::CharToString { d, s } => {
                    has_strings = true;
                    Op::CharToString { d, s }
                }
                Instr::Concat { d, a, b } => Op::Concat { d, a, b },
                Instr::ConcatK { d, a, k } => Op::ConcatK { d, a, k },
                Instr::Not { d, s } if t(s) == BOOL => Op::Not { d, s },
                Instr::Not { .. } => return None,
                Instr::Eq { d, a, b } | Instr::Ne { d, a, b } => {
                    let eq = matches!(instr, Instr::Eq { .. });
                    match (t(a), t(b)) {
                        (BOOL, BOOL) if eq => Op::EqWord { d, a, b },
                        (BOOL, BOOL) => Op::NeWord { d, a, b },
                        (STR, STR) if eq => Op::EqStr { d, a, b },
                        (STR, STR) => Op::NeStr { d, a, b },
                        // Arrays: the same array (handles compared).
                        (ARR, ARR) if eq => Op::EqWord { d, a, b },
                        (ARR, ARR) => Op::NeWord { d, a, b },
                        _ => return None,
                    }
                }
                Instr::LtInt { d, a, b } => Op::LtInt { d, a, b },
                Instr::LeInt { d, a, b } => Op::LeInt { d, a, b },
                Instr::EqInt { d, a, b } => Op::EqInt { d, a, b },
                Instr::NeInt { d, a, b } => Op::NeInt { d, a, b },
                Instr::LtFloat { d, a, b } => Op::LtFloat { d, a, b },
                Instr::LeFloat { d, a, b } => Op::LeFloat { d, a, b },
                Instr::EqFloat { d, a, b } => Op::EqFloat { d, a, b },
                Instr::NeFloat { d, a, b } => Op::NeFloat { d, a, b },
                Instr::Jump { t } => Op::Jump { t: rel(t) },
                Instr::JumpIfTrue { a, t: target } if t(a) == BOOL => Op::JumpIfTrue { a, t: rel(target) },
                Instr::JumpIfFalse { a, t: target } if t(a) == BOOL => Op::JumpIfFalse { a, t: rel(target) },
                Instr::JumpIfTrue { .. } | Instr::JumpIfFalse { .. } => return None,
                Instr::JumpIfLtInt { a, b, t } => Op::JumpIfLtInt { a, b, t: rel(t) },
                Instr::JumpIfLeInt { a, b, t } => Op::JumpIfLeInt { a, b, t: rel(t) },
                Instr::JumpIfEqInt { a, b, t } => Op::JumpIfEqInt { a, b, t: rel(t) },
                Instr::JumpIfNeInt { a, b, t } => Op::JumpIfNeInt { a, b, t: rel(t) },
                Instr::JumpIfLtIntK { a, k, t } => Op::JumpIfLtIntK { a, k, t: rel(t) },
                Instr::JumpIfLeIntK { a, k, t } => Op::JumpIfLeIntK { a, k, t: rel(t) },
                Instr::JumpIfGtIntK { a, k, t } => Op::JumpIfGtIntK { a, k, t: rel(t) },
                Instr::JumpIfGeIntK { a, k, t } => Op::JumpIfGeIntK { a, k, t: rel(t) },
                Instr::JumpIfEqIntK { a, k, t } => Op::JumpIfEqIntK { a, k, t: rel(t) },
                Instr::JumpIfNeIntK { a, k, t } => Op::JumpIfNeIntK { a, k, t: rel(t) },
                Instr::IncJumpIfLtIntK { a, k, t } => Op::IncJumpIfLtIntK { a, k, t: rel(t) },
                Instr::IncJumpIfLeIntK { a, k, t } => Op::IncJumpIfLeIntK { a, k, t: rel(t) },
                Instr::DecJumpIfGtIntK { a, k, t } => Op::DecJumpIfGtIntK { a, k, t: rel(t) },
                Instr::DecJumpIfGeIntK { a, k, t } => Op::DecJumpIfGeIntK { a, k, t: rel(t) },
                Instr::IncJumpIfLtInt { a, b, t } => Op::IncJumpIfLtInt { a, b, t: rel(t) },
                Instr::IncJumpIfLeInt { a, b, t } => Op::IncJumpIfLeInt { a, b, t: rel(t) },
                Instr::DecJumpIfGtInt { a, b, t } => Op::DecJumpIfGtInt { a, b, t: rel(t) },
                Instr::DecJumpIfGeInt { a, b, t } => Op::DecJumpIfGeInt { a, b, t: rel(t) },
                Instr::Call { function, first, d } => {
                    // A string result lands in this function's window.
                    has_strings |= summary.returns[function as usize] & STR != 0;
                    // verify refuses calls into <main> and windows over the globals.
                    let d = if d == NO_REGISTER { spare } else { d };
                    Op::Call { function, first, d }
                }
                Instr::Builtin { b, first, d } => {
                    let entry = &crate::builtins::BUILTINS[b as usize];
                    let args: Vec<Reg> = (0..entry.params.len() as Reg).map(|i| first + i).collect();
                    if never(&args) {
                        Op::Unreachable
                    } else {
                        has_strings |= entry.result == crate::builtins::Ty::Str
                            || entry.params.contains(&crate::builtins::Ty::Str);
                        let d = if d == NO_REGISTER { spare } else { d };
                        Op::Builtin { b, first, d }
                    }
                }
                Instr::CCall { c, first, d } => {
                    let entry = &program.c_functions[c as usize];
                    let args: Vec<Reg> = (0..entry.params.len() as Reg).map(|i| first + i).collect();
                    if never(&args) {
                        Op::Unreachable
                    } else {
                        has_strings |= entry.result == gexo_rt::cffi::CType::Str
                            || entry.params.contains(&gexo_rt::cffi::CType::Str);
                        let d = if d == NO_REGISTER { spare } else { d };
                        Op::CCall { c, first, d }
                    }
                }
                Instr::Return { s } => match class(t(s)) {
                    Class::Word => Op::Return { s, n: 0 },
                    Class::Str => Op::ReturnStr { s, n: 0 },
                    Class::Both => Op::ReturnBoth { s, n: 0 },
                },
                Instr::ReturnVoid => Op::ReturnVoid { n: 0 },
                Instr::Print { s } | Instr::Println { s } => {
                    let kind = t(s);
                    if ![INT, FLOAT, BOOL, STR, NULL, ARR].contains(&kind) {
                        return None;
                    }
                    Op::Print { s, kind, newline: matches!(instr, Instr::Println { .. }) }
                }
                Instr::PrintlnEmpty => Op::PrintlnEmpty,
                Instr::Halt => Op::Halt,
                Instr::Fail { m } => Op::Fail { m },
                Instr::ArrNew { d, n, kind, inner } => Op::ArrNew { d, n, kind, inner },
                Instr::ArrLit { d, first, count, kind } => Op::ArrLit { d, first, count, kind },
                Instr::ArrGet { d, a, i, kind: gexo_rt::ARR_STR } => {
                    has_strings = true;
                    Op::ArrGetStr { d, a, i }
                }
                Instr::ArrGet { d, a, i, kind } => Op::ArrGetWord { d, a, i, kind },
                Instr::ArrPop { d, a, kind: gexo_rt::ARR_STR } => {
                    has_strings = true;
                    Op::ArrPopStr { d, a }
                }
                Instr::ArrPop { d, a, kind } => Op::ArrPopWord { d, a, kind },
                Instr::ArrLen { d, a } => Op::ArrLen { d, a },
                Instr::ArrSet { a, i, s } => match value_kind(t(s))? {
                    gexo_rt::ARR_STR => Op::ArrSetStr { a, i, s },
                    kind => Op::ArrSetWord { a, i, s, kind },
                },
                Instr::ArrPush { a, s } => match value_kind(t(s))? {
                    gexo_rt::ARR_STR => Op::ArrPushStr { a, s },
                    kind => Op::ArrPushWord { a, s, kind },
                },
                Instr::ObjNew { d, class } => Op::ObjNew { d, class },
                Instr::ObjNull { d } => Op::ObjNull { d },
                Instr::ObjGet { d, o, class, field, kind: gexo_rt::ARR_STR } => {
                    has_strings = true;
                    Op::ObjGetStr { d, o, class, field }
                }
                Instr::ObjGet { d, o, class, field, kind } => {
                    Op::ObjGetWord { d, o, class, field, op: gexo_rt::array_get_op(kind) as u8 }
                }
                Instr::ObjSet { o, s, class, field, kind } => match kind {
                    gexo_rt::ARR_STR => Op::ObjSetStr { o, s, class, field },
                    gexo_rt::ARR_ARR => Op::ObjSetRef { o, s, class, field },
                    _ => Op::ObjSetWord { o, s, class, field },
                },
                Instr::ObjCheck { o, class } => Op::ObjCheck { o, class },
                Instr::Py { d, info } => {
                    let py = &program.py[info as usize];
                    let args: Vec<Reg> = py.args.iter().map(|&(r, _)| r).collect();
                    if never(&args) {
                        Op::Unreachable
                    } else {
                        has_strings |= py.ret == gexo_rt::PY_T_STR || py.args.iter().any(|&(_, c)| c == gexo_rt::PY_T_STR);
                        let d = if d == NO_REGISTER { spare } else { d };
                        Op::Py { d, info }
                    }
                }
            };
            code.push(op);
        }
        let window = f.registers + 1;
        if has_strings && index != program.main {
            // Free the function's strings when it returns.
            for op in code.iter_mut() {
                match op {
                    Op::Return { n, .. } | Op::ReturnStr { n, .. } | Op::ReturnBoth { n, .. } | Op::ReturnVoid { n } => {
                        *n = window as Reg
                    }
                    _ => {}
                }
            }
        }
        let arrays = array_registers(program, analysis, index);
        functions.push(FastFunction { code, registers: window, arrays });
    }
    Some(FastProgram { functions, main: program.main })
}

/// The array kind of a value stored into an array, if its type is one
/// known type.
fn value_kind(types: u8) -> Option<u8> {
    Some(match types {
        INT => gexo_rt::ARR_INT,
        FLOAT => gexo_rt::ARR_FLOAT,
        BOOL => gexo_rt::ARR_BOOL,
        STR => gexo_rt::ARR_STR,
        ARR => gexo_rt::ARR_ARR,
        _ => return None,
    })
}

/// The registers of function `index` that may ever hold an array (for
/// `<main>` also every global that may), in order.
pub fn array_registers(program: &Program, analysis: &Analysis, index: usize) -> Vec<Reg> {
    let f = &program.functions[index];
    let mut regs = vec![false; f.registers];
    for state in analysis.states[index].iter().flatten() {
        for (r, &t) in state.iter().enumerate() {
            regs[r] |= t & ARR != 0;
        }
    }
    if index == program.main {
        for (g, &t) in analysis.summary.globals.iter().enumerate() {
            regs[g] |= t & ARR != 0;
        }
    }
    (0..f.registers as Reg).filter(|&r| regs[r as usize]).collect()
}

/// A garbage collection in the fast loop. The roots are the array
/// registers (`FastFunction::arrays`) of every running function's window:
/// the running one at `pc`/`base`, and one per waiting call in `frames`.
#[cold]
#[inline(never)]
fn collect(fast: &FastProgram, heap: &mut Heap, words: &[u64], frames: &[Frame], pc: *const Op, base: usize) {
    let function_at = |pc: *const Op| {
        let p = pc as usize;
        fast.functions.iter().find(|f| {
            let start = f.code.as_ptr() as usize;
            p > start && p <= start + f.code.len() * std::mem::size_of::<Op>()
        })
    };
    let mut roots = Vec::new();
    let windows = std::iter::once((pc, base)).chain(frames.iter().map(|f| (f.pc, f.base as usize)));
    for (pc, base) in windows {
        if let Some(f) = function_at(pc) {
            roots.extend(f.arrays.iter().filter_map(|&r| words.get(base + r as usize).copied()));
        }
    }
    heap.collect(roots);
}

// The main loop starts on a 4 kB boundary (its own section, aligned here).
// Its speed depended on where the linker happened to put it: unrelated
// changes elsewhere in the program (even a serde_json feature) made the
// benchmarks 20-40% slower or faster with the exact same machine code. On a
// page boundary it is always at the fast end. Only an alignment directive, no
// code; other platforms just keep the normal placement.
#[cfg(all(target_os = "linux", target_arch = "x86_64", not(miri)))]
std::arch::global_asm!(".pushsection .text.gvm_fast_loop,\"ax\",@progbits", ".p2align 12", ".popsection");

/// A function that is waiting for a call to return.
struct Frame {
    /// The next instruction to run in the caller.
    pc: *const Op,
    base: u32,
    /// The caller's register that gets the result.
    d: Reg,
}

#[cold]
#[inline(never)]
fn broken() -> String {
    // Only reachable if `verify` were wrong about a string register.
    "Internal error: a string register is empty".into()
}

/// Where a failure happened: the instruction before `pc` (`pc` has
/// already moved on), then the calls that are waiting below it.
#[cold]
#[inline(never)]
fn error_frames(fast: &FastProgram, pc: *const Op, frames: &[Frame]) -> Vec<(u32, u32)> {
    // Which function and instruction a `pc` just past an instruction is in.
    let place = |pc: *const Op| {
        let p = pc as usize;
        for (i, f) in fast.functions.iter().enumerate() {
            let start = f.code.as_ptr() as usize;
            let end = start + f.code.len() * std::mem::size_of::<Op>();
            if p > start && p <= end {
                return Some((i as u32, ((p - start) / std::mem::size_of::<Op>() - 1) as u32));
            }
        }
        None
    };
    let mut at: Vec<(u32, u32)> = place(pc).into_iter().collect();
    at.extend(frames.iter().rev().filter_map(|f| place(f.pc)));
    at
}

/// Runs a lowered program.
pub fn execute(fast: &FastProgram, program: &Program, out: &mut dyn Write, heap: &mut Heap) -> Result<(), RunError> {
    let mut frames: Vec<Frame> = Vec::with_capacity(MAX_FRAMES);
    let mut failed_at: *const Op = std::ptr::null();
    execute_loop(fast, program, out, &mut frames, &mut failed_at, heap)
        .map_err(|message| {
            // `failed_at` is unset only for the test hooks' errors.
            let frames = if failed_at.is_null() { Vec::new() } else { error_frames(fast, failed_at, &frames) };
            RunError { message, frames }
        })
}

/// The loop of `execute`. A runtime error returns its message and leaves
/// where it happened in `at`. (Returning a plain `String` keeps the loop
/// as fast as it can be: a bigger error type here costs up to 40%.)
#[inline(never)]
#[cfg_attr(all(target_os = "linux", target_arch = "x86_64", not(miri)), link_section = ".text.gvm_fast_loop")]
fn execute_loop(
    fast: &FastProgram,
    program: &Program,
    out: &mut dyn Write,
    frames: &mut Vec<Frame>,
    failed_at: &mut *const Op,
    heap: &mut Heap,
) -> Result<(), String> {
    let main = &fast.functions[fast.main];
    let size = main.registers.max(1024);
    // The two register files. Every function's window lies inside both.
    let mut words: Vec<u64> = vec![0; size];
    let mut strings: Vec<Option<Rc<String>>> = vec![None; size];

    let mut pc: *const Op = main.code.as_ptr();
    let mut base = 0usize;
    // `r` / `rs` point at the running function's first register in each
    // file; `g` / `gs` at register 0 of <main>: the globals.
    let mut g: *mut u64 = words.as_mut_ptr();
    let mut gs: *mut Option<Rc<String>> = strings.as_mut_ptr();
    let mut r = g;
    let mut rs = gs;


    // SAFETY of the register macros: `load` checked that every register
    // number in a function's code is below `Function::registers`, and the
    // spare register (`registers`) is inside the window too. A call makes
    // both files at least `base + window` long before it moves `r` / `rs`
    // (see `Op::Call`), and the files only change size there, where all four
    // pointers are set again. No reference made from them is kept across a
    // write to the same file.
    macro_rules! w {
        ($i:expr) => {
            unsafe { *r.add($i as usize) }
        };
    }
    macro_rules! set {
        ($i:expr, $v:expr) => {{
            let v: u64 = $v;
            unsafe { *r.add($i as usize) = v }
        }};
    }
    macro_rules! int {
        ($i:expr) => {
            w!($i) as i64
        };
    }
    macro_rules! float {
        ($i:expr) => {
            f64::from_bits(w!($i))
        };
    }
    macro_rules! s {
        ($i:expr) => {
            match unsafe { &*rs.add($i as usize) } {
                Some(s) => s,
                None => fail!(broken()),
            }
        };
    }
    macro_rules! set_str {
        ($i:expr, $v:expr) => {{
            let v: Option<Rc<String>> = $v;
            unsafe { *rs.add($i as usize) = v }
        }};
    }
    macro_rules! checked {
        ($e:expr) => {
            match $e {
                Some(v) => v,
                None => fail!(overflow()),
            }
        };
    }
    macro_rules! jump {
        ($t:expr) => {
            // SAFETY: `load` checked every jump target is at most the code
            // length, and the code has one more instruction (a `Fail`) there.
            // `t` is relative to the next instruction, where `pc` points.
            pc = unsafe { pc.offset($t as isize) }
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
    macro_rules! ret {
        ($n:expr, $d:ident => $store:block) => {{
            // Empty the string slots: the window's strings are freed now.
            for i in 0..$n {
                set_str!(i, None);
            }
            let Some(caller) = frames.pop() else {
                return Ok(()); // returned from <main>
            };
            pc = caller.pc;
            base = caller.base as usize;
            // SAFETY: the caller's window was inside the files when it made the call.
            unsafe {
                r = g.add(base);
                rs = gs.add(base);
            }
            let $d = caller.d;
            $store
        }};
    }

    // A runtime error: `failed_at` keeps where it happened (the waiting
    // calls are in `frames`).
    macro_rules! fail {
        ($message:expr) => {{
            *failed_at = pc;
            return Err(String::from($message));
        }};
    }

    macro_rules! heap_try {
        ($e:expr) => {
            match $e {
                Ok(v) => v,
                Err(message) => fail!(message),
            }
        };
    }
    macro_rules! maybe_collect {
        () => {
            if heap.wants_collection() {
                collect(fast, heap, &words, frames, pc, base);
            }
        };
    }

    loop {

        #[cfg(test)]
        crate::tests::burn_fuel()?;
        // SAFETY: `pc` always points into the running function's code: it
        // starts at 0, moves by one, or jumps to a checked target; every
        // function ends with a `Fail`, so it never runs past the end.
        let op = unsafe { *pc };
        pc = unsafe { pc.add(1) };

        match op {
            Op::Move { d, s } => set!(d, w!(s)),
            Op::MoveStr { d, s } => {
                let v = unsafe { (*rs.add(s as usize)).clone() };
                set_str!(d, v);
            }
            Op::MoveBoth { d, s } => {
                set!(d, w!(s));
                let v = unsafe { (*rs.add(s as usize)).clone() };
                set_str!(d, v);
            }
            Op::LoadWord { d, k } => set!(d, k),
            Op::LoadStr { d, k } => set_str!(d, Some(program.strings[k as usize].clone())),
            // SAFETY (globals): `load` checked g < globals <= registers of <main>,
            // and <main>'s window starts at 0.
            Op::GetGlobal { d, g: i } => set!(d, unsafe { *g.add(i as usize) }),
            Op::GetGlobalStr { d, g: i } => {
                let v = unsafe { (*gs.add(i as usize)).clone() };
                set_str!(d, v);
            }
            Op::GetGlobalBoth { d, g: i } => {
                set!(d, unsafe { *g.add(i as usize) });
                let v = unsafe { (*gs.add(i as usize)).clone() };
                set_str!(d, v);
            }
            Op::SetGlobal { g: i, s } => {
                let v = w!(s);
                unsafe { *g.add(i as usize) = v }
            }
            Op::SetGlobalStr { g: i, s } => {
                let v = unsafe { (*rs.add(s as usize)).clone() };
                unsafe { *gs.add(i as usize) = v }
            }
            Op::SetGlobalBoth { g: i, s } => {
                let word = w!(s);
                unsafe { *g.add(i as usize) = word };
                let v = unsafe { (*rs.add(s as usize)).clone() };
                unsafe { *gs.add(i as usize) = v }
            }

            Op::AddInt { d, a, b } => set!(d, checked!(int!(a).checked_add(int!(b))) as u64),
            Op::SubInt { d, a, b } => set!(d, checked!(int!(a).checked_sub(int!(b))) as u64),
            Op::MulInt { d, a, b } => set!(d, checked!(int!(a).checked_mul(int!(b))) as u64),
            Op::DivInt { d, a, b } => {
                let y = int!(b);
                if y == 0 {
                    fail!(DIV_ZERO);
                }
                // Rounds toward zero, like Gexo. MIN / -1 overflows.
                set!(d, checked!(int!(a).checked_div(y)) as u64);
            }
            Op::ModInt { d, a, b } => {
                let y = int!(b);
                if y == 0 {
                    fail!(DIV_ZERO);
                }
                // The sign follows the left side. MIN % -1 is 0.
                set!(d, int!(a).wrapping_rem(y) as u64);
            }
            Op::AddIntK { d, a, k } => set!(d, checked!(int!(a).checked_add(k)) as u64),
            Op::SubIntK { d, a, k } => set!(d, checked!(int!(a).checked_sub(k)) as u64),
            Op::MulIntK { d, a, k } => set!(d, checked!(int!(a).checked_mul(k)) as u64),
            Op::DivIntK { d, a, k } => set!(d, checked!(int!(a).checked_div(k)) as u64),
            Op::ModIntK { d, a, k } => set!(d, int!(a).checked_rem(k).unwrap_or(0) as u64),
            Op::NegInt { d, s } => set!(d, checked!(int!(s).checked_neg()) as u64),

            Op::AddFloat { d, a, b } => set!(d, (float!(a) + float!(b)).to_bits()),
            Op::SubFloat { d, a, b } => set!(d, (float!(a) - float!(b)).to_bits()),
            Op::MulFloat { d, a, b } => set!(d, (float!(a) * float!(b)).to_bits()),
            Op::DivFloat { d, a, b } => {
                let y = float!(b);
                if y == 0.0 {
                    fail!(DIV_ZERO);
                }
                set!(d, (float!(a) / y).to_bits());
            }
            Op::ModFloat { d, a, b } => {
                let y = float!(b);
                if y == 0.0 {
                    fail!(DIV_ZERO);
                }
                set!(d, float_mod(float!(a), y).to_bits());
            }
            Op::AddFloatK { d, a, k } => set!(d, (float!(a) + k).to_bits()),
            Op::SubFloatK { d, a, k } => set!(d, (float!(a) - k).to_bits()),
            Op::MulFloatK { d, a, k } => set!(d, (float!(a) * k).to_bits()),
            Op::DivFloatK { d, a, k } => set!(d, (float!(a) / k).to_bits()),
            Op::RSubFloatK { d, a, k } => set!(d, (k - float!(a)).to_bits()),
            Op::RDivFloatK { d, a, k } => {
                let x = float!(a);
                if x == 0.0 {
                    fail!(DIV_ZERO);
                }
                set!(d, (k / x).to_bits());
            }
            Op::NegFloat { d, s } => set!(d, (-float!(s)).to_bits()),
            Op::IntToFloat { d, s } => set!(d, (int!(s) as f64).to_bits()),
            Op::IntToChar { d, s } => {
                let x = int!(s);
                if to_char(x).is_none() {
                    fail!(INVALID_CHAR);
                }
                set!(d, x as u64);
            }
            Op::CharToString { d, s } => {
                let Some(c) = to_char(int!(s)) else {
                    fail!(INVALID_CHAR);
                };
                set_str!(d, Some(Rc::new(c.to_string())));
            }

            Op::Concat { d, a, b } => {
                #[cfg(test)]
                crate::tests::string_limit(s!(a).len() + s!(b).len())?;
                if d == a && d != b {
                    // `s = s + t`: grow `s` in place if nothing else shares it.
                    let y = s!(b).clone();
                    // SAFETY: as for the macros; no other reference is alive here.
                    match unsafe { &mut *rs.add(d as usize) } {
                        Some(x) => append(x, &y),
                        None => fail!(broken()),
                    }
                } else {
                    let (x, y) = (s!(a), s!(b));
                    let mut s = String::with_capacity(x.len() + y.len());
                    s.push_str(x);
                    s.push_str(y);
                    set_str!(d, Some(Rc::new(s)));
                }
            }
            Op::ConcatK { d, a, k } => {
                let y = &program.strings[k as usize];
                #[cfg(test)]
                crate::tests::string_limit(s!(a).len() + y.len())?;
                if d == a {
                    // SAFETY: as for the macros; no other reference is alive here.
                    match unsafe { &mut *rs.add(d as usize) } {
                        Some(x) => append(x, y),
                        None => fail!(broken()),
                    }
                } else {
                    let x = s!(a);
                    let mut s = String::with_capacity(x.len() + y.len());
                    s.push_str(x);
                    s.push_str(y);
                    set_str!(d, Some(Rc::new(s)));
                }
            }
            Op::Not { d, s } => set!(d, (w!(s) == 0) as u64),

            Op::LtInt { d, a, b } => set!(d, (int!(a) < int!(b)) as u64),
            Op::LeInt { d, a, b } => set!(d, (int!(a) <= int!(b)) as u64),
            Op::EqInt { d, a, b } => set!(d, (int!(a) == int!(b)) as u64),
            Op::NeInt { d, a, b } => set!(d, (int!(a) != int!(b)) as u64),
            Op::LtFloat { d, a, b } => set!(d, (float!(a) < float!(b)) as u64),
            Op::LeFloat { d, a, b } => set!(d, (float!(a) <= float!(b)) as u64),
            Op::EqFloat { d, a, b } => set!(d, (float!(a) == float!(b)) as u64),
            Op::NeFloat { d, a, b } => set!(d, (float!(a) != float!(b)) as u64),
            Op::EqWord { d, a, b } => set!(d, (w!(a) == w!(b)) as u64),
            Op::NeWord { d, a, b } => set!(d, (w!(a) != w!(b)) as u64),
            Op::EqStr { d, a, b } => {
                let v = s!(a) == s!(b);
                set!(d, v as u64);
            }
            Op::NeStr { d, a, b } => {
                let v = s!(a) != s!(b);
                set!(d, v as u64);
            }

            Op::Jump { t } => jump!(t),
            Op::JumpIfTrue { a, t } => {
                if w!(a) != 0 {
                    jump!(t);
                }
            }
            Op::JumpIfFalse { a, t } => {
                if w!(a) == 0 {
                    jump!(t);
                }
            }
            Op::JumpIfLtInt { a, b, t } => {
                if int!(a) < int!(b) {
                    jump!(t);
                }
            }
            Op::JumpIfLeInt { a, b, t } => {
                if int!(a) <= int!(b) {
                    jump!(t);
                }
            }
            Op::JumpIfEqInt { a, b, t } => {
                if int!(a) == int!(b) {
                    jump!(t);
                }
            }
            Op::JumpIfNeInt { a, b, t } => {
                if int!(a) != int!(b) {
                    jump!(t);
                }
            }
            Op::JumpIfLtIntK { a, k, t } => {
                if int!(a) < k {
                    jump!(t);
                }
            }
            Op::JumpIfLeIntK { a, k, t } => {
                if int!(a) <= k {
                    jump!(t);
                }
            }
            Op::JumpIfGtIntK { a, k, t } => {
                if int!(a) > k {
                    jump!(t);
                }
            }
            Op::JumpIfGeIntK { a, k, t } => {
                if int!(a) >= k {
                    jump!(t);
                }
            }
            Op::JumpIfEqIntK { a, k, t } => {
                if int!(a) == k {
                    jump!(t);
                }
            }
            Op::JumpIfNeIntK { a, k, t } => {
                if int!(a) != k {
                    jump!(t);
                }
            }
            Op::IncJumpIfLtIntK { a, k, t } => {
                let x = checked!(int!(a).checked_add(1));
                set!(a, x as u64);
                if x < k {
                    jump!(t);
                }
            }
            Op::IncJumpIfLeIntK { a, k, t } => {
                let x = checked!(int!(a).checked_add(1));
                set!(a, x as u64);
                if x <= k {
                    jump!(t);
                }
            }
            Op::DecJumpIfGtIntK { a, k, t } => {
                let x = checked!(int!(a).checked_sub(1));
                set!(a, x as u64);
                if x > k {
                    jump!(t);
                }
            }
            Op::DecJumpIfGeIntK { a, k, t } => {
                let x = checked!(int!(a).checked_sub(1));
                set!(a, x as u64);
                if x >= k {
                    jump!(t);
                }
            }
            Op::IncJumpIfLtInt { a, b, t } => {
                // Read the limit first: it may be the same register.
                let y = int!(b);
                let x = checked!(int!(a).checked_add(1));
                set!(a, x as u64);
                if x < y {
                    jump!(t);
                }
            }
            Op::IncJumpIfLeInt { a, b, t } => {
                // Read the limit first: it may be the same register.
                let y = int!(b);
                let x = checked!(int!(a).checked_add(1));
                set!(a, x as u64);
                if x <= y {
                    jump!(t);
                }
            }
            Op::DecJumpIfGtInt { a, b, t } => {
                // Read the limit first: it may be the same register.
                let y = int!(b);
                let x = checked!(int!(a).checked_sub(1));
                set!(a, x as u64);
                if x > y {
                    jump!(t);
                }
            }
            Op::DecJumpIfGeInt { a, b, t } => {
                // Read the limit first: it may be the same register.
                let y = int!(b);
                let x = checked!(int!(a).checked_sub(1));
                set!(a, x as u64);
                if x >= y {
                    jump!(t);
                }
            }

            Op::Call { function, first, d } => {
                if frames.len() + 1 >= MAX_FRAMES {
                    fail!(CALL_DEPTH);
                }
                // SAFETY: `load` checked that the function exists.
                let callee = unsafe { fast.functions.get_unchecked(function as usize) };
                let new_base = base + first as usize;
                let top = new_base + callee.registers;
                if top > words.len() {
                    let size = top.max(2 * words.len());
                    words.resize(size, 0);
                    strings.resize(size, None);
                    g = words.as_mut_ptr();
                    gs = strings.as_mut_ptr();
                }
                frames.push(Frame { pc, base: base as u32, d });
                pc = callee.code.as_ptr();
                base = new_base;
                // SAFETY: `top <= len` of both files, so the whole window of
                // the called function is inside them.
                unsafe {
                    r = g.add(base);
                    rs = gs.add(base);
                }
            }
            Op::Builtin { b, first, d } => {
                use crate::builtins::{self, Arg, Ret, Ty};
                let entry = &builtins::BUILTINS[b as usize];
                let mut args: [Arg; 3] = [Arg::Int(0); 3];
                for (i, ty) in entry.params.iter().enumerate() {
                    let r = first as usize + i;
                    args[i] = match ty {
                        Ty::Int => Arg::Int(int!(r)),
                        Ty::Float => Arg::Float(float!(r)),
                        Ty::Bool => Arg::Bool(w!(r) != 0),
                        _ => Arg::Str(s!(r).as_str()),
                    };
                }
                let result = builtins::call(b, &args[..entry.params.len()], out);
                match result {
                    Err(message) => fail!(message),
                    Ok(Ret::Int(x)) => set!(d, x as u64),
                    Ok(Ret::Float(x)) => set!(d, x.to_bits()),
                    Ok(Ret::Bool(x)) => set!(d, x as u64),
                    Ok(Ret::Str(x)) => set_str!(d, Some(Rc::new(x))),
                    Ok(Ret::Void) => set!(d, 0),
                }
            }
            Op::CCall { c, first, d } => {
                use crate::builtins::{Arg, Ret, Ty};
                let entry = &program.c_functions[c as usize];
                let mut args: [Arg; gexo_rt::cffi::MAX_PARAMS] = [Arg::Int(0); gexo_rt::cffi::MAX_PARAMS];
                for (i, &ty) in entry.params.iter().enumerate() {
                    let r = first as usize + i;
                    args[i] = match crate::ffi_c::gexo_type(ty) {
                        Ty::Int => Arg::Int(int!(r)),
                        Ty::Float => Arg::Float(float!(r)),
                        Ty::Bool => Arg::Bool(w!(r) != 0),
                        _ => Arg::Str(s!(r).as_str()),
                    };
                }
                match crate::ffi_c::call(entry, &args[..entry.params.len()]) {
                    Err(message) => fail!(message),
                    Ok(Ret::Int(x)) => set!(d, x as u64),
                    Ok(Ret::Float(x)) => set!(d, x.to_bits()),
                    Ok(Ret::Bool(x)) => set!(d, x as u64),
                    Ok(Ret::Str(x)) => set_str!(d, Some(Rc::new(x))),
                    Ok(Ret::Void) => set!(d, 0),
                }
            }
            Op::Return { s, n } => {
                let v = w!(s);
                ret!(n, d => { set!(d, v) });
            }
            Op::ReturnStr { s, n } => {
                // The frame ends, so its register can give up the string.
                let v = unsafe { (*rs.add(s as usize)).take() };
                ret!(n, d => { set_str!(d, v) });
            }
            Op::ReturnBoth { s, n } => {
                let word = w!(s);
                let v = unsafe { (*rs.add(s as usize)).take() };
                ret!(n, d => {
                    set!(d, word);
                    set_str!(d, v);
                });
            }
            Op::ReturnVoid { n } => ret!(n, d => { set!(d, 0) }),

            Op::Print { s, kind, newline } => {
                let end = if newline { "\n" } else { "" };
                match kind {
                    INT => write_out!("{}{}", int!(s), end),
                    FLOAT => write_out!("{}{}", format_float(float!(s)), end),
                    BOOL => write_out!("{}{}", if w!(s) != 0 { "true" } else { "false" }, end),
                    STR => write_out!("{}{}", s!(s), end),
                    ARR => {
                        let mut text = String::new();
                        heap_try!(heap.format(w!(s), &mut text));
                        write_out!("{}{}", text, end)
                    }
                    _ => write_out!("None{}", end),
                }
            }
            Op::PrintlnEmpty => write_out!("\n"),
            Op::Halt => return Ok(()),
            Op::Fail { m } => fail!(program.messages[m as usize].clone()),
            Op::Unreachable => fail!("Internal error: unreachable instruction"),

            Op::ArrNew { d, n, kind, inner } => {
                maybe_collect!();
                let h = heap_try!(heap.new_array(kind, inner, int!(n)));
                set!(d, h);
            }
            Op::ArrLit { d, first, count, kind } => {
                maybe_collect!();
                let elems = if kind == gexo_rt::ARR_STR {
                    let mut v = Vec::with_capacity(count as usize);
                    for i in first..first + count {
                        v.push(s!(i).clone());
                    }
                    crate::heap::Elems::Strs(v)
                } else {
                    crate::heap::Elems::Words((first..first + count).map(|i| w!(i)).collect())
                };
                let h = heap.alloc(crate::heap::Array { kind, elems });
                set!(d, h);
            }
            Op::ArrGetWord { d, a, i, kind } => {
                let op = gexo_rt::array_op_name(gexo_rt::array_get_op(kind));
                let v = heap_try!(heap.get_word(w!(a), int!(i), kind, op));
                set!(d, v);
            }
            Op::ArrGetStr { d, a, i } => {
                let v = heap_try!(heap.get_str(w!(a), int!(i), "ARR_GET_STR")).clone();
                set_str!(d, Some(v));
            }
            Op::ArrSetWord { a, i, s, kind } => heap_try!(heap.set_word(w!(a), int!(i), kind, w!(s))),
            Op::ArrSetStr { a, i, s } => {
                let v = s!(s).clone();
                heap_try!(heap.set_str(w!(a), int!(i), v))
            }
            Op::ArrLen { d, a } => {
                let n = heap_try!(heap.len(w!(a)));
                set!(d, n as u64);
            }
            Op::ArrPushWord { a, s, kind } => {
                maybe_collect!();
                heap_try!(heap.push_word(w!(a), kind, w!(s)))
            }
            Op::ArrPushStr { a, s } => {
                maybe_collect!();
                let v = s!(s).clone();
                heap_try!(heap.push_str(w!(a), v))
            }
            Op::ArrPopWord { d, a, kind } => {
                let op = gexo_rt::array_op_name(7 + gexo_rt::array_get_op(kind));
                let v = heap_try!(heap.pop_word(w!(a), kind, op));
                set!(d, v);
            }
            Op::ObjNew { d, class } => {
                maybe_collect!();
                let h = heap.new_object(class);
                set!(d, h);
            }
            Op::ObjNull { d } => set!(d, crate::heap::NULL),
            Op::ObjGetWord { d, o, class, field, op } => {
                let v = match heap_try!(heap.field(w!(o), class, field, op as i32)) {
                    crate::heap::Field::W(x) | crate::heap::Field::R(x) => *x,
                    crate::heap::Field::S(_) => fail!(broken()),
                };
                set!(d, v);
            }
            Op::ObjGetStr { d, o, class, field } => {
                let v = match heap_try!(heap.field(w!(o), class, field, 3)) {
                    crate::heap::Field::S(x) => x.clone(),
                    _ => fail!(broken()),
                };
                set_str!(d, Some(v));
            }
            Op::ObjSetWord { o, s, class, field } => {
                heap_try!(heap.set_field(w!(o), class, field, crate::heap::Field::W(w!(s))))
            }
            Op::ObjSetRef { o, s, class, field } => {
                heap_try!(heap.set_field(w!(o), class, field, crate::heap::Field::R(w!(s))))
            }
            Op::ObjSetStr { o, s, class, field } => {
                let v = s!(s).clone();
                heap_try!(heap.set_field(w!(o), class, field, crate::heap::Field::S(v)))
            }
            Op::ObjCheck { o, class } => heap_try!(heap.check_object(w!(o), class)),
            Op::ArrPopStr { d, a } => {
                let v = heap_try!(heap.pop_str(w!(a), "ARR_POP_STR"));
                set_str!(d, Some(v));
            }
            Op::Py { d, info } => {
                use crate::ffi_py::{Arg, Ret};
                let info = &program.py[info as usize];
                let mut args: Vec<Arg> = Vec::with_capacity(info.args.len());
                for &(r, code) in &info.args {
                    args.push(if code == gexo_rt::PY_T_STR { Arg::Str(s!(r).as_str()) } else { Arg::Word(w!(r)) });
                }
                let result = crate::ffi_py::exec(program, info, &args, heap, out);
                drop(args);
                match heap_try!(result) {
                    Ret::Word(v) => set!(d, v),
                    Ret::Str(x) => set_str!(d, Some(Rc::new(x))),
                    Ret::Obj(o) => {
                        maybe_collect!();
                        let h = heap.alloc_py(o);
                        set!(d, h);
                    }
                }
            }
        }
    }
}
