//! C functions in compiled code (`C_CALL`, see `crate::ffi_c`): a direct
//! call through the function's address with its exact C signature, so
//! Cranelift follows the platform's calling convention (System V, Windows
//! x64, AArch64 / Apple).
//!
//! Each C function gets two data objects: its description in read-only data
//! (`symbol\0library\0file\0...\0\0`, see `gexo_rt::ffi::c_calls`) and a
//! writable 8-byte slot for its address. A call loads the slot; while it is
//! 0 (the first call) the runtime's `gx_c_sym` looks the function up with
//! `dlopen` / `LoadLibraryA` and fills the slot, or stops the program with a
//! runtime error (library or function missing). So executables have no
//! link-time dependency on the library.
//!
//! Arguments: ints are range-checked and narrowed to their C size (an error
//! calls `gx_c_arg_error`), strings are passed as NUL-terminated copies
//! (`gx_c_cstr`, freed after the call), a returned `char *` is copied into
//! a new Gexo string (`gx_c_str`).

use std::collections::HashMap;

use cranelift_codegen::ir::condcodes::IntCC;
use cranelift_codegen::ir::{types, AbiParam, InstBuilder, MemFlagsData, TrapCode, Type, Value};
use cranelift_module::{DataDescription, DataId, FuncId, Module};
use gexo_rt::cffi::CType;

use super::{import, Class, FnTranslator};
use crate::fast::{FastProgram, Op};
use crate::{Instr, Program, Reg, NO_REGISTER};

/// The runtime helpers and each called C function's data.
pub(super) struct CShared {
    sym: Option<FuncId>,
    cstr: Option<FuncId>,
    free: Option<FuncId>,
    str_from: Option<FuncId>,
    arg_error: Option<FuncId>,
    ret_error: Option<FuncId>,
    /// C function index -> (description, address slot).
    data: HashMap<u16, (DataId, DataId)>,
}

/// Declares what the program's C calls need (nothing if it makes none).
pub(super) fn declare<M: Module>(m: &mut M, program: &Program, fast: &FastProgram, ptr: Type) -> Result<CShared, String> {
    let mut shared =
        CShared { sym: None, cstr: None, free: None, str_from: None, arg_error: None, ret_error: None, data: HashMap::new() };
    let called: Vec<u16> = {
        let mut list: Vec<u16> = fast
            .functions
            .iter()
            .flat_map(|f| f.code.iter())
            .filter_map(|op| if let Op::CCall { c, .. } = *op { Some(c) } else { None })
            .collect();
        list.sort_unstable();
        list.dedup();
        list
    };
    if called.is_empty() {
        return Ok(shared);
    }
    let (i64t, i32t) = (types::I64, types::I32);
    shared.sym = Some(import(m, "gx_c_sym", &[ptr, ptr, i32t, i64t], Some(ptr))?);
    shared.cstr = Some(import(m, "gx_c_cstr", &[ptr, i32t, i64t], Some(ptr))?);
    shared.free = Some(import(m, "gx_c_free", &[ptr], None)?);
    shared.str_from = Some(import(m, "gx_c_str", &[ptr], Some(ptr))?);
    shared.arg_error = Some(import(m, "gx_c_arg_error", &[i64t, i32t, i32t, i64t], None)?);
    shared.ret_error = Some(import(m, "gx_c_ret_error", &[i64t, i32t, i32t, i64t], None)?);
    for c in called {
        let f = &program.c_functions[c as usize];
        let mut bytes = Vec::new();
        for part in [f.symbol.as_str(), f.library.as_str()].into_iter().chain(f.files.iter().map(String::as_str)) {
            bytes.extend_from_slice(part.as_bytes());
            bytes.push(0);
        }
        bytes.push(0);
        let desc = m.declare_anonymous_data(false, false).map_err(|e| e.to_string())?;
        let mut d = DataDescription::new();
        d.define(bytes.into_boxed_slice());
        m.define_data(desc, &d).map_err(|e| e.to_string())?;
        let slot = m.declare_anonymous_data(true, false).map_err(|e| e.to_string())?;
        let mut d = DataDescription::new();
        d.define_zeroinit(8);
        d.set_align(8);
        m.define_data(slot, &d).map_err(|e| e.to_string())?;
        shared.data.insert(c, (desc, slot));
    }
    Ok(shared)
}

/// The Cranelift type of a C type (None: `void`).
fn clif(t: CType, ptr: Type) -> Option<Type> {
    Some(match t {
        CType::Void => return None,
        CType::F32 => types::F32,
        CType::F64 => types::F64,
        CType::Bool => types::I8,
        CType::Str | CType::Ptr => ptr,
        t => match t.bits() {
            8 => types::I8,
            16 => types::I16,
            32 => types::I32,
            _ => types::I64,
        },
    })
}

fn abi(t: CType, ptr: Type) -> Option<AbiParam> {
    let ty = clif(t, ptr)?;
    let p = AbiParam::new(ty);
    Some(if t == CType::Bool || (t.is_int() && t.bits() < 64 && !t.signed()) {
        p.uext()
    } else if t.is_int() && t.bits() < 64 {
        p.sext()
    } else {
        p
    })
}

/// The Gexo register class of a C type's value.
fn class(t: CType) -> Class {
    match t {
        CType::F32 | CType::F64 => Class::F,
        CType::Bool => Class::B,
        CType::Str => Class::S,
        _ => Class::W,
    }
}

impl<M: Module> FnTranslator<'_, M> {
    /// Stops with `error(value, t, site, depth)` (which never returns) when
    /// `bad` is non-zero.
    fn c_error_if(&mut self, bad: Value, error: FuncId, value: Value, t: CType) {
        let err = self.b.create_block();
        self.b.set_cold_block(err);
        let cont = self.b.create_block();
        self.b.ins().brif(bad, err, &[], cont, &[]);
        self.b.switch_to_block(err);
        let kind = self.b.ins().iconst(types::I32, t as i64);
        let site = self.b.ins().iconst(types::I32, self.site as i64);
        self.call(error, &[value, kind, site, self.depth]);
        self.b.ins().trap(TrapCode::unwrap_user(1));
        self.b.switch_to_block(cont);
    }

    /// `C_CALL` of C function `c` with its arguments in `first ..`.
    pub(super) fn c_call(&mut self, instr: &Instr, c: u16, first: Reg) -> Result<(), String> {
        let Instr::CCall { d, .. } = *instr else { unreachable!() };
        let s = self.s;
        let cs = &s.c;
        let entry = &s.program.c_functions[c as usize];
        let ptr = s.ptr;
        let (desc, slot) = cs.data[&c];
        let site = self.b.ins().iconst(types::I32, self.site as i64);

        // The arguments.
        let mut args = Vec::with_capacity(entry.params.len());
        let mut temps = Vec::new();
        for (i, &t) in entry.params.iter().enumerate() {
            let r = first + i as Reg;
            let v = match t {
                CType::F64 => self.get(r, Class::F),
                CType::F32 => {
                    let x = self.get(r, Class::F);
                    self.b.ins().fdemote(types::F32, x)
                }
                CType::Bool => self.get(r, Class::B),
                CType::Str => {
                    let text = self.get(r, Class::S);
                    let p = self.call1(cs.cstr.unwrap(), &[text, site, self.depth]);
                    temps.push(p);
                    p
                }
                CType::Ptr => self.get(r, Class::W),
                t => {
                    let v = self.get(r, Class::W);
                    let bits = t.bits();
                    if bits < 64 {
                        let narrow = clif(t, ptr).unwrap();
                        let low = self.b.ins().ireduce(narrow, v);
                        let back = if t.signed() { self.b.ins().sextend(types::I64, low) } else { self.b.ins().uextend(types::I64, low) };
                        let bad = self.b.ins().icmp(IntCC::NotEqual, back, v);
                        self.c_error_if(bad, cs.arg_error.unwrap(), v, t);
                        low
                    } else {
                        if !t.signed() {
                            let bad = self.b.ins().icmp_imm_s(IntCC::SignedLessThan, v, 0);
                            self.c_error_if(bad, cs.arg_error.unwrap(), v, t);
                        }
                        v
                    }
                }
            };
            args.push(v);
        }

        // The address: from the slot, or looked up at the first call.
        let slot_addr = self.data(slot);
        let cached = self.b.ins().load(ptr, MemFlagsData::trusted(), slot_addr, 0);
        let lookup = self.b.create_block();
        self.b.set_cold_block(lookup);
        let join = self.b.create_block();
        self.b.append_block_param(join, ptr);
        self.b.ins().brif(cached, join, &[cached.into()], lookup, &[]);
        self.b.switch_to_block(lookup);
        let desc_addr = self.data(desc);
        let found = self.call1(cs.sym.unwrap(), &[desc_addr, slot_addr, site, self.depth]);
        self.b.ins().jump(join, &[found.into()]);
        self.b.switch_to_block(join);
        let address = self.b.block_params(join)[0];

        let mut sig = self.m.make_signature();
        sig.params.extend(entry.params.iter().filter_map(|&t| abi(t, ptr)));
        sig.returns.extend(abi(entry.result, ptr));
        let sigref = self.b.import_signature(sig);
        let call = self.b.ins().call_indirect(sigref, address, &args);
        let raw = self.b.inst_results(call).first().copied();
        for p in temps {
            self.call(cs.free.unwrap(), &[p]);
        }

        // The result, as a Gexo value.
        let Some(raw) = raw else {
            return Ok(());
        };
        let t = entry.result;
        let value = match t {
            CType::F64 | CType::Ptr => raw,
            CType::F32 => self.b.ins().fpromote(types::F64, raw),
            CType::Bool => self.b.ins().icmp_imm_s(IntCC::NotEqual, raw, 0),
            CType::Str => self.call1(cs.str_from.unwrap(), &[raw]),
            t if t.bits() < 64 => {
                if t.signed() {
                    self.b.ins().sextend(types::I64, raw)
                } else {
                    self.b.ins().uextend(types::I64, raw)
                }
            }
            t => {
                if !t.signed() {
                    let bad = self.b.ins().icmp_imm_s(IntCC::SignedLessThan, raw, 0);
                    self.c_error_if(bad, cs.ret_error.unwrap(), raw, t);
                }
                raw
            }
        };
        let c = class(t);
        if d != NO_REGISTER {
            self.set(d, c, value);
        } else if c == Class::S {
            self.call(s.rt.decref, &[value]);
        }
        Ok(())
    }
}
