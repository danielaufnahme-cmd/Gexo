//! C functions for compiled code (the JIT and native executables). The
//! translator (`gvm/src/native/translate.rs`) calls a C function directly
//! through its address, with the exact C signature; these helpers find the
//! address (`gx_c_sym`, at the first call), turn strings into C strings and
//! back, and report errors. The C types, library names and messages are in
//! `cffi.rs`, shared with the GVM's interpreters.
//!
//! Also the builtins of the module `c` (`c.box()`, `c.unbox(b)`,
//! `c.free(p)`, `c.string_at(p)`).

use super::*;
use crate::cffi::{self, CType};
use crate::text::Sink;

/// A message of up to 512 bytes, on the stack.
struct Msg {
    buf: [u8; 512],
    len: usize,
}

impl Sink for Msg {
    fn push(&mut self, b: &[u8]) {
        let n = b.len().min(self.buf.len() - self.len);
        self.buf[self.len..self.len + n].copy_from_slice(&b[..n]);
        self.len += n;
    }
}

fn msg() -> Msg {
    Msg { buf: [0; 512], len: 0 }
}

fn ctype(t: i32) -> CType {
    CType::ALL[(t as usize).min(CType::ALL.len() - 1)]
}

/// The parts of a C function's description, as the translator lays it out
/// in read-only data: `symbol\0library\0file\0file\0...\0\0`.
unsafe fn parts<'a>(desc: *const u8) -> (&'a str, &'a str, impl Iterator<Item = &'a str> + Clone) {
    let mut p = desc;
    let mut next = move || {
        let s = cffi::c_string_bytes(p);
        p = p.add(s.len() + 1);
        core::str::from_utf8(s).unwrap_or("")
    };
    let symbol = next();
    let lib = next();
    let mut files_start = desc.add(symbol.len() + lib.len() + 2);
    let files = core::iter::from_fn(move || {
        let s = cffi::c_string_bytes(files_start);
        if s.is_empty() {
            return None;
        }
        files_start = files_start.add(s.len() + 1);
        Some(core::str::from_utf8(s).unwrap_or(""))
    });
    (symbol, lib, files)
}

/// The address of a C function, looked up at its first call and kept in
/// `*slot`. A missing library or function is a runtime error at `site`.
#[no_mangle]
pub unsafe extern "C" fn gx_c_sym(desc: *const u8, slot: *mut usize, site: u32, depth: i64) -> usize {
    let (symbol, lib, files) = parts(desc);
    match cffi::resolve(lib, files.clone(), symbol) {
        Ok(address) => {
            *slot = address as usize;
            address as usize
        }
        Err(missing) => {
            let mut m = msg();
            cffi::missing_message(missing, lib, files, symbol, &mut m);
            error_at(&m.buf[..m.len], site, depth)
        }
    }
}

/// A NUL-terminated copy of a Gexo string, to pass to C (freed with
/// `gx_c_free` right after the call).
#[no_mangle]
pub unsafe extern "C" fn gx_c_cstr(s: *const GxStr, site: u32, depth: i64) -> *mut u8 {
    let bytes = str_bytes(s);
    if bytes.contains(&0) {
        error_at(cffi::NUL_IN_STRING.as_bytes(), site, depth);
    }
    let p = malloc(bytes.len() + 1) as *mut u8;
    if p.is_null() {
        error_at(b"Out of memory", NO_SITE, 0);
    }
    core::ptr::copy_nonoverlapping(bytes.as_ptr(), p, bytes.len());
    *p.add(bytes.len()) = 0;
    p
}

#[no_mangle]
pub unsafe extern "C" fn gx_c_free(p: *mut u8) {
    free(p as *mut c_void);
}

/// A new Gexo string with a copy of the C string at `p` (`""` for NULL).
/// The C string stays the C library's.
#[no_mangle]
pub unsafe extern "C" fn gx_c_str(p: *const u8) -> *mut GxStr {
    let bytes = cffi::c_string_bytes(p);
    let mut len = 0;
    cffi::lossy_pieces(bytes, |piece| len += piece.len());
    let s = str_alloc(len, len);
    let mut at = (s as *mut u8).add(STR_HEADER);
    cffi::lossy_pieces(bytes, |piece| {
        core::ptr::copy_nonoverlapping(piece.as_ptr(), at, piece.len());
        at = at.add(piece.len());
    });
    s
}

/// An int argument that does not fit its C type `t` (a `CType` number).
#[no_mangle]
pub extern "C" fn gx_c_arg_error(v: i64, t: i32, site: u32, depth: i64) -> ! {
    let mut m = msg();
    cffi::arg_range_error(v, ctype(t), &mut m);
    error_at(&m.buf[..m.len], site, depth)
}

/// An unsigned 64-bit result too big for an int.
#[no_mangle]
pub extern "C" fn gx_c_ret_error(raw: i64, t: i32, site: u32, depth: i64) -> ! {
    let mut m = msg();
    cffi::result_range_error(raw as u64, ctype(t), &mut m);
    error_at(&m.buf[..m.len], site, depth)
}

// ------------------------------------------------- the module `c` (builtins)

/// `c.box()`: room for one pointer (NULL), for out-parameters like
/// `sqlite3 **`.
#[no_mangle]
pub extern "C" fn gx_b_c_box(_site: u32, _depth: i64) -> i64 {
    // SAFETY: plain allocation.
    unsafe {
        let p = malloc(8) as *mut u64;
        if p.is_null() {
            error_at(b"Out of memory", NO_SITE, 0);
        }
        *p = 0;
        p as i64
    }
}

/// `c.unbox(b)`: the pointer stored in a box.
#[no_mangle]
pub unsafe extern "C" fn gx_b_c_unbox(b: i64, site: u32, depth: i64) -> i64 {
    if b == 0 {
        error_at(cffi::NULL_BOX.as_bytes(), site, depth);
    }
    *(b as *const i64)
}

/// `c.free(p)`: gives memory back to C (`free`); `null` does nothing.
#[no_mangle]
pub unsafe extern "C" fn gx_b_c_free(p: i64, _site: u32, _depth: i64) {
    free(p as *mut c_void);
}

/// `c.string_at(p)`: a copy of the C string at `p`.
#[no_mangle]
pub unsafe extern "C" fn gx_b_c_string_at(p: i64, site: u32, depth: i64) -> *mut GxStr {
    if p == 0 {
        error_at(cffi::NULL_STRING.as_bytes(), site, depth);
    }
    gx_c_str(p as *const u8)
}
