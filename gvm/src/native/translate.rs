//! GVM program -> Cranelift IR. Generic over `cranelift_module::Module`, so
//! the same code feeds the JIT (`JITModule`) and the native-executable
//! writer (`ObjectModule`).
//!
//! The input is what the fast interpreter runs: the loaded `Program`, the
//! types `verify` found for every register at every instruction, and the
//! typed `Op`s from `fast::lower` (which also decides which programs are
//! typed well enough: `translate` refuses the rest, and the GVM then runs
//! them in an interpreter).
//!
//! Calling convention of every compiled Gexo function (the host's default C
//! convention, so Rust can call `<main>` as `extern "C" fn(i64)`):
//!
//! ```text
//! fn(depth: i64, parameter values...) -> return values
//! ```
//!
//! `depth` is the number of active Gexo frames including this one (`<main>`
//! gets 1). Every function checks `depth > 1000` on entry, which is exactly
//! the GVM's limit (`MAX_FRAMES`). The GVM's register windows do not exist
//! here: arguments are call arguments, the result is the return value.
//!
//! Values: a register can hold values of several types over its life (and
//! verify may only know "int or float" at a `MOVE`). So each register has
//! one Cranelift variable per class of value it ever holds:
//!
//! | class | types        | Cranelift |
//! |-------|--------------|-----------|
//! | W     | int, nothing | `i64` (nothing is 0) |
//! | B     | bool         | `i8` (0 or 1) |
//! | F     | float        | `f64` |
//! | S     | string       | pointer to a refcounted `GxStr` (null = never written) |
//! | A     | array, object, `null` | pointer to a `GxArr` (runtime `array.rs`, `object.rs`; a null pointer = never written) |
//!
//! An instruction that copies a value without knowing its exact type (`MOVE`,
//! `RETURN`, globals, parameters) copies every class the type set allows.
//! Typed instructions only ever read the class `verify` proved. Like the
//! fast loop's string file, an S variable always holds either null or one
//! owned reference: writing a non-string leaves it alone, writing a string
//! releases the old one, and a return releases them all.
//!
//! Globals are `<main>`'s first registers. In `<main>` they are ordinary
//! variables; around each call `<main>` stores them into the writable data
//! object `gx_globals` (32 bytes per global: one 8-byte slot per class) and
//! loads them back afterwards, because only called functions can see them
//! there. Ownership of a string global moves with it into the slot and back.
//!
//! Arrays are garbage collected (runtime `array.rs`). Roots in compiled
//! code: a function whose registers may hold arrays pushes a shadow-stack
//! frame (a stack slot `[prev, count, one slot per array register]`) onto
//! `gx_shadow_top` on entry and pops it on return, and every write of an A
//! variable is also stored into its slot. So whenever a call might collect,
//! the slots hold every array a running function still has. `<main>`
//! registers the A slots of `gx_globals` as roots too. Element reads and
//! writes are inline (kind check, bounds check, load/store); allocation,
//! `push`, `pop` and printing call the runtime.
//!
//! Objects are A values too (a `GxArr` of kind `ARR_OBJ`, the same roots
//! and collector). Each class is a read-only data object laid out as the
//! runtime reads it (`gexo_rt::CLASS_KINDS_OFFSET`); a field read or write
//! compares the object's class pointer with the expected class's address
//! (which also catches `null`, the runtime's `gx_null_obj`, and arrays)
//! and then loads or stores the slot inline.
//!
//! Errors: a cold block per failing instruction calls the runtime's
//! `gx_error(code, site, depth)`, which prints `Runtime error: ...` after
//! the output so far and exits 1. Nothing unwinds through compiled code.
//! `site` is the instruction's program-wide id (`Program::site_id`). Before
//! every call a function stores the call's site into
//! `gx_call_sites[depth]` (one store), so the error can name the calls
//! that led to it.

use std::collections::HashMap;

// Python instructions (`PY_*`).
#[path = "translate_py.rs"]
mod translate_py;

use cranelift_codegen::ir::condcodes::{FloatCC, IntCC};
use cranelift_codegen::ir::{
    types, AbiParam, Block, FuncRef, InstBuilder, MemFlagsData, Signature, StackSlotData, StackSlotKind, TrapCode, Type, Value,
};
use cranelift_frontend::{FunctionBuilder, FunctionBuilderContext, Variable};
use cranelift_module::{DataDescription, DataId, FuncId, Linkage, Module};

use crate::fast::{self, Op};
use crate::verify::{Analysis, ARR, BOOL, FLOAT, INT, NULL, STR};
use crate::{Instr, Program, Reg, MAX_FRAMES, NO_REGISTER};
// C functions (`C_CALL`).
#[path = "c_calls.rs"]
mod c_calls;

use gexo_rt::{
    ARR_BOOL, ARR_CLASS_OFFSET, ARR_DATA_OFFSET, ARR_FLOAT, ARR_INT, ARR_KIND_OFFSET, ARR_LEN_OFFSET, ARR_STR, CLASS_CHAR,
    ERR_CALL_DEPTH, ERR_DIV_ZERO, ERR_INVALID_CHAR, ERR_OVERFLOW, IMMORTAL, NO_SITE,
};

/// The class of a value: which Cranelift variable of a register holds it.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Class {
    W = 0,
    B = 1,
    F = 2,
    S = 3,
    A = 4,
}

const CLASSES: [Class; 5] = [Class::W, Class::B, Class::F, Class::S, Class::A];
/// Number of classes: a register has up to this many variables.
const NCLASSES: usize = 5;

/// The classes a value of these types can be in, in a fixed order.
fn classes(types: u8) -> impl Iterator<Item = Class> {
    CLASSES.into_iter().filter(move |c| {
        types
            & match c {
                Class::W => INT | NULL,
                Class::B => BOOL,
                Class::F => FLOAT,
                Class::S => STR,
                Class::A => ARR,
            }
            != 0
    })
}

fn has(types: u8, class: Class) -> bool {
    classes(types).any(|c| c == class)
}

/// Bytes per global in `gx_globals`: one slot per class.
const GLOBAL_SIZE: i32 = 40;

/// Runtime functions declared in one module.
struct Rt {
    print_int: FuncId,
    print_float: FuncId,
    print_bool: FuncId,
    print_str: FuncId,
    print_none: FuncId,
    print_newline: FuncId,
    incref: FuncId,
    decref: FuncId,
    concat: FuncId,
    append: FuncId,
    str_eq: FuncId,
    str_from_char: FuncId,
    float_mod: FuncId,
    error: FuncId,
    error_str: FuncId,
    exit: FuncId,
    arr_new: FuncId,
    arr_lit: FuncId,
    arr_push: FuncId,
    arr_pop: FuncId,
    arr_print: FuncId,
    arr_globals: FuncId,
    arr_index_error: FuncId,
    arr_kind_error: FuncId,
    obj_new: FuncId,
    obj_error: FuncId,
    /// `gx_null_obj`, the `null` object.
    null_obj: DataId,
    /// `gx_shadow_top`, the innermost shadow-stack frame.
    shadow_top: DataId,
    /// `gx_call_sites`, the runtime's table of call sites per depth.
    call_sites: DataId,
}

/// The result of translating a program into a module.
pub struct Translated {
    pub main: FuncId,
    /// Declared runtime start/finish (used by the AOT `main` wrapper).
    pub rt_start: FuncId,
    pub rt_finish: FuncId,
}

fn import<M: Module>(m: &mut M, name: &str, params: &[Type], ret: Option<Type>) -> Result<FuncId, String> {
    let mut sig = m.make_signature();
    sig.params.extend(params.iter().map(|t| AbiParam::new(*t)));
    sig.returns.extend(ret.map(AbiParam::new));
    m.declare_function(name, Linkage::Import, &sig).map_err(|e| e.to_string())
}

/// Why `program` cannot be compiled, or `Ok` with its typed instructions.
pub fn check(program: &Program, analysis: &Analysis) -> Result<fast::FastProgram, String> {
    if !analysis.globals_always_set {
        return Err("a global variable may be read before it is set".into());
    }
    fast::lower(program, analysis).ok_or_else(|| "some values do not have one known type".to_string())
}

/// An immortal `GxStr` literal in read-only data.
fn literal<M: Module>(m: &mut M, text: &str) -> Result<DataId, String> {
    let id = m.declare_anonymous_data(false, false).map_err(|e| e.to_string())?;
    let mut bytes = Vec::with_capacity(24 + text.len());
    bytes.extend_from_slice(&IMMORTAL.to_ne_bytes());
    bytes.extend_from_slice(&(text.len() as i64).to_ne_bytes());
    bytes.extend_from_slice(&(text.len() as i64).to_ne_bytes());
    bytes.extend_from_slice(text.as_bytes());
    let mut desc = DataDescription::new();
    desc.define(bytes.into_boxed_slice());
    desc.set_align(8);
    m.define_data(id, &desc).map_err(|e| e.to_string())?;
    Ok(id)
}

/// A class as the runtime reads it (see `gexo_rt::CLASS_KINDS_OFFSET`), in
/// read-only data. Its address is the class's identity.
fn class_data<M: Module>(m: &mut M, class: &crate::ClassInfo) -> Result<DataId, String> {
    let id = m.declare_anonymous_data(false, false).map_err(|e| e.to_string())?;
    let mut bytes = Vec::new();
    bytes.extend_from_slice(&(class.fields.len() as u32).to_ne_bytes());
    bytes.extend_from_slice(&(class.name.len() as u32).to_ne_bytes());
    for f in &class.fields {
        bytes.push(f.kind | if f.chars { CLASS_CHAR } else { 0 });
    }
    bytes.extend_from_slice(class.name.as_bytes());
    for f in &class.fields {
        bytes.extend_from_slice(&(f.name.len() as u32).to_ne_bytes());
        bytes.extend_from_slice(f.name.as_bytes());
    }
    let mut desc = DataDescription::new();
    desc.define(bytes.into_boxed_slice());
    desc.set_align(8);
    m.define_data(id, &desc).map_err(|e| e.to_string())?;
    Ok(id)
}

/// Translates every function of `program` that can run into `module`
/// (declares and defines them). The caller then finalizes (JIT) or emits
/// (AOT).
pub fn translate<M: Module>(module: &mut M, program: &Program, analysis: &Analysis) -> Result<Translated, String> {
    let fast = check(program, analysis)?;
    let ptr = module.target_config().pointer_type();
    let (i64t, i32t, f64t, i8t) = (types::I64, types::I32, types::F64, types::I8);
    let rt = Rt {
        print_int: import(module, "gx_print_int", &[i64t, i32t], None)?,
        print_float: import(module, "gx_print_float", &[f64t, i32t], None)?,
        print_bool: import(module, "gx_print_bool", &[i8t, i32t], None)?,
        print_str: import(module, "gx_print_str", &[ptr, i32t], None)?,
        print_none: import(module, "gx_print_none", &[i32t], None)?,
        print_newline: import(module, "gx_print_newline", &[], None)?,
        incref: import(module, "gx_str_incref", &[ptr], None)?,
        decref: import(module, "gx_str_decref", &[ptr], None)?,
        concat: import(module, "gx_str_concat", &[ptr, ptr], Some(ptr))?,
        append: import(module, "gx_str_append", &[ptr, ptr], Some(ptr))?,
        str_eq: import(module, "gx_str_eq", &[ptr, ptr], Some(i8t))?,
        str_from_char: import(module, "gx_str_from_char", &[i64t], Some(ptr))?,
        float_mod: import(module, "gx_float_mod", &[f64t, f64t], Some(f64t))?,
        error: import(module, "gx_error", &[i32t, i32t, i64t], None)?,
        error_str: import(module, "gx_error_str", &[ptr, i32t, i64t], None)?,
        exit: import(module, "gx_exit", &[], None)?,
        arr_new: import(module, "gx_arr_new", &[i64t, i64t, i64t, i32t, i64t], Some(ptr))?,
        arr_lit: import(module, "gx_arr_lit", &[i64t, i64t, ptr], Some(ptr))?,
        arr_push: import(module, "gx_arr_push", &[ptr, i64t, i64t, i32t, i64t], None)?,
        arr_pop: import(module, "gx_arr_pop", &[ptr, i64t, i32t, i64t], Some(i64t))?,
        arr_print: import(module, "gx_arr_print", &[ptr, i32t], None)?,
        arr_globals: import(module, "gx_arr_globals", &[ptr, i64t, i64t], None)?,
        arr_index_error: import(module, "gx_arr_index_error", &[i64t, i64t, i32t, i64t], None)?,
        arr_kind_error: import(module, "gx_arr_kind_error", &[i32t, i32t, i64t], None)?,
        obj_new: import(module, "gx_obj_new", &[ptr], Some(ptr))?,
        obj_error: import(module, "gx_obj_error", &[ptr, i32t, i32t, i64t], None)?,
        null_obj: module.declare_data("gx_null_obj", Linkage::Import, false, false).map_err(|e| e.to_string())?,
        shadow_top: module
            .declare_data("gx_shadow_top", Linkage::Import, true, false)
            .map_err(|e| e.to_string())?,
        call_sites: module
            .declare_data("gx_call_sites", Linkage::Import, true, false)
            .map_err(|e| e.to_string())?,
    };
    let rt_start = import(module, "gx_rt_start", &[], None)?;
    let rt_finish = import(module, "gx_rt_finish", &[], None)?;

    // Declare every function that can run first, so calls can go forward.
    let summary = &analysis.summary;
    let mut ids: Vec<Option<FuncId>> = Vec::new();
    let mut sigs: Vec<Option<Signature>> = Vec::new();
    for (i, f) in program.functions.iter().enumerate() {
        if !summary.called[i] {
            ids.push(None);
            sigs.push(None);
            continue;
        }
        let mut sig = module.make_signature();
        sig.params.push(AbiParam::new(types::I64)); // depth
        if i != program.main {
            for &t in &summary.params[i] {
                sig.params.extend(classes(t).map(|c| AbiParam::new(clif_type(c, ptr))));
            }
            sig.returns.extend(classes(summary.returns[i]).map(|c| AbiParam::new(clif_type(c, ptr))));
        }
        let name = format!("gx_fn{}_{}", i, f.name.replace(|c: char| !c.is_ascii_alphanumeric(), "_"));
        ids.push(Some(module.declare_function(&name, Linkage::Local, &sig).map_err(|e| e.to_string())?));
        sigs.push(Some(sig));
    }

    // String literals, one immortal GxStr each.
    let mut strings: HashMap<u32, DataId> = HashMap::new();
    let mut messages: HashMap<u32, DataId> = HashMap::new();
    for f in &fast.functions {
        for op in &f.code {
            match *op {
                Op::LoadStr { k, .. } | Op::ConcatK { k, .. } if !strings.contains_key(&k) => {
                    strings.insert(k, literal(module, &program.strings[k as usize])?);
                }
                Op::Fail { m } if !messages.contains_key(&m) => {
                    messages.insert(m, literal(module, &program.messages[m as usize])?);
                }
                _ => {}
            }
        }
    }
    let globals = if program.globals > 0 {
        let id = module.declare_data("gx_globals", Linkage::Local, true, false).map_err(|e| e.to_string())?;
        let mut desc = DataDescription::new();
        desc.define_zeroinit(program.globals * GLOBAL_SIZE as usize);
        desc.set_align(8);
        module.define_data(id, &desc).map_err(|e| e.to_string())?;
        Some(id)
    } else {
        None
    };

    // The standard library builtins the program calls (runtime functions
    // `gx_b_...`, see crate::builtins).
    let mut builtin_ids: HashMap<u16, FuncId> = HashMap::new();
    for f in &fast.functions {
        for op in &f.code {
            if let Op::Builtin { b, .. } = *op {
                if let std::collections::hash_map::Entry::Vacant(slot) = builtin_ids.entry(b) {
                    let entry = &crate::builtins::BUILTINS[b as usize];
                    let mut params: Vec<Type> = entry.params.iter().map(|&t| builtin_type(t, ptr)).collect();
                    params.extend([i32t, i64t]); // site, depth
                    let ret = (entry.result != crate::builtins::Ty::Void).then(|| builtin_type(entry.result, ptr));
                    slot.insert(import(module, entry.symbol, &params, ret)?);
                }
            }
        }
    }
    let class_ids = program.classes.iter().map(|c| class_data(module, c)).collect::<Result<Vec<_>, _>>()?;
    let py = translate_py::declare(module, program, &fast)?;
    let c = c_calls::declare(module, program, &fast, ptr)?;
    let shared = Shared {
        rt,
        ids,
        strings,
        messages,
        globals,
        program,
        analysis,
        fast: &fast,
        ptr,
        builtins: builtin_ids,
        classes: class_ids,
        py,
        c,
    };
    let tcfg = module.target_config();
    let mut ctx = module.make_context();
    let mut fbc = FunctionBuilderContext::new();
    for (i, f) in program.functions.iter().enumerate() {
        let (Some(id), Some(sig)) = (shared.ids[i], &sigs[i]) else {
            continue;
        };
        ctx.func.signature = sig.clone();
        {
            let builder = FunctionBuilder::new(&mut ctx.func, &mut fbc);
            let mut t = FnTranslator::new(module, builder, &shared, i);
            t.translate()?;
            t.b.finalize(tcfg);
        }
        module
            .define_function(id, &mut ctx)
            .map_err(|e| format!("cranelift rejected function '{}': {e:?}", f.name))?;
        module.clear_context(&mut ctx);
    }
    let main = shared.ids[program.main].ok_or("<main> does not run")?;
    Ok(Translated { main, rt_start, rt_finish })
}

/// The class of a builtin's argument or result type.
fn builtin_class(t: crate::builtins::Ty) -> Class {
    use crate::builtins::Ty;
    match t {
        Ty::Float => Class::F,
        Ty::Bool => Class::B,
        Ty::Str => Class::S,
        Ty::Int | Ty::Void => Class::W,
    }
}

fn builtin_type(t: crate::builtins::Ty, ptr: Type) -> Type {
    clif_type(builtin_class(t), ptr)
}

fn clif_type(c: Class, ptr: Type) -> Type {
    match c {
        Class::W => types::I64,
        Class::B => types::I8,
        Class::F => types::F64,
        Class::S | Class::A => ptr,
    }
}

/// What every function's translation needs.
struct Shared<'a> {
    rt: Rt,
    ids: Vec<Option<FuncId>>,
    strings: HashMap<u32, DataId>,
    messages: HashMap<u32, DataId>,
    globals: Option<DataId>,
    program: &'a Program,
    analysis: &'a Analysis,
    fast: &'a fast::FastProgram,
    ptr: Type,
    builtins: HashMap<u16, FuncId>,
    /// Each class's data (`class_data`), by `Program::classes` index.
    classes: Vec<DataId>,
    /// The Python instructions' runtime calls and data (None: there are none).
    py: Option<translate_py::PyRt>,
    /// What C calls need (`c_calls.rs`).
    c: c_calls::CShared,
}

struct FnTranslator<'a, M: Module> {
    m: &'a mut M,
    b: FunctionBuilder<'a>,
    s: &'a Shared<'a>,
    function: usize,
    is_main: bool,
    /// One variable per (register, class), made on first use.
    vars: Vec<Option<Variable>>,
    /// Registers that ever hold a string here: released on return.
    str_regs: Vec<Reg>,
    depth: Value,
    /// Site id of the instruction being translated.
    site: u32,
    /// `&gx_call_sites[depth]`, if this function makes calls.
    call_slot: Option<Value>,
    /// (error code, site) -> its cold block (made on first use).
    err_blocks: HashMap<(i32, u32), Block>,
    /// FuncRefs already imported into this function.
    refs: HashMap<FuncId, FuncRef>,
    /// Shadow-stack frame: (its address, the previous top), if this
    /// function holds arrays; and each array register's slot offset in it.
    frame: Option<(Value, Value)>,
    arr_slots: HashMap<Reg, i32>,
}

impl<'a, M: Module> FnTranslator<'a, M> {
    fn new(m: &'a mut M, b: FunctionBuilder<'a>, s: &'a Shared<'a>, function: usize) -> Self {
        let registers = s.program.functions[function].registers;
        FnTranslator {
            m,
            b,
            s,
            function,
            is_main: function == s.program.main,
            vars: vec![None; registers * NCLASSES],
            str_regs: Vec::new(),
            depth: Value::from_u32(0), // set in translate()
            site: NO_SITE,
            call_slot: None,
            err_blocks: HashMap::new(),
            refs: HashMap::new(),
            frame: None,
            arr_slots: HashMap::new(),
        }
    }

    fn func_ref(&mut self, id: FuncId) -> FuncRef {
        if let Some(r) = self.refs.get(&id) {
            return *r;
        }
        let r = self.m.declare_func_in_func(id, self.b.func);
        self.refs.insert(id, r);
        r
    }

    fn call(&mut self, id: FuncId, args: &[Value]) -> Vec<Value> {
        let r = self.func_ref(id);
        let inst = self.b.ins().call(r, args);
        self.b.inst_results(inst).to_vec()
    }

    fn call1(&mut self, id: FuncId, args: &[Value]) -> Value {
        self.call(id, args)[0]
    }

    fn var(&mut self, r: Reg, c: Class) -> Variable {
        let i = r as usize * NCLASSES + c as usize;
        if let Some(v) = self.vars[i] {
            return v;
        }
        let v = self.b.declare_var(clif_type(c, self.s.ptr));
        self.vars[i] = Some(v);
        v
    }

    fn get(&mut self, r: Reg, c: Class) -> Value {
        let v = self.var(r, c);
        self.b.use_var(v)
    }

    /// Writes a register. A string register owns its value: the old one is
    /// released after the new one is in place (so `s = t + s` works).
    fn set(&mut self, r: Reg, c: Class, v: Value) {
        let var = self.var(r, c);
        if c == Class::S {
            let old = self.b.use_var(var);
            self.b.def_var(var, v);
            self.call(self.s.rt.decref, &[old]);
        } else {
            self.b.def_var(var, v);
            if c == Class::A {
                self.root(r, v);
            }
        }
    }

    /// Stores an array register's new value into its shadow-stack slot.
    fn root(&mut self, r: Reg, v: Value) {
        let (frame, _) = self.frame.expect("a function with array registers has a frame");
        let offset = self.arr_slots[&r];
        self.b.ins().store(MemFlagsData::trusted(), v, frame, offset);
    }

    /// Pops this function's shadow-stack frame (before it returns).
    fn pop_frame(&mut self) {
        if let Some((_, prev)) = self.frame {
            let top = self.data(self.s.rt.shadow_top);
            self.b.ins().store(MemFlagsData::trusted(), prev, top, 0);
        }
    }

    fn zero(&mut self, c: Class) -> Value {
        match c {
            Class::F => self.b.ins().f64const(0.0),
            _ => self.b.ins().iconst(clif_type(c, self.s.ptr), 0),
        }
    }

    fn data(&mut self, id: DataId) -> Value {
        let gv = self.m.declare_data_in_func(id, self.b.func);
        self.b.ins().symbol_value(self.s.ptr, gv)
    }

    /// Jumps to the cold error block for `code` when `cond` is non-zero, and
    /// continues in a fresh block otherwise.
    fn error_if(&mut self, cond: Value, code: i32) {
        let err = self.err_block(code, self.site);
        let cont = self.b.create_block();
        self.b.ins().brif(cond, err, &[], cont, &[]);
        self.b.switch_to_block(cont);
    }

    fn err_block(&mut self, code: i32, site: u32) -> Block {
        if let Some(b) = self.err_blocks.get(&(code, site)) {
            return *b;
        }
        let blk = self.b.create_block();
        self.b.set_cold_block(blk);
        self.err_blocks.insert((code, site), blk);
        blk
    }

    /// `op` returns (result, overflowed); overflow jumps to the error block.
    fn checked(&mut self, x: Value, y: Value, op: impl Fn(&mut FunctionBuilder, Value, Value) -> (Value, Value)) -> Value {
        let (v, of) = op(&mut self.b, x, y);
        self.error_if(of, ERR_OVERFLOW);
        v
    }

    fn state(&self, ip: usize) -> &'a [u8] {
        match &self.s.analysis.states[self.function][ip] {
            Some(state) => state,
            None => &[],
        }
    }

    /// Registers this function ever writes a string into (or gets one in).
    fn find_str_regs(&self) -> Vec<Reg> {
        let s = self.s;
        let f = &s.program.functions[self.function];
        let summary = &s.analysis.summary;
        let mut regs = vec![false; f.registers];
        if !self.is_main {
            for (i, &t) in summary.params[self.function].iter().enumerate() {
                regs[i] |= t & STR != 0;
            }
        }
        for (ip, instr) in f.code.iter().enumerate() {
            let state = self.state(ip);
            if state.is_empty() {
                continue;
            }
            let t = |r: Reg| state[r as usize];
            let written = match *instr {
                Instr::Move { d, s } if t(s) & STR != 0 => Some(d),
                Instr::LoadStr { d, .. }
                | Instr::Concat { d, .. }
                | Instr::ConcatK { d, .. }
                | Instr::CharToString { d, .. } => Some(d),
                Instr::ArrGet { d, kind: ARR_STR, .. }
                | Instr::ArrPop { d, kind: ARR_STR, .. }
                | Instr::ObjGet { d, kind: ARR_STR, .. } => Some(d),
                Instr::GetGlobal { d, g } if summary.globals[g as usize] & STR != 0 => Some(d),
                Instr::SetGlobal { g, s } if self.is_main && t(s) & STR != 0 => Some(g as Reg),
                Instr::Call { function, d, .. } if d != NO_REGISTER && summary.returns[function as usize] & STR != 0 => {
                    Some(d)
                }
                Instr::Builtin { b, d, .. }
                    if d != NO_REGISTER && crate::builtins::BUILTINS[b as usize].result == crate::builtins::Ty::Str =>
                {
                    Some(d)
                }
                Instr::Py { d, info } if d != NO_REGISTER && s.program.py[info as usize].ret == gexo_rt::PY_T_STR => Some(d),
                Instr::CCall { c, d, .. }
                    if d != NO_REGISTER && s.program.c_functions[c as usize].result == gexo_rt::cffi::CType::Str =>
                {
                    Some(d)
                }
                _ => None,
            };
            if let Some(d) = written {
                regs[d as usize] = true;
            }
        }
        (0..f.registers as Reg).filter(|&r| regs[r as usize]).collect()
    }

    fn translate(&mut self) -> Result<(), String> {
        let s = self.s;
        let f = &s.program.functions[self.function];
        let code = &s.fast.functions[self.function].code;
        let summary = &s.analysis.summary;

        let entry = self.b.create_block();
        self.b.append_block_params_for_function_params(entry);
        self.b.switch_to_block(entry);
        let params = self.b.block_params(entry).to_vec();
        self.depth = params[0];

        // The shadow-stack frame: [prev, count, one slot per array register].
        let arrays = &s.fast.functions[self.function].arrays;
        if !arrays.is_empty() {
            let size = 16 + 8 * arrays.len() as u32;
            let slot = self.b.create_sized_stack_slot(StackSlotData::new(StackSlotKind::ExplicitSlot, size, 3));
            let frame = self.b.ins().stack_addr(s.ptr, slot, 0);
            let top = self.data(s.rt.shadow_top);
            let prev = self.b.ins().load(s.ptr, MemFlagsData::trusted(), top, 0);
            self.b.ins().store(MemFlagsData::trusted(), prev, frame, 0);
            let count = self.b.ins().iconst(types::I64, arrays.len() as i64);
            self.b.ins().store(MemFlagsData::trusted(), count, frame, 8);
            let null = self.b.ins().iconst(s.ptr, 0);
            for (k, &r) in arrays.iter().enumerate() {
                let offset = 16 + 8 * k as i32;
                self.b.ins().store(MemFlagsData::trusted(), null, frame, offset);
                self.arr_slots.insert(r, offset);
            }
            self.b.ins().store(MemFlagsData::trusted(), frame, top, 0);
            self.frame = Some((frame, prev));
        }
        if self.is_main && s.program.globals > 0 && s.analysis.summary.globals.iter().any(|t| t & ARR != 0) {
            // The globals' array slots are roots.
            let base = self.data(s.globals.expect("program has globals"));
            let first = self.b.ins().iadd_imm_s(base, Class::A as i64 * 8);
            let count = self.b.ins().iconst(types::I64, s.program.globals as i64);
            let stride = self.b.ins().iconst(types::I64, GLOBAL_SIZE as i64);
            self.call(s.rt.arr_globals, &[first, count, stride]);
        }

        if self.is_main {
            self.py_start();
        }

        // Parameters come in as block params, one per class.
        if !self.is_main {
            let mut next = 1;
            for (i, &t) in summary.params[self.function].iter().enumerate() {
                for c in classes(t) {
                    let var = self.var(i as Reg, c);
                    self.b.def_var(var, params[next]);
                    if c == Class::A {
                        self.root(i as Reg, params[next]);
                    }
                    next += 1;
                }
            }
        }
        // Every other string register starts out null, so the return path
        // can release all of them unconditionally. (Other variables that are
        // read before they are written read 0.)
        self.str_regs = self.find_str_regs();
        let param_count = if self.is_main { 0 } else { f.params };
        for r in self.str_regs.clone() {
            if r as usize >= param_count || summary.params[self.function][r as usize] & STR == 0 {
                let null = self.zero(Class::S);
                let var = self.var(r, Class::S);
                self.b.def_var(var, null);
            }
        }

        // Where this function's calls record their site.
        if code.iter().any(|op| matches!(op, Op::Call { .. })) {
            let base = self.data(self.s.rt.call_sites);
            let offset = self.b.ins().ishl_imm_u(self.depth, 2);
            let offset = if self.s.ptr == types::I64 { offset } else { self.b.ins().ireduce(self.s.ptr, offset) };
            self.call_slot = Some(self.b.ins().iadd(base, offset));
        }

        // Call-depth check. The error belongs to the caller's call, which
        // the runtime finds in `gx_call_sites`.
        let too_deep = self.b.ins().icmp_imm_s(IntCC::SignedGreaterThan, self.depth, MAX_FRAMES as i64);
        self.site = NO_SITE;
        self.error_if(too_deep, ERR_CALL_DEPTH);

        // A block for every instruction a jump goes to, and for the one after
        // every conditional jump.
        let mut block_at: HashMap<usize, Block> = HashMap::new();
        for (ip, op) in code.iter().enumerate() {
            if let Some((target, conditional)) = jump_of(op, ip) {
                block_at.entry(target).or_insert_with(|| self.b.create_block());
                if conditional {
                    block_at.entry(ip + 1).or_insert_with(|| self.b.create_block());
                }
            }
        }

        let mut terminated = false;
        for (ip, op) in code.iter().enumerate() {
            if let Some(&blk) = block_at.get(&ip) {
                if !terminated {
                    self.b.ins().jump(blk, &[]);
                }
                self.b.switch_to_block(blk);
            } else if terminated {
                if self.state(ip).is_empty() {
                    continue; // never runs, and nothing jumps here
                }
                let blk = self.b.create_block();
                self.b.switch_to_block(blk);
            }
            self.site = s.program.site_id(self.function, ip);
            terminated = self.op(ip, &f.code[ip], op, &block_at)?;
        }
        if !terminated {
            // Every function ends with a `Fail`, so this is not reachable.
            self.b.ins().trap(TrapCode::unwrap_user(1));
        }

        // The cold error blocks.
        let mut errs: Vec<((i32, u32), Block)> = self.err_blocks.iter().map(|(c, b)| (*c, *b)).collect();
        errs.sort();
        for ((code, site), blk) in errs {
            self.b.switch_to_block(blk);
            let c = self.b.ins().iconst(types::I32, code as i64);
            let site = self.b.ins().iconst(types::I32, site as i64);
            self.call(self.s.rt.error, &[c, site, self.depth]);
            // gx_error never returns.
            self.b.ins().trap(TrapCode::unwrap_user(1));
        }
        self.b.seal_all_blocks();
        Ok(())
    }

    /// Releases every string register except `keep` (the returned one).
    fn release_strings(&mut self, keep: Option<Reg>) {
        for r in self.str_regs.clone() {
            if Some(r) != keep {
                let v = self.get(r, Class::S);
                self.call(self.s.rt.decref, &[v]);
            }
        }
    }

    /// Copies a value of type set `types` from `s` to `d`, class by class.
    fn copy(&mut self, d: Reg, s: Reg, types: u8) {
        if d == s {
            return;
        }
        for c in classes(types) {
            let v = self.get(s, c);
            if c == Class::S {
                self.call(self.s.rt.incref, &[v]);
            }
            self.set(d, c, v);
        }
    }

    /// Address of global `g`'s slot for class `c`.
    fn global_slot(&mut self, g: u32, c: Class) -> (Value, i32) {
        let base = self.data(self.s.globals.expect("program has globals"));
        (base, g as i32 * GLOBAL_SIZE + c as i32 * 8)
    }

    /// `<main>` before a call: its globals go to memory, where the called
    /// code can see them. With `load`, after the call: back from memory.
    fn sync_globals(&mut self, load: bool) {
        let shared = self.s;
        let summary = &shared.analysis.summary;
        for g in 0..shared.program.globals as u32 {
            for c in classes(summary.globals[g as usize]) {
                let (base, offset) = self.global_slot(g, c);
                let var = self.var(g as Reg, c);
                if load {
                    let v = self.b.ins().load(clif_type(c, self.s.ptr), MemFlagsData::trusted(), base, offset);
                    // Ownership of a string comes back with it: no refcounting.
                    self.b.def_var(var, v);
                    if c == Class::A {
                        self.root(g as Reg, v);
                    }
                } else {
                    let v = self.b.use_var(var);
                    self.b.ins().store(MemFlagsData::trusted(), v, base, offset);
                }
            }
        }
    }

    /// Translates one instruction. Returns true if it ended the block.
    fn op(&mut self, ip: usize, instr: &Instr, op: &Op, block_at: &HashMap<usize, Block>) -> Result<bool, String> {
        let state = self.state(ip);
        let shared = self.s;
        let summary = &shared.analysis.summary;
        let rt = &shared.rt;
        let t = |r: Reg| state[r as usize];
        let target = |rel: i32| block_at[&((ip as i64 + 1 + rel as i64) as usize)];
        let next = || block_at[&(ip + 1)];
        use Class::{B, F, S, W};

        match *op {
            Op::Unreachable => {
                // `verify` found it never runs.
                self.b.ins().trap(TrapCode::unwrap_user(2));
                return Ok(true);
            }
            Op::Move { d, s } | Op::MoveStr { d, s } | Op::MoveBoth { d, s } => self.copy(d, s, t(s)),
            Op::LoadWord { d, k } => {
                let (c, v) = match *instr {
                    Instr::LoadFloat { k, .. } => (F, self.b.ins().f64const(k)),
                    Instr::LoadBool { k, .. } => (B, self.b.ins().iconst(types::I8, k as i64)),
                    _ => (W, self.b.ins().iconst(types::I64, k as i64)),
                };
                self.set(d, c, v);
            }
            Op::LoadStr { d, k } => {
                // An immortal literal: no incref needed.
                let v = self.data(self.s.strings[&k]);
                self.set(d, S, v);
            }
            Op::GetGlobal { d, g } | Op::GetGlobalStr { d, g } | Op::GetGlobalBoth { d, g } => {
                let types = summary.globals[g as usize];
                if self.is_main {
                    self.copy(d, g as Reg, types);
                } else {
                    for c in classes(types) {
                        let (base, offset) = self.global_slot(g, c);
                        let v = self.b.ins().load(clif_type(c, self.s.ptr), MemFlagsData::trusted(), base, offset);
                        if c == S {
                            self.call(rt.incref, &[v]);
                        }
                        self.set(d, c, v);
                    }
                }
            }
            Op::SetGlobal { g, s } | Op::SetGlobalStr { g, s } | Op::SetGlobalBoth { g, s } => {
                if self.is_main {
                    self.copy(g as Reg, s, t(s));
                } else {
                    for c in classes(t(s)) {
                        let v = self.get(s, c);
                        let (base, offset) = self.global_slot(g, c);
                        if c == S {
                            self.call(rt.incref, &[v]);
                            let old = self.b.ins().load(self.s.ptr, MemFlagsData::trusted(), base, offset);
                            self.b.ins().store(MemFlagsData::trusted(), v, base, offset);
                            self.call(rt.decref, &[old]);
                        } else {
                            self.b.ins().store(MemFlagsData::trusted(), v, base, offset);
                        }
                    }
                }
            }

            Op::AddInt { d, a, b } | Op::SubInt { d, a, b } | Op::MulInt { d, a, b } => {
                let (x, y) = (self.get(a, W), self.get(b, W));
                let v = match op {
                    Op::AddInt { .. } => self.checked(x, y, |b, x, y| b.ins().sadd_overflow(x, y)),
                    Op::SubInt { .. } => self.checked(x, y, |b, x, y| b.ins().ssub_overflow(x, y)),
                    _ => self.checked(x, y, |b, x, y| b.ins().smul_overflow(x, y)),
                };
                self.set(d, W, v);
            }
            Op::DivInt { d, a, b } => {
                let (x, y) = (self.get(a, W), self.get(b, W));
                let zero = self.b.ins().icmp_imm_s(IntCC::Equal, y, 0);
                self.error_if(zero, ERR_DIV_ZERO);
                // MIN / -1 overflows.
                let m1 = self.b.ins().icmp_imm_s(IntCC::Equal, y, -1);
                let min = self.b.ins().icmp_imm_s(IntCC::Equal, x, i64::MIN);
                let both = self.b.ins().band(m1, min);
                self.error_if(both, ERR_OVERFLOW);
                let v = self.b.ins().sdiv(x, y);
                self.set(d, W, v);
            }
            Op::ModInt { d, a, b } => {
                let (x, y) = (self.get(a, W), self.get(b, W));
                let zero = self.b.ins().icmp_imm_s(IntCC::Equal, y, 0);
                self.error_if(zero, ERR_DIV_ZERO);
                // x % -1 is 0 (and MIN % -1 must not trap): divide by 1
                // instead and pick 0. Branchless.
                let m1 = self.b.ins().icmp_imm_s(IntCC::Equal, y, -1);
                let one = self.b.ins().iconst(types::I64, 1);
                let safe = self.b.ins().select(m1, one, y);
                let r = self.b.ins().srem(x, safe);
                let z = self.b.ins().iconst(types::I64, 0);
                let v = self.b.ins().select(m1, z, r);
                self.set(d, W, v);
            }
            Op::AddIntK { d, a, k } | Op::SubIntK { d, a, k } | Op::MulIntK { d, a, k } => {
                let x = self.get(a, W);
                let y = self.b.ins().iconst(types::I64, k);
                let v = match op {
                    Op::AddIntK { .. } => self.checked(x, y, |b, x, y| b.ins().sadd_overflow(x, y)),
                    Op::SubIntK { .. } => self.checked(x, y, |b, x, y| b.ins().ssub_overflow(x, y)),
                    _ => self.checked(x, y, |b, x, y| b.ins().smul_overflow(x, y)),
                };
                self.set(d, W, v);
            }
            // `k` is never 0: the loader turns that into `Fail`.
            Op::DivIntK { d, a, k } => {
                let x = self.get(a, W);
                let v = if k == -1 {
                    let min = self.b.ins().icmp_imm_s(IntCC::Equal, x, i64::MIN);
                    self.error_if(min, ERR_OVERFLOW);
                    self.b.ins().ineg(x)
                } else {
                    // Cannot fail; Cranelift turns it into a multiply-shift.
                    let y = self.b.ins().iconst(types::I64, k);
                    self.b.ins().sdiv(x, y)
                };
                self.set(d, W, v);
            }
            Op::ModIntK { d, a, k } => {
                let x = self.get(a, W);
                let v = if k == -1 || k == 1 {
                    self.b.ins().iconst(types::I64, 0)
                } else {
                    let y = self.b.ins().iconst(types::I64, k);
                    self.b.ins().srem(x, y)
                };
                self.set(d, W, v);
            }
            Op::NegInt { d, s } => {
                let x = self.get(s, W);
                let min = self.b.ins().icmp_imm_s(IntCC::Equal, x, i64::MIN);
                self.error_if(min, ERR_OVERFLOW);
                let v = self.b.ins().ineg(x);
                self.set(d, W, v);
            }

            Op::AddFloat { d, a, b } | Op::SubFloat { d, a, b } | Op::MulFloat { d, a, b } => {
                let (x, y) = (self.get(a, F), self.get(b, F));
                let v = match op {
                    Op::AddFloat { .. } => self.b.ins().fadd(x, y),
                    Op::SubFloat { .. } => self.b.ins().fsub(x, y),
                    _ => self.b.ins().fmul(x, y),
                };
                self.set(d, F, v);
            }
            Op::DivFloat { d, a, b } | Op::ModFloat { d, a, b } => {
                let (x, y) = (self.get(a, F), self.get(b, F));
                let zero = self.b.ins().f64const(0.0);
                let is_zero = self.b.ins().fcmp(FloatCC::Equal, y, zero);
                self.error_if(is_zero, ERR_DIV_ZERO);
                let v = if matches!(op, Op::DivFloat { .. }) {
                    self.b.ins().fdiv(x, y)
                } else {
                    self.call1(rt.float_mod, &[x, y])
                };
                self.set(d, F, v);
            }
            Op::AddFloatK { d, a, k }
            | Op::SubFloatK { d, a, k }
            | Op::MulFloatK { d, a, k }
            | Op::DivFloatK { d, a, k }
            | Op::RSubFloatK { d, a, k } => {
                let x = self.get(a, F);
                let y = self.b.ins().f64const(k);
                let v = match op {
                    Op::AddFloatK { .. } => self.b.ins().fadd(x, y),
                    Op::SubFloatK { .. } => self.b.ins().fsub(x, y),
                    Op::MulFloatK { .. } => self.b.ins().fmul(x, y),
                    // `k` is never 0 (the loader turns that into `Fail`).
                    Op::DivFloatK { .. } => self.b.ins().fdiv(x, y),
                    _ => self.b.ins().fsub(y, x),
                };
                self.set(d, F, v);
            }
            Op::RDivFloatK { d, a, k } => {
                let x = self.get(a, F);
                let zero = self.b.ins().f64const(0.0);
                let is_zero = self.b.ins().fcmp(FloatCC::Equal, x, zero);
                self.error_if(is_zero, ERR_DIV_ZERO);
                let y = self.b.ins().f64const(k);
                let v = self.b.ins().fdiv(y, x);
                self.set(d, F, v);
            }
            Op::NegFloat { d, s } => {
                let x = self.get(s, F);
                let v = self.b.ins().fneg(x);
                self.set(d, F, v);
            }
            Op::IntToFloat { d, s } => {
                let x = self.get(s, W);
                let v = self.b.ins().fcvt_from_sint(types::F64, x);
                self.set(d, F, v);
            }
            Op::IntToChar { d, s } => {
                // Valid: 0 <= x <= 0x10FFFF and not a surrogate (0xD800..=0xDFFF).
                let x = self.get(s, W);
                let too_big = self.b.ins().icmp_imm_u(IntCC::UnsignedGreaterThan, x, 0x10FFFF);
                let low = self.b.ins().iadd_imm_s(x, -0xD800);
                let surrogate = self.b.ins().icmp_imm_u(IntCC::UnsignedLessThan, low, 0x800);
                let bad = self.b.ins().bor(too_big, surrogate);
                self.error_if(bad, ERR_INVALID_CHAR);
                self.set(d, W, x);
            }
            Op::CharToString { d, s } => {
                let x = self.get(s, W);
                let v = self.call1(rt.str_from_char, &[x]);
                let null = self.b.ins().icmp_imm_u(IntCC::Equal, v, 0);
                self.error_if(null, ERR_INVALID_CHAR);
                self.set(d, S, v);
            }

            Op::Concat { d, a, b } => {
                let (x, y) = (self.get(a, S), self.get(b, S));
                if d == a && d != b {
                    // `s = s + t`: grows `s` in place when nothing shares it.
                    // `append` takes over `s`'s reference.
                    let v = self.call1(rt.append, &[x, y]);
                    let var = self.var(d, S);
                    self.b.def_var(var, v);
                } else {
                    let v = self.call1(rt.concat, &[x, y]);
                    self.set(d, S, v);
                }
            }
            Op::ConcatK { d, a, k } => {
                let x = self.get(a, S);
                let y = self.data(self.s.strings[&k]);
                if d == a {
                    let v = self.call1(rt.append, &[x, y]);
                    let var = self.var(d, S);
                    self.b.def_var(var, v);
                } else {
                    let v = self.call1(rt.concat, &[x, y]);
                    self.set(d, S, v);
                }
            }
            Op::Not { d, s } => {
                let x = self.get(s, B);
                let v = self.b.ins().bxor_imm_s(x, 1);
                self.set(d, B, v);
            }

            Op::LtInt { d, a, b } | Op::LeInt { d, a, b } | Op::EqInt { d, a, b } | Op::NeInt { d, a, b } => {
                let cc = match op {
                    Op::LtInt { .. } => IntCC::SignedLessThan,
                    Op::LeInt { .. } => IntCC::SignedLessThanOrEqual,
                    Op::EqInt { .. } => IntCC::Equal,
                    _ => IntCC::NotEqual,
                };
                let (x, y) = (self.get(a, W), self.get(b, W));
                let v = self.b.ins().icmp(cc, x, y);
                self.set(d, B, v);
            }
            Op::LtFloat { d, a, b } | Op::LeFloat { d, a, b } | Op::EqFloat { d, a, b } | Op::NeFloat { d, a, b } => {
                // As in Rust (and Python): every comparison with NaN is false,
                // except `!=`.
                let cc = match op {
                    Op::LtFloat { .. } => FloatCC::LessThan,
                    Op::LeFloat { .. } => FloatCC::LessThanOrEqual,
                    Op::EqFloat { .. } => FloatCC::Equal,
                    _ => FloatCC::NotEqual,
                };
                let (x, y) = (self.get(a, F), self.get(b, F));
                let v = self.b.ins().fcmp(cc, x, y);
                self.set(d, B, v);
            }
            Op::EqWord { d, a, b } | Op::NeWord { d, a, b } => {
                // Two bools, or two arrays (the same array).
                let cc = if matches!(op, Op::EqWord { .. }) { IntCC::Equal } else { IntCC::NotEqual };
                let c = if t(a) == ARR { Class::A } else { B };
                let (x, y) = (self.get(a, c), self.get(b, c));
                let v = self.b.ins().icmp(cc, x, y);
                self.set(d, B, v);
            }
            Op::EqStr { d, a, b } | Op::NeStr { d, a, b } => {
                let (x, y) = (self.get(a, S), self.get(b, S));
                let mut v = self.call1(rt.str_eq, &[x, y]);
                if matches!(op, Op::NeStr { .. }) {
                    v = self.b.ins().bxor_imm_s(v, 1);
                }
                self.set(d, B, v);
            }

            Op::Jump { t } => {
                self.b.ins().jump(target(t), &[]);
                return Ok(true);
            }
            Op::JumpIfTrue { a, t } | Op::JumpIfFalse { a, t } => {
                let c = self.get(a, B);
                if matches!(op, Op::JumpIfTrue { .. }) {
                    self.b.ins().brif(c, target(t), &[], next(), &[]);
                } else {
                    self.b.ins().brif(c, next(), &[], target(t), &[]);
                }
                return Ok(true);
            }
            Op::JumpIfLtInt { a, b, t }
            | Op::JumpIfLeInt { a, b, t }
            | Op::JumpIfEqInt { a, b, t }
            | Op::JumpIfNeInt { a, b, t } => {
                let cc = match op {
                    Op::JumpIfLtInt { .. } => IntCC::SignedLessThan,
                    Op::JumpIfLeInt { .. } => IntCC::SignedLessThanOrEqual,
                    Op::JumpIfEqInt { .. } => IntCC::Equal,
                    _ => IntCC::NotEqual,
                };
                let (x, y) = (self.get(a, W), self.get(b, W));
                let c = self.b.ins().icmp(cc, x, y);
                self.b.ins().brif(c, target(t), &[], next(), &[]);
                return Ok(true);
            }
            Op::JumpIfLtIntK { a, k, t }
            | Op::JumpIfLeIntK { a, k, t }
            | Op::JumpIfGtIntK { a, k, t }
            | Op::JumpIfGeIntK { a, k, t }
            | Op::JumpIfEqIntK { a, k, t }
            | Op::JumpIfNeIntK { a, k, t } => {
                let cc = match op {
                    Op::JumpIfLtIntK { .. } => IntCC::SignedLessThan,
                    Op::JumpIfLeIntK { .. } => IntCC::SignedLessThanOrEqual,
                    Op::JumpIfGtIntK { .. } => IntCC::SignedGreaterThan,
                    Op::JumpIfGeIntK { .. } => IntCC::SignedGreaterThanOrEqual,
                    Op::JumpIfEqIntK { .. } => IntCC::Equal,
                    _ => IntCC::NotEqual,
                };
                let x = self.get(a, W);
                let c = self.b.ins().icmp_imm_s(cc, x, k);
                self.b.ins().brif(c, target(t), &[], next(), &[]);
                return Ok(true);
            }
            Op::IncJumpIfLtIntK { a, k, t }
            | Op::IncJumpIfLeIntK { a, k, t }
            | Op::DecJumpIfGtIntK { a, k, t }
            | Op::DecJumpIfGeIntK { a, k, t } => {
                let (inc, cc) = match op {
                    Op::IncJumpIfLtIntK { .. } => (true, IntCC::SignedLessThan),
                    Op::IncJumpIfLeIntK { .. } => (true, IntCC::SignedLessThanOrEqual),
                    Op::DecJumpIfGtIntK { .. } => (false, IntCC::SignedGreaterThan),
                    _ => (false, IntCC::SignedGreaterThanOrEqual),
                };
                let x = self.get(a, W);
                let v = self.step(x, inc);
                self.set(a, W, v);
                let c = self.b.ins().icmp_imm_s(cc, v, k);
                self.b.ins().brif(c, target(t), &[], next(), &[]);
                return Ok(true);
            }
            Op::IncJumpIfLtInt { a, b, t }
            | Op::IncJumpIfLeInt { a, b, t }
            | Op::DecJumpIfGtInt { a, b, t }
            | Op::DecJumpIfGeInt { a, b, t } => {
                let (inc, cc) = match op {
                    Op::IncJumpIfLtInt { .. } => (true, IntCC::SignedLessThan),
                    Op::IncJumpIfLeInt { .. } => (true, IntCC::SignedLessThanOrEqual),
                    Op::DecJumpIfGtInt { .. } => (false, IntCC::SignedGreaterThan),
                    _ => (false, IntCC::SignedGreaterThanOrEqual),
                };
                // Read the limit first: it may be the same register.
                let y = self.get(b, W);
                let x = self.get(a, W);
                let v = self.step(x, inc);
                self.set(a, W, v);
                let c = self.b.ins().icmp(cc, v, y);
                self.b.ins().brif(c, target(t), &[], next(), &[]);
                return Ok(true);
            }

            Op::Call { function, first, .. } => {
                let Instr::Call { d, .. } = *instr else { unreachable!() };
                let callee = function as usize;
                let depth = self.b.ins().iadd_imm_s(self.depth, 1);
                let mut args = vec![depth];
                for (i, &types) in summary.params[callee].iter().enumerate() {
                    let r = first + i as Reg;
                    for c in classes(types) {
                        let v = self.get(r, c);
                        // The callee owns its parameters.
                        if c == S {
                            self.call(rt.incref, &[v]);
                        }
                        args.push(v);
                    }
                }
                if self.is_main {
                    self.sync_globals(false);
                }
                if let Some(slot) = self.call_slot {
                    let site = self.b.ins().iconst(types::I32, self.site as i64);
                    self.b.ins().store(MemFlagsData::trusted(), site, slot, 0);
                }
                let id = self.s.ids[callee].ok_or("call to a function that never runs")?;
                let results = self.call(id, &args);
                if self.is_main {
                    self.sync_globals(true);
                }
                for (c, v) in classes(summary.returns[callee]).zip(results) {
                    if d != NO_REGISTER {
                        self.set(d, c, v);
                    } else if c == S {
                        self.call(rt.decref, &[v]);
                    }
                }
            }
            Op::Builtin { b, first, .. } => {
                let Instr::Builtin { d, .. } = *instr else { unreachable!() };
                let entry = &crate::builtins::BUILTINS[b as usize];
                let mut args = Vec::with_capacity(entry.params.len() + 2);
                for (i, &ty) in entry.params.iter().enumerate() {
                    // Strings are only borrowed.
                    args.push(self.get(first + i as Reg, builtin_class(ty)));
                }
                args.push(self.b.ins().iconst(types::I32, self.site as i64));
                args.push(self.depth);
                let id = self.s.builtins[&b];
                let results = self.call(id, &args);
                if entry.result != crate::builtins::Ty::Void {
                    let c = builtin_class(entry.result);
                    if d != NO_REGISTER {
                        self.set(d, c, results[0]);
                    } else if c == S {
                        self.call(rt.decref, &[results[0]]);
                    }
                }
            }
            Op::CCall { c, first, .. } => self.c_call(instr, c, first)?,
            Op::Return { s, .. } | Op::ReturnStr { s, .. } | Op::ReturnBoth { s, .. } => {
                if self.is_main {
                    self.release_strings(None);
                    self.pop_frame();
                    self.b.ins().return_(&[]);
                    return Ok(true);
                }
                let types = t(s);
                let mut values = Vec::new();
                for c in classes(summary.returns[self.function]) {
                    let v = if has(types, c) { self.get(s, c) } else { self.zero(c) };
                    values.push(v);
                }
                // The returned string's reference goes to the caller.
                self.release_strings(if has(types, S) { Some(s) } else { None });
                self.pop_frame();
                self.b.ins().return_(&values);
                return Ok(true);
            }
            Op::ReturnVoid { .. } => {
                self.release_strings(None);
                let mut values = Vec::new();
                if !self.is_main {
                    // Gives the caller nothing (0 in the int/nothing class).
                    for c in classes(summary.returns[self.function]) {
                        values.push(self.zero(c));
                    }
                }
                self.pop_frame();
                self.b.ins().return_(&values);
                return Ok(true);
            }

            Op::Print { s, kind, newline } => {
                let nl = self.b.ins().iconst(types::I32, newline as i64);
                match kind {
                    INT => {
                        let v = self.get(s, W);
                        self.call(rt.print_int, &[v, nl]);
                    }
                    FLOAT => {
                        let v = self.get(s, F);
                        self.call(rt.print_float, &[v, nl]);
                    }
                    BOOL => {
                        let v = self.get(s, B);
                        self.call(rt.print_bool, &[v, nl]);
                    }
                    STR => {
                        let v = self.get(s, S);
                        self.call(rt.print_str, &[v, nl]);
                    }
                    ARR => {
                        let v = self.get(s, Class::A);
                        self.call(rt.arr_print, &[v, nl]);
                    }
                    _ => {
                        self.call(rt.print_none, &[nl]);
                    }
                }
            }
            Op::PrintlnEmpty => {
                self.call(rt.print_newline, &[]);
            }
            Op::Halt => {
                if self.is_main {
                    self.release_strings(None);
                    self.pop_frame();
                    self.b.ins().return_(&[]);
                } else {
                    // Ends the whole program from inside a call.
                    self.call(rt.exit, &[]);
                    self.b.ins().trap(TrapCode::unwrap_user(1));
                }
                return Ok(true);
            }
            Op::ArrNew { d, n, kind, inner } => {
                let n = self.get(n, W);
                let kind = self.b.ins().iconst(types::I64, kind as i64);
                let inner = self.b.ins().iconst(types::I64, inner as i64);
                let site = self.b.ins().iconst(types::I32, self.site as i64);
                let v = self.call1(rt.arr_new, &[kind, inner, n, site, self.depth]);
                self.set(d, Class::A, v);
            }
            Op::ArrLit { d, first, count, kind } => {
                let slot = self.b.create_sized_stack_slot(StackSlotData::new(
                    StackSlotKind::ExplicitSlot,
                    8 * (count as u32).max(1),
                    3,
                ));
                let values = self.b.ins().stack_addr(self.s.ptr, slot, 0);
                for k in 0..count {
                    let v = self.get(first + k, kind_class(kind));
                    let w = self.as_word(v, kind);
                    self.b.ins().store(MemFlagsData::trusted(), w, values, 8 * k as i32);
                }
                let kind = self.b.ins().iconst(types::I64, kind as i64);
                let count = self.b.ins().iconst(types::I64, count as i64);
                let v = self.call1(rt.arr_lit, &[kind, count, values]);
                self.set(d, Class::A, v);
            }
            Op::ArrGetWord { d, a, i, kind } => {
                let at = self.element(a, i, kind, gexo_rt::array_get_op(kind));
                let v = self.b.ins().load(types::I64, MemFlagsData::trusted(), at, 0);
                let v = self.word_as(v, kind);
                self.set(d, kind_class(kind), v);
            }
            Op::ArrGetStr { d, a, i } => {
                let at = self.element(a, i, ARR_STR, gexo_rt::array_get_op(ARR_STR));
                let v = self.b.ins().load(self.s.ptr, MemFlagsData::trusted(), at, 0);
                self.call(rt.incref, &[v]);
                self.set(d, S, v);
            }
            Op::ArrSetWord { a, i, s, kind } => {
                let at = self.element(a, i, kind, 5);
                let v = self.get(s, kind_class(kind));
                let w = self.as_word(v, kind);
                self.b.ins().store(MemFlagsData::trusted(), w, at, 0);
            }
            Op::ArrSetStr { a, i, s } => {
                let at = self.element(a, i, ARR_STR, 5);
                let v = self.get(s, S);
                self.call(rt.incref, &[v]);
                let old = self.b.ins().load(self.s.ptr, MemFlagsData::trusted(), at, 0);
                self.b.ins().store(MemFlagsData::trusted(), v, at, 0);
                self.call(rt.decref, &[old]);
            }
            Op::ArrLen { d, a } => {
                let x = self.get(a, Class::A);
                let v = self.b.ins().load(types::I64, MemFlagsData::trusted(), x, ARR_LEN_OFFSET);
                self.set(d, W, v);
            }
            Op::ArrPushWord { .. } | Op::ArrPushStr { .. } => {
                let (a, s, kind) = match *op {
                    Op::ArrPushWord { a, s, kind } => (a, s, kind),
                    Op::ArrPushStr { a, s } => (a, s, ARR_STR),
                    _ => unreachable!(),
                };
                let x = self.get(a, Class::A);
                let v = self.get(s, kind_class(kind));
                let w = self.as_word(v, kind);
                let kind = self.b.ins().iconst(types::I64, kind as i64);
                let site = self.b.ins().iconst(types::I32, self.site as i64);
                self.call(rt.arr_push, &[x, kind, w, site, self.depth]);
            }
            Op::ArrPopWord { .. } | Op::ArrPopStr { .. } => {
                let (d, a, kind) = match *op {
                    Op::ArrPopWord { d, a, kind } => (d, a, kind),
                    Op::ArrPopStr { d, a } => (d, a, ARR_STR),
                    _ => unreachable!(),
                };
                let x = self.get(a, Class::A);
                let k = self.b.ins().iconst(types::I64, kind as i64);
                let site = self.b.ins().iconst(types::I32, self.site as i64);
                let w = self.call1(rt.arr_pop, &[x, k, site, self.depth]);
                // A popped string's reference goes to the register.
                let v = self.word_as(w, kind);
                self.set(d, kind_class(kind), v);
            }
            Op::Py { info, .. } => {
                let Instr::Py { d, .. } = *instr else { unreachable!() };
                self.py_op(info, d);
            }
            Op::ObjNew { d, class } => {
                let c = self.data(self.s.classes[class as usize]);
                let v = self.call1(rt.obj_new, &[c]);
                self.set(d, Class::A, v);
            }
            Op::ObjNull { d } => {
                let v = self.data(rt.null_obj);
                self.set(d, Class::A, v);
            }
            Op::ObjGetWord { d, o, class, field, op } => {
                let kind = self.s.program.classes[class as usize].fields[field as usize].kind;
                let at = self.field_address(o, class, field, op as i32);
                let v = self.b.ins().load(types::I64, MemFlagsData::trusted(), at, 0);
                let v = self.word_as(v, kind);
                self.set(d, kind_class(kind), v);
            }
            Op::ObjGetStr { d, o, class, field } => {
                let at = self.field_address(o, class, field, gexo_rt::array_get_op(ARR_STR));
                let v = self.b.ins().load(self.s.ptr, MemFlagsData::trusted(), at, 0);
                self.call(rt.incref, &[v]);
                self.set(d, S, v);
            }
            Op::ObjSetWord { o, s, class, field } | Op::ObjSetRef { o, s, class, field } => {
                let kind = self.s.program.classes[class as usize].fields[field as usize].kind;
                let at = self.field_address(o, class, field, 5);
                let v = self.get(s, kind_class(kind));
                let w = self.as_word(v, kind);
                self.b.ins().store(MemFlagsData::trusted(), w, at, 0);
            }
            Op::ObjSetStr { o, s, class, field } => {
                let at = self.field_address(o, class, field, 5);
                let v = self.get(s, S);
                self.call(rt.incref, &[v]);
                let old = self.b.ins().load(self.s.ptr, MemFlagsData::trusted(), at, 0);
                self.b.ins().store(MemFlagsData::trusted(), v, at, 0);
                self.call(rt.decref, &[old]);
            }
            Op::ObjCheck { o, class } => {
                self.check_class(o, class, 6);
            }

            Op::Fail { m } => {
                let msg = self.data(self.s.messages[&m]);
                let site = self.b.ins().iconst(types::I32, self.site as i64);
                self.call(rt.error_str, &[msg, site, self.depth]);
                // gx_error_str never returns.
                self.b.ins().trap(TrapCode::unwrap_user(1));
                return Ok(true);
            }
        }
        Ok(false)
    }

    /// The address of element `i` of array `a` of `kind`, after checking
    /// the kind (else error `op`, see `gexo_rt::array_op_name`) and the index.
    fn element(&mut self, a: Reg, i: Reg, kind: u8, op: i32) -> Value {
        let x = self.get(a, Class::A);
        let i = self.get(i, Class::W);
        let flags = MemFlagsData::trusted();
        let site = self.site;
        // The kind: only hand-written bytecode can get it wrong.
        let k = self.b.ins().load(types::I64, flags, x, ARR_KIND_OFFSET);
        let wrong = self.b.ins().icmp_imm_s(IntCC::NotEqual, k, kind as i64);
        let bad_kind = self.b.create_block();
        self.b.set_cold_block(bad_kind);
        let ok_kind = self.b.create_block();
        self.b.ins().brif(wrong, bad_kind, &[], ok_kind, &[]);
        self.b.switch_to_block(bad_kind);
        let op = self.b.ins().iconst(types::I32, op as i64);
        let site_v = self.b.ins().iconst(types::I32, site as i64);
        self.call(self.s.rt.arr_kind_error, &[op, site_v, self.depth]);
        self.b.ins().trap(TrapCode::unwrap_user(1));
        self.b.switch_to_block(ok_kind);
        // The index: unsigned, so a negative one is out of bounds too.
        let len = self.b.ins().load(types::I64, flags, x, ARR_LEN_OFFSET);
        let out = self.b.ins().icmp(IntCC::UnsignedGreaterThanOrEqual, i, len);
        let bad_index = self.b.create_block();
        self.b.set_cold_block(bad_index);
        self.b.append_block_param(bad_index, types::I64);
        self.b.append_block_param(bad_index, types::I64);
        let ok = self.b.create_block();
        self.b.ins().brif(out, bad_index, &[i.into(), len.into()], ok, &[]);
        self.b.switch_to_block(bad_index);
        let p = self.b.block_params(bad_index).to_vec();
        let site_v = self.b.ins().iconst(types::I32, site as i64);
        self.call(self.s.rt.arr_index_error, &[p[0], p[1], site_v, self.depth]);
        self.b.ins().trap(TrapCode::unwrap_user(1));
        self.b.switch_to_block(ok);
        let data = self.b.ins().load(self.s.ptr, flags, x, ARR_DATA_OFFSET);
        let offset = self.b.ins().ishl_imm_u(i, 3);
        let offset = if self.s.ptr == types::I64 { offset } else { self.b.ins().ireduce(self.s.ptr, offset) };
        self.b.ins().iadd(data, offset)
    }

    /// Checks that register `o` holds an object of `class` (else the
    /// runtime's error for `op`: "null object" for `null`); returns the
    /// object.
    fn check_class(&mut self, o: Reg, class: u32, op: i32) -> Value {
        let x = self.get(o, Class::A);
        let flags = MemFlagsData::trusted();
        let have = self.b.ins().load(self.s.ptr, flags, x, ARR_CLASS_OFFSET);
        let want = self.data(self.s.classes[class as usize]);
        let wrong = self.b.ins().icmp(IntCC::NotEqual, have, want);
        let bad = self.b.create_block();
        self.b.set_cold_block(bad);
        let ok = self.b.create_block();
        self.b.ins().brif(wrong, bad, &[], ok, &[]);
        self.b.switch_to_block(bad);
        let op = self.b.ins().iconst(types::I32, op as i64);
        let site = self.b.ins().iconst(types::I32, self.site as i64);
        self.call(self.s.rt.obj_error, &[x, op, site, self.depth]);
        self.b.ins().trap(TrapCode::unwrap_user(1));
        self.b.switch_to_block(ok);
        x
    }

    /// The address of a field of the object in register `o` (after
    /// checking its class, see `check_class`).
    fn field_address(&mut self, o: Reg, class: u32, field: u16, op: i32) -> Value {
        let x = self.check_class(o, class, op);
        let data = self.b.ins().load(self.s.ptr, MemFlagsData::trusted(), x, ARR_DATA_OFFSET);
        self.b.ins().iadd_imm_s(data, 8 * field as i64)
    }

    /// A value of `kind` as the 8-byte word an array slot holds.
    fn as_word(&mut self, v: Value, kind: u8) -> Value {
        match kind {
            ARR_FLOAT => self.b.ins().bitcast(types::I64, MemFlagsData::new(), v),
            ARR_BOOL => self.b.ins().uextend(types::I64, v),
            ARR_INT => v,
            _ if self.s.ptr == types::I64 => v,
            _ => self.b.ins().uextend(types::I64, v),
        }
    }

    /// The value of `kind` an 8-byte array slot holds.
    fn word_as(&mut self, w: Value, kind: u8) -> Value {
        match kind {
            ARR_FLOAT => self.b.ins().bitcast(types::F64, MemFlagsData::new(), w),
            ARR_BOOL => self.b.ins().ireduce(types::I8, w),
            ARR_INT => w,
            _ if self.s.ptr == types::I64 => w,
            _ => self.b.ins().ireduce(self.s.ptr, w),
        }
    }

    /// `x + 1` or `x - 1`, checked for overflow.
    fn step(&mut self, x: Value, inc: bool) -> Value {
        let one = self.b.ins().iconst(types::I64, 1);
        if inc {
            self.checked(x, one, |b, x, y| b.ins().sadd_overflow(x, y))
        } else {
            self.checked(x, one, |b, x, y| b.ins().ssub_overflow(x, y))
        }
    }
}

/// The class of a value of array element kind `kind`.
fn kind_class(kind: u8) -> Class {
    match kind {
        ARR_INT => Class::W,
        ARR_FLOAT => Class::F,
        ARR_BOOL => Class::B,
        ARR_STR => Class::S,
        _ => Class::A,
    }
}

/// Where a jump goes (absolute), and whether it may also go on to the next
/// instruction.
fn jump_of(op: &Op, ip: usize) -> Option<(usize, bool)> {
    let t = match *op {
        Op::Jump { t } => return Some(((ip as i64 + 1 + t as i64) as usize, false)),
        Op::JumpIfTrue { t, .. }
        | Op::JumpIfFalse { t, .. }
        | Op::JumpIfLtInt { t, .. }
        | Op::JumpIfLeInt { t, .. }
        | Op::JumpIfEqInt { t, .. }
        | Op::JumpIfNeInt { t, .. }
        | Op::JumpIfLtIntK { t, .. }
        | Op::JumpIfLeIntK { t, .. }
        | Op::JumpIfGtIntK { t, .. }
        | Op::JumpIfGeIntK { t, .. }
        | Op::JumpIfEqIntK { t, .. }
        | Op::JumpIfNeIntK { t, .. }
        | Op::IncJumpIfLtIntK { t, .. }
        | Op::IncJumpIfLeIntK { t, .. }
        | Op::DecJumpIfGtIntK { t, .. }
        | Op::DecJumpIfGeIntK { t, .. }
        | Op::IncJumpIfLtInt { t, .. }
        | Op::IncJumpIfLeInt { t, .. }
        | Op::DecJumpIfGtInt { t, .. }
        | Op::DecJumpIfGeInt { t, .. } => t,
        _ => return None,
    };
    Some(((ip as i64 + 1 + t as i64) as usize, true))
}
