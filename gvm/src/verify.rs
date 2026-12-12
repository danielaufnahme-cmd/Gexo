//! The type checker for loaded bytecode.
//!
//! Typed instructions like `ADD_INT` must get ints. Code from the Gexo
//! compiler always does, but a hand-written .gxb file might not. This checker
//! proves, before the program runs, that every typed instruction can only ever
//! see the type it needs. If it can prove that for the whole program,
//! `fast::lower` uses the types found here to make typed instructions for
//! the fast main loop, where registers are plain 8-byte words with no type
//! tag (`fast.rs`). If not, the GVM runs the checked loop, which checks every
//! value (`execute_checked` in main.rs).
//!
//! Memory safety does not depend on this checker: the fast loop keeps
//! strings in their own register file, so a mistake here could only give a
//! wrong value, never a dangling string. Its unit tests and a fuzz test are
//! in tests.rs.
//!
//! How: for every instruction it works out which types each register could
//! hold when that instruction runs ("register 3 is an int, register 4 an int
//! or a string"). It follows every jump and every call until nothing changes.
//! For calls it keeps a summary per function: which types each parameter can
//! get and which types it can return. Globals get one summary each: every type
//! any code ever stores in them.

use crate::{Instr, Program, Reg, NO_REGISTER};

// A set of types, one bit each.
pub const INT: u8 = 1;
pub const FLOAT: u8 = 2;
pub const BOOL: u8 = 4;
pub const STR: u8 = 8;
pub const NULL: u8 = 16;
pub const UNDEFINED: u8 = 32;
/// A reference: an array (of any element kind: the heap and compiled code
/// check the kind of every element they read or write), an object (they
/// check its class) or `null`.
pub const ARR: u8 = 64;
pub const ANY: u8 = 127;

/// The type of a value read from an array of `kind` (`gexo_rt::ARR_*`).
pub fn element_type(kind: u8) -> u8 {
    match kind {
        gexo_rt::ARR_INT => INT,
        gexo_rt::ARR_FLOAT => FLOAT,
        gexo_rt::ARR_BOOL => BOOL,
        gexo_rt::ARR_STR => STR,
        _ => ARR,
    }
}

/// Beyond this many (instruction x register) entries, summed over all
/// functions, the check is skipped and the program just runs with all type
/// checks on.
const MAX_WORK: usize = 20_000_000;

#[derive(Clone, PartialEq)]
pub struct Summary {
    /// Types each parameter of each function can get.
    pub params: Vec<Vec<u8>>,
    /// Types each function can return (`NULL` for `RETURN` with no value).
    pub returns: Vec<u8>,
    /// Types any code ever stores in each global.
    pub globals: Vec<u8>,
    /// Functions that can run at all.
    pub called: Vec<bool>,
}

/// What the checker found out about a well-typed program.
pub struct Analysis {
    pub summary: Summary,
    /// For each function and instruction: the types each register can hold
    /// when that instruction runs. `None`: the instruction never runs.
    pub states: Vec<Vec<Option<Vec<u8>>>>,
    /// True if no global can ever be read while it is undefined: every
    /// `GET_GLOBAL`, and every call out of `<main>`, sees all globals set.
    pub globals_always_set: bool,
}

/// The type set of a builtin's argument or result type.
pub fn type_bits(ty: crate::builtins::Ty) -> u8 {
    use crate::builtins::Ty;
    match ty {
        Ty::Int => INT,
        Ty::Float => FLOAT,
        Ty::Bool => BOOL,
        Ty::Str => STR,
        Ty::Void => NULL,
    }
}

/// Checks the types of the whole program. `None` if some typed instruction
/// might get a wrong type (or the program is too big to check).
pub fn analyze(program: &Program) -> Option<Analysis> {
    let work: usize = program
        .functions
        .iter()
        .map(|f| f.code.len().saturating_mul(f.registers.max(1)))
        .fold(0, usize::saturating_add);
    if work > MAX_WORK {
        return None;
    }
    let count = program.functions.len();
    let mut summary = Summary {
        params: program.functions.iter().map(|f| vec![0; f.params]).collect(),
        returns: vec![0; count],
        // Types stored in each global by code other than the instruction
        // being looked at. <main> itself starts with them undefined.
        globals: vec![0; program.globals],
        called: vec![false; count],
    };
    summary.called[program.main] = true;
    let mut states = vec![Vec::new(); count];
    loop {
        let before = summary.clone();
        let mut ok = true;
        let mut globals_set = true;
        for function in 0..count {
            if summary.called[function] {
                let (good, set, function_states) = check_function(program, function, &mut summary);
                ok &= good;
                globals_set &= set;
                states[function] = function_states;
            }
        }
        // Done when a whole round changed nothing: then every function was
        // checked with the final summaries.
        if summary == before {
            if !ok {
                return None;
            }
            let globals_always_set = globals_set && summary.globals.iter().all(|t| t & UNDEFINED == 0);
            return Some(Analysis { summary, states, globals_always_set });
        }
    }
}

/// Follows one function's code. Returns (no typed instruction can get a wrong
/// type, no global is read while it may be undefined, the types at each
/// instruction).
fn check_function(program: &Program, function: usize, summary: &mut Summary) -> (bool, bool, Vec<Option<Vec<u8>>>) {
    let f = &program.functions[function];
    let is_main = function == program.main;
    let globals = if is_main { program.globals } else { 0 };

    let mut entry = vec![UNDEFINED; f.registers];
    entry[..f.params].copy_from_slice(&summary.params[function]);
    let mut states: Vec<Option<Vec<u8>>> = vec![None; f.code.len()];
    states[0] = Some(entry);
    let mut work = vec![0usize];
    let mut ok = true;
    let mut globals_set = true;

    while let Some(ip) = work.pop() {
        let mut state = states[ip].clone().unwrap();
        let mut need = |register: Reg, types: u8, state: &[u8]| {
            if state[register as usize] & !types != 0 {
                ok = false;
            }
        };
        let mut write: Option<(Reg, u8)> = None;
        // Where control can go next: the next instruction and/or a jump target.
        let mut next = true;
        let mut jump: Option<u32> = None;

        match f.code[ip] {
            Instr::Move { d, s } => write = Some((d, state[s as usize])),
            Instr::LoadInt { d, .. } => write = Some((d, INT)),
            Instr::LoadFloat { d, .. } => write = Some((d, FLOAT)),
            Instr::LoadBool { d, .. } => write = Some((d, BOOL)),
            Instr::LoadStr { d, .. } => write = Some((d, STR)),
            Instr::LoadNull { d } => write = Some((d, NULL)),
            // Reading an undefined global stops the program.
            Instr::GetGlobal { d, g } => {
                if is_main && state[g as usize] & UNDEFINED != 0 {
                    globals_set = false;
                }
                write = Some((d, summary.globals[g as usize] & !UNDEFINED));
            }
            Instr::SetGlobal { g, s } => {
                summary.globals[g as usize] |= state[s as usize];
                if is_main {
                    state[g as usize] = state[s as usize];
                }
            }

            Instr::AddInt { d, a, b }
            | Instr::SubInt { d, a, b }
            | Instr::MulInt { d, a, b }
            | Instr::DivInt { d, a, b }
            | Instr::ModInt { d, a, b } => {
                need(a, INT, &state);
                need(b, INT, &state);
                write = Some((d, INT));
            }
            Instr::AddIntK { d, a, .. }
            | Instr::SubIntK { d, a, .. }
            | Instr::MulIntK { d, a, .. }
            | Instr::DivIntK { d, a, .. }
            | Instr::ModIntK { d, a, .. }
            | Instr::NegInt { d, s: a } => {
                need(a, INT, &state);
                write = Some((d, INT));
            }
            Instr::AddFloat { d, a, b }
            | Instr::SubFloat { d, a, b }
            | Instr::MulFloat { d, a, b }
            | Instr::DivFloat { d, a, b }
            | Instr::ModFloat { d, a, b } => {
                need(a, FLOAT, &state);
                need(b, FLOAT, &state);
                write = Some((d, FLOAT));
            }
            Instr::AddFloatK { d, a, .. }
            | Instr::SubFloatK { d, a, .. }
            | Instr::MulFloatK { d, a, .. }
            | Instr::DivFloatK { d, a, .. }
            | Instr::RSubFloatK { d, a, .. }
            | Instr::RDivFloatK { d, a, .. }
            | Instr::NegFloat { d, s: a } => {
                need(a, FLOAT, &state);
                write = Some((d, FLOAT));
            }
            Instr::IntToFloat { d, s } => {
                need(s, INT, &state);
                write = Some((d, FLOAT));
            }
            Instr::IntToChar { d, s } => {
                need(s, INT, &state);
                write = Some((d, INT));
            }
            Instr::CharToString { d, s } => {
                need(s, INT, &state);
                write = Some((d, STR));
            }
            Instr::Concat { d, a, b } => {
                need(a, STR, &state);
                need(b, STR, &state);
                write = Some((d, STR));
            }
            Instr::ConcatK { d, a, .. } => {
                need(a, STR, &state);
                write = Some((d, STR));
            }
            Instr::Not { d, .. } | Instr::Eq { d, .. } | Instr::Ne { d, .. } => write = Some((d, BOOL)),
            Instr::LtInt { d, a, b }
            | Instr::LeInt { d, a, b }
            | Instr::EqInt { d, a, b }
            | Instr::NeInt { d, a, b } => {
                need(a, INT, &state);
                need(b, INT, &state);
                write = Some((d, BOOL));
            }
            Instr::LtFloat { d, a, b }
            | Instr::LeFloat { d, a, b }
            | Instr::EqFloat { d, a, b }
            | Instr::NeFloat { d, a, b } => {
                need(a, FLOAT, &state);
                need(b, FLOAT, &state);
                write = Some((d, BOOL));
            }

            Instr::Jump { t } => {
                next = false;
                jump = Some(t);
            }
            Instr::JumpIfTrue { t, .. } | Instr::JumpIfFalse { t, .. } => jump = Some(t),
            Instr::JumpIfLtInt { a, b, t }
            | Instr::JumpIfLeInt { a, b, t }
            | Instr::JumpIfEqInt { a, b, t }
            | Instr::JumpIfNeInt { a, b, t } => {
                need(a, INT, &state);
                need(b, INT, &state);
                jump = Some(t);
            }
            Instr::JumpIfLtIntK { a, t, .. }
            | Instr::JumpIfLeIntK { a, t, .. }
            | Instr::JumpIfGtIntK { a, t, .. }
            | Instr::JumpIfGeIntK { a, t, .. }
            | Instr::JumpIfEqIntK { a, t, .. }
            | Instr::JumpIfNeIntK { a, t, .. } => {
                need(a, INT, &state);
                jump = Some(t);
            }
            Instr::IncJumpIfLtIntK { a, t, .. }
            | Instr::IncJumpIfLeIntK { a, t, .. }
            | Instr::DecJumpIfGtIntK { a, t, .. }
            | Instr::DecJumpIfGeIntK { a, t, .. } => {
                need(a, INT, &state);
                write = Some((a, INT));
                jump = Some(t);
            }
            Instr::IncJumpIfLtInt { a, b, t }
            | Instr::IncJumpIfLeInt { a, b, t }
            | Instr::DecJumpIfGtInt { a, b, t }
            | Instr::DecJumpIfGeInt { a, b, t } => {
                need(a, INT, &state);
                need(b, INT, &state);
                write = Some((a, INT));
                jump = Some(t);
            }

            Instr::Call { function: callee, first, d } => {
                let callee = callee as usize;
                if callee == program.main {
                    // <main> must not be called: its registers are the globals
                    return (false, false, states);
                }
                let first = first as usize;
                if first < globals {
                    // The called function's registers would overlap the
                    // globals; the compiler never does that.
                    return (false, false, states);
                }
                if state[..globals].iter().any(|t| t & UNDEFINED != 0) {
                    globals_set = false;
                }
                summary.called[callee] = true;
                for (i, param) in summary.params[callee].iter_mut().enumerate() {
                    *param |= state[first + i];
                }
                // The called function uses the registers from `first` up.
                for register in state[first..].iter_mut() {
                    *register = ANY;
                }
                // It may have changed any global.
                for g in 0..globals {
                    state[g] |= summary.globals[g];
                }
                if d != NO_REGISTER {
                    write = Some((d, summary.returns[callee]));
                }
            }
            Instr::Builtin { b, first, d } => {
                let entry = &crate::builtins::BUILTINS[b as usize];
                for (i, &ty) in entry.params.iter().enumerate() {
                    need(first + i as Reg, type_bits(ty), &state);
                }
                if d != NO_REGISTER {
                    write = Some((d, type_bits(entry.result)));
                }
            }
            Instr::CCall { c, first, d } => {
                let entry = &program.c_functions[c as usize];
                for (i, &ty) in entry.params.iter().enumerate() {
                    need(first + i as Reg, type_bits(crate::ffi_c::gexo_type(ty)), &state);
                }
                if d != NO_REGISTER {
                    write = Some((d, type_bits(crate::ffi_c::gexo_type(entry.result))));
                }
            }
            Instr::Return { s } => {
                summary.returns[function] |= state[s as usize];
                next = false;
            }
            Instr::ReturnVoid => {
                summary.returns[function] |= NULL;
                next = false;
            }
            Instr::Print { .. } | Instr::Println { .. } | Instr::PrintlnEmpty => {}

            Instr::ArrNew { d, n, .. } => {
                need(n, INT, &state);
                write = Some((d, ARR));
            }
            Instr::ArrLit { d, first, count, kind } => {
                for r in first..first + count {
                    need(r, element_type(kind), &state);
                }
                write = Some((d, ARR));
            }
            Instr::ArrGet { d, a, i, kind } => {
                need(a, ARR, &state);
                need(i, INT, &state);
                write = Some((d, element_type(kind)));
            }
            // The value's type is checked against the array's kind at run
            // time; `fast::lower` needs it to be one known type.
            Instr::ArrSet { a, i, .. } => {
                need(a, ARR, &state);
                need(i, INT, &state);
            }
            Instr::ArrPush { a, .. } => need(a, ARR, &state),
            Instr::ArrLen { d, a } => {
                need(a, ARR, &state);
                write = Some((d, INT));
            }
            Instr::ArrPop { d, a, kind } => {
                need(a, ARR, &state);
                write = Some((d, element_type(kind)));
            }
            // Objects share the type of arrays: a reference (`ARR`). The
            // heap and compiled code check the class of every object used.
            Instr::ObjNew { d, .. } | Instr::ObjNull { d } => write = Some((d, ARR)),
            Instr::ObjGet { d, o, kind, .. } => {
                need(o, ARR, &state);
                write = Some((d, element_type(kind)));
            }
            Instr::ObjSet { o, s, kind, .. } => {
                need(o, ARR, &state);
                need(s, element_type(kind), &state);
            }
            Instr::ObjCheck { o, .. } => need(o, ARR, &state),
            Instr::Py { d, info } => {
                let info = &program.py[info as usize];
                for &(r, code) in &info.args {
                    need(r, crate::ffi_py::type_bits(code), &state);
                }
                if d != NO_REGISTER {
                    write = Some((d, crate::ffi_py::type_bits(info.ret)));
                }
            }
            Instr::Halt | Instr::Fail { .. } => next = false,
        }

        if let Some((d, types)) = write {
            state[d as usize] = types;
            if (d as usize) < globals {
                summary.globals[d as usize] |= types;
            }
        }
        let targets = [if next { Some(ip + 1) } else { None }, jump.map(|t| t as usize)];
        for target in targets.into_iter().flatten() {
            let changed = match &mut states[target] {
                Some(old) => {
                    let mut changed = false;
                    for (o, n) in old.iter_mut().zip(&state) {
                        if *o | n != *o {
                            *o |= n;
                            changed = true;
                        }
                    }
                    changed
                }
                slot => {
                    *slot = Some(state.clone());
                    true
                }
            };
            if changed {
                work.push(target);
            }
        }
    }
    (ok, globals_set, states)
}
