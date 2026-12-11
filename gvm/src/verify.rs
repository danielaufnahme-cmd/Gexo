//! The type checker for loaded bytecode.
//!
//! Typed instructions like `ADD_INT` must get ints. Code from the Gexo
//! compiler always does, but a hand-written .gxb file might not. This checker
//! proves, before the program runs, that every typed instruction can only ever
//! see the type it needs. If it can prove that for the whole program, the GVM
//! runs a version of its main loop that skips the type checks (about 10-15%
//! faster). If not, it runs the normal loop, which checks every value.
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
pub const ANY: u8 = 63;

/// Beyond this many (instruction x register) entries the check is skipped
/// and the program just runs with all type checks on.
const MAX_WORK: usize = 20_000_000;

#[derive(Clone, PartialEq)]
struct Summary {
    params: Vec<Vec<u8>>,
    returns: Vec<u8>,
    globals: Vec<u8>,
    called: Vec<bool>,
}

/// True if no typed instruction of the program can get a wrong type.
pub fn is_well_typed(program: &Program) -> bool {
    for f in &program.functions {
        if f.code.len().saturating_mul(f.registers.max(1)) > MAX_WORK {
            return false;
        }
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
    loop {
        let before = summary.clone();
        let mut ok = true;
        for function in 0..count {
            if summary.called[function] {
                ok &= check_function(program, function, &mut summary);
            }
        }
        // Done when a whole round changed nothing: then every function was
        // checked with the final summaries.
        if summary == before {
            return ok;
        }
    }
}

/// Follows one function's code. Returns false if a typed instruction could
/// get a wrong type.
fn check_function(program: &Program, function: usize, summary: &mut Summary) -> bool {
    let f = &program.functions[function];
    let is_main = function == program.main;
    let globals = if is_main { program.globals } else { 0 };

    let mut entry = vec![UNDEFINED; f.registers];
    entry[..f.params].copy_from_slice(&summary.params[function]);
    let mut states: Vec<Option<Vec<u8>>> = vec![None; f.code.len()];
    states[0] = Some(entry);
    let mut work = vec![0usize];
    let mut ok = true;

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
            Instr::GetGlobal { d, g } => write = Some((d, summary.globals[g as usize] & !UNDEFINED)),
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
                    return false; // <main> must not be called: its registers are the globals
                }
                let first = first as usize;
                if first < globals {
                    // The called function's registers would overlap the
                    // globals; the compiler never does that.
                    return false;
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
            Instr::Return { s } => {
                summary.returns[function] |= state[s as usize];
                next = false;
            }
            Instr::ReturnVoid => {
                summary.returns[function] |= NULL;
                next = false;
            }
            Instr::Print { .. } | Instr::Println { .. } | Instr::PrintlnEmpty => {}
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
    ok
}
