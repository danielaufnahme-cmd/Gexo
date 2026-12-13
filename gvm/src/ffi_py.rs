//! Python imports in the interpreters: the `PY_*` instructions.
//!
//! The work is done by the runtime (`gexo_rt`'s `pyffi.rs`, shared with
//! compiled code): it loads Python, runs each instruction and converts
//! numbers, bools and strings. This file adds what is particular to the
//! interpreters: their arrays and strings, and their `py` values, which
//! live in heap slots (`heap::Elems::Py`) holding one Python reference
//! each, given back when the collector frees the slot.
//!
//! The GIL: a run takes it at its first Python instruction and gives it
//! back when the run ends (`Session`), so other threads (tests) can run
//! programs too.
//!
//! In WebAssembly (the playground) and in a GVM built without the feature
//! `native` there is no Python: every Python instruction stops the program
//! with a clear message.

use std::io::Write;

use crate::heap::Heap;
use crate::Reg;

/// One Python instruction, as loaded (`Instr::Py` indexes these).
pub struct PyInfo {
    /// `gexo_rt::PY_IMPORT` ...
    pub op: u8,
    /// The registers it reads, each with its Gexo type (`gexo_rt::PY_T_*`,
    /// plus `PY_ARRAY` per array level). The object (or module, or
    /// function) comes first.
    pub args: Vec<(Reg, u8)>,
    /// The type of the result (`PY_T_PY` for a Python value).
    pub ret: u8,
    /// The module or attribute name, NUL-terminated (empty: none).
    pub name: Vec<u8>,
    /// The interned Python string of `name`, made on first use.
    pub cache: std::cell::Cell<usize>,
}

/// The `verify` type of a value of Gexo type `code`.
pub fn type_bits(code: u8) -> u8 {
    use crate::verify::{ARR, BOOL, FLOAT, INT, STR};
    match code {
        gexo_rt::PY_T_INT | gexo_rt::PY_T_CHAR => INT,
        gexo_rt::PY_T_FLOAT => FLOAT,
        gexo_rt::PY_T_BOOL => BOOL,
        gexo_rt::PY_T_STR => STR,
        _ => ARR,
    }
}

/// The type code of a Gexo type name in the bytecode (`"int"`, `"py"`,
/// `"char[]"`, ...).
pub fn type_code(name: &str) -> Option<u8> {
    let base = name.trim_end_matches("[]");
    let depth = (name.len() - base.len()) / 2;
    let code = match base {
        "int" => gexo_rt::PY_T_INT,
        "float" => gexo_rt::PY_T_FLOAT,
        "bool" => gexo_rt::PY_T_BOOL,
        "string" => gexo_rt::PY_T_STR,
        "char" => gexo_rt::PY_T_CHAR,
        "py" => gexo_rt::PY_T_PY,
        _ => return None,
    };
    if depth > 14 {
        return None;
    }
    Some(code + gexo_rt::PY_ARRAY * depth as u8)
}

/// An argument, as a loop hands it over: a register's word (an int, a
/// float's bits, a bool, a heap handle) or a string.
#[derive(Clone, Copy)]
pub enum Arg<'a> {
    Word(u64),
    Str(&'a str),
}

/// A result: a word (an int, a float's bits, a bool, or `NULL` for
/// `None`), a string, or a new Python value to put on the heap
/// (`Heap::alloc_py`, after a collection if one is due).
pub enum Ret {
    Word(u64),
    Str(String),
    Obj(PyRef),
}

#[cfg(feature = "native")]
mod imp {
    use super::*;
    use gexo_rt::{PyObj, ARR_ARR, ARR_BOOL, ARR_FLOAT, ARR_INT, ARR_NULL, ARR_PY, ARR_STR, PY_ARRAY};
    use std::cell::Cell;

    /// One reference to a Python object, given back when dropped.
    pub struct PyRef(pub PyObj);

    impl Drop for PyRef {
        fn drop(&mut self) {
            // SAFETY: a reference we own; Python was started (it made it).
            unsafe { gexo_rt::py_decref_anywhere(self.0) }
        }
    }

    thread_local! {
        /// The GIL token of the run on this thread, once it has one.
        static TOKEN: Cell<Option<i32>> = const { Cell::new(None) };
    }

    /// Gives the GIL back when a run ends (if the run took it).
    pub struct Session;

    impl Drop for Session {
        fn drop(&mut self) {
            if let Some(token) = TOKEN.with(|t| t.take()) {
                // SAFETY: taken by `enter` on this thread.
                unsafe { gexo_rt::py_leave(token) }
            }
        }
    }

    fn enter(program: &crate::Program) -> Result<(), String> {
        if TOKEN.with(|t| t.get()).is_some() {
            return Ok(());
        }
        let config = program.python.as_ref().map_or(std::ptr::null(), |b| b.as_ptr());
        let mut why = Vec::new();
        // SAFETY: `config` is null or the program's blob (load_python).
        match unsafe { gexo_rt::py_enter(config, &mut |t: &[u8]| why.extend_from_slice(t)) } {
            Some(token) => {
                TOKEN.with(|t| t.set(Some(token)));
                Ok(())
            }
            None => Err(String::from_utf8_lossy(&why).into_owned()),
        }
    }

    /// The pending Python exception as a message (and clears it).
    fn python_error() -> String {
        let mut text = Vec::new();
        // SAFETY: called with the GIL, after a call that failed.
        unsafe { gexo_rt::py_error(&mut |t: &[u8]| text.extend_from_slice(t)) };
        String::from_utf8_lossy(&text).into_owned()
    }

    const NOT_PYTHON: &str = "not a value Python can take";

    /// A value of type `code` as a new Python reference.
    unsafe fn to_py(arg: Arg, code: u8, heap: &Heap) -> Result<PyRef, String> {
        let made = |o: PyObj| if o.is_null() { Err(python_error()) } else { Ok(PyRef(o)) };
        let w = match arg {
            Arg::Str(s) => return made(gexo_rt::py_from_str(s.as_bytes())),
            Arg::Word(w) => w,
        };
        match code {
            gexo_rt::PY_T_INT => made(gexo_rt::py_from_int(w as i64)),
            gexo_rt::PY_T_FLOAT => made(gexo_rt::py_from_float(f64::from_bits(w))),
            gexo_rt::PY_T_BOOL => made(gexo_rt::py_from_bool(w != 0)),
            gexo_rt::PY_T_CHAR => made(gexo_rt::py_from_char(w as i64)),
            gexo_rt::PY_T_STR => Err(NOT_PYTHON.into()),
            gexo_rt::PY_T_PY => {
                let a = heap.get(w)?;
                match &a.elems {
                    _ if a.kind == ARR_NULL => Ok(none()),
                    crate::heap::Elems::Py(o) => {
                        gexo_rt::py_incref(o.0);
                        Ok(PyRef(o.0))
                    }
                    _ => Err(NOT_PYTHON.into()),
                }
            }
            _ => {
                let inner = code - PY_ARRAY;
                let a = heap.get(w)?;
                if a.kind == ARR_NULL {
                    return Ok(none());
                }
                let want = match inner {
                    gexo_rt::PY_T_INT | gexo_rt::PY_T_CHAR => ARR_INT,
                    gexo_rt::PY_T_FLOAT => ARR_FLOAT,
                    gexo_rt::PY_T_BOOL => ARR_BOOL,
                    gexo_rt::PY_T_STR => ARR_STR,
                    _ => ARR_ARR,
                };
                if a.kind != want || code < PY_ARRAY {
                    return Err(NOT_PYTHON.into());
                }
                let list = made(gexo_rt::py_list(a.len()))?;
                match &a.elems {
                    crate::heap::Elems::Strs(items) => {
                        for (i, s) in items.iter().enumerate() {
                            let item = to_py(Arg::Str(s), inner, heap)?;
                            gexo_rt::py_list_set(list.0, i, item.0);
                            std::mem::forget(item);
                        }
                    }
                    crate::heap::Elems::Words(items) => {
                        for (i, &x) in items.iter().enumerate() {
                            let item = to_py(Arg::Word(x), inner, heap)?;
                            gexo_rt::py_list_set(list.0, i, item.0);
                            std::mem::forget(item);
                        }
                    }
                    _ => return Err(NOT_PYTHON.into()),
                }
                Ok(list)
            }
        }
    }

    unsafe fn none() -> PyRef {
        let o = gexo_rt::py_none();
        gexo_rt::py_incref(o);
        PyRef(o)
    }

    /// Runs one Python instruction.
    pub fn exec(program: &crate::Program, info: &PyInfo, args: &[Arg], heap: &Heap, out: &mut dyn Write) -> Result<Ret, String> {
        // Gexo's output first, so it comes before anything Python prints.
        let _ = out.flush();
        enter(program)?;
        // SAFETY: this thread holds the GIL (`enter`); every object below
        // is a reference we own (`PyRef`) or borrow from one.
        unsafe {
            let mut objects: Vec<PyRef> = Vec::with_capacity(args.len());
            for (arg, &(_, code)) in args.iter().zip(&info.args) {
                objects.push(to_py(*arg, code, heap)?);
            }
            // One spare slot in front (the vectorcall protocol may use it).
            let mut slots: Vec<PyObj> = Vec::with_capacity(objects.len() + 1);
            slots.push(std::ptr::null_mut());
            slots.extend(objects.iter().map(|o| o.0));
            let mut cache = info.cache.get() as PyObj;
            let name = if info.name.is_empty() { c"".as_ptr() as *const u8 } else { info.name.as_ptr() };
            let r = gexo_rt::py_op(info.op, name, &mut cache, slots.as_mut_ptr().add(1), objects.len());
            info.cache.set(cache as usize);
            drop(objects);
            if r.is_null() {
                return Err(python_error());
            }
            let r = PyRef(r);
            Ok(match info.ret {
                gexo_rt::PY_T_INT => {
                    let mut v = 0;
                    if !gexo_rt::py_to_int(r.0, &mut v) {
                        return Err(python_error());
                    }
                    Ret::Word(v as u64)
                }
                gexo_rt::PY_T_FLOAT => {
                    let mut v = 0.0;
                    if !gexo_rt::py_to_float(r.0, &mut v) {
                        return Err(python_error());
                    }
                    Ret::Word(v.to_bits())
                }
                gexo_rt::PY_T_BOOL => match gexo_rt::py_to_bool(r.0) {
                    v if v < 0 => return Err(python_error()),
                    v => Ret::Word(v as u64),
                },
                gexo_rt::PY_T_STR => Ret::Str(to_string(r.0)?),
                _ if r.0 == gexo_rt::py_none() => Ret::Word(crate::heap::NULL),
                _ => Ret::Obj(r),
            })
        }
    }

    unsafe fn to_string(o: PyObj) -> Result<String, String> {
        let mut text = Vec::new();
        if !gexo_rt::py_to_str(o, &mut |t: &[u8]| text.extend_from_slice(t)) {
            return Err(python_error());
        }
        Ok(String::from_utf8_lossy(&text).into_owned())
    }

    /// `str(o)` of a value on the heap, for printing.
    pub fn format(o: &PyRef, out: &mut String) -> Result<(), String> {
        // SAFETY: the value exists, so its run holds the GIL.
        out.push_str(&unsafe { to_string(o.0) }?);
        Ok(())
    }

    pub const KIND: u8 = ARR_PY;
}

#[cfg(not(feature = "native"))]
mod imp {
    use super::*;

    /// No Python here: this type has no values.
    pub enum PyRef {}

    pub struct Session;

    #[cfg(target_arch = "wasm32")]
    const UNAVAILABLE: &str = gexo_rt::PY_UNAVAILABLE_PLAYGROUND;
    #[cfg(not(target_arch = "wasm32"))]
    const UNAVAILABLE: &str = "Python imports are not available in this GVM (built without the feature `native`)";

    pub fn exec(_: &crate::Program, _: &PyInfo, _: &[Arg], _: &Heap, _: &mut dyn Write) -> Result<Ret, String> {
        Err(UNAVAILABLE.into())
    }

    pub fn format(o: &PyRef, _: &mut String) -> Result<(), String> {
        match *o {}
    }

    pub const KIND: u8 = gexo_rt::ARR_PY;
}

pub use imp::{exec, format, PyRef, Session, KIND};
