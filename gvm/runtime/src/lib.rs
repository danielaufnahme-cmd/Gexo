//! The Gexo native runtime: everything compiled Gexo code calls into.
//!
//! One source, used two ways:
//!
//! * JIT (the GVM, `gvm/src/native/jit.rs`): linked into the GVM as a normal
//!   Rust library. The JIT is told the address of every `gx_*` function.
//!   The GVM's interpreters use `format_float_to` from here too, so every
//!   engine prints floats the same way.
//! * Native executables (`gexo build --native`): `gvm/build.rs` compiles this
//!   same file with `rustc --crate-type staticlib --cfg gx_staticlib
//!   -C panic=abort` into one small object (no Rust std, only libc), which
//!   is embedded in the GVM and linked into every executable.
//!
//! It uses only `core` plus a handful of libc functions (`write`, `malloc`,
//! `realloc`, `free`, `exit`, `isatty`, `signal`), so the embedded object is about
//! 300 KB instead of the
//! ~20 MB a std staticlib would be, and it works the same on Linux, macOS and
//! Windows (UCRT).
//!
//! Single-threaded by design: compiled Gexo code runs on one thread, so the
//! output buffer is a plain static without locking.
//!
//! The C ABI (in `ffi.rs`) is the contract with
//! `gvm/src/native/translate.rs`: a new helper goes there, into `translate`
//! (an `import`) and into `jit::runtime_symbols`.

#![no_std]
#![allow(clippy::missing_safety_doc)]

use core::fmt::Write as _;

// Everything that needs libc (output, strings, errors): the feature `ffi`
// (on by default). Without it only the float formatting is left, which is
// all the GVM's interpreters need, e.g. in a WebAssembly build.
#[cfg(feature = "ffi")]
mod ffi;
// The standard library's string work, shared by every engine (no libc).
pub mod text;
// C functions (`import c.sqlite3;`): C types, library loading, messages.
pub mod cffi;
#[cfg(feature = "ffi")]
pub use ffi::*;

/// A small stack buffer that `core::fmt` can write into.
struct StackBuf {
    buf: [u8; 128],
    len: usize,
}

impl StackBuf {
    fn new() -> Self {
        StackBuf { buf: [0; 128], len: 0 }
    }
    fn bytes(&self) -> &[u8] {
        &self.buf[..self.len]
    }
    fn push(&mut self, b: &[u8]) {
        let n = b.len().min(self.buf.len() - self.len);
        self.buf[self.len..self.len + n].copy_from_slice(&b[..n]);
        self.len += n;
    }
}

impl core::fmt::Write for StackBuf {
    fn write_str(&mut self, s: &str) -> core::fmt::Result {
        self.push(s.as_bytes());
        Ok(())
    }
}

// ------------------------------------------------------------ formatting

/// Formats a float exactly like Python's `repr`: the shortest digits that
/// read back as the same number, always with a decimal point (`3.0`, `0.1`),
/// an exponent only for very big or small numbers (`1e+16`, `1.5e-05`).
/// The GVM's interpreter and compiled code both print floats with this.
fn format_float(x: f64, out: &mut StackBuf) {
    if x.is_nan() {
        return out.push(b"nan");
    }
    if x.is_infinite() {
        return out.push(if x > 0.0 { b"inf" } else { b"-inf" });
    }
    if x == 0.0 {
        return out.push(if x.is_sign_negative() { b"-0.0" } else { b"0.0" });
    }
    let mut digits = [0u8; 32];
    let (n, exp) = shortest_digits(x.abs(), &mut digits);
    let digits = &digits[..n];
    let n = n as i32;
    if x < 0.0 {
        out.push(b"-");
    }
    if (-4..16).contains(&exp) {
        let point = exp + 1; // digits before the decimal point
        if point <= 0 {
            out.push(b"0.");
            for _ in 0..-point {
                out.push(b"0");
            }
            out.push(digits);
        } else if point >= n {
            out.push(digits);
            for _ in 0..point - n {
                out.push(b"0");
            }
            out.push(b".0");
        } else {
            let p = point as usize;
            out.push(&digits[..p]);
            out.push(b".");
            out.push(&digits[p..]);
        }
    } else {
        out.push(&digits[..1]);
        if n > 1 {
            out.push(b".");
            out.push(&digits[1..]);
        }
        let _ = write!(out, "e{}{:02}", if exp < 0 { '-' } else { '+' }, exp.abs());
    }
}

/// The shortest decimal digits of `x` (finite, > 0) that read back as `x`,
/// as ASCII into `digits`: returns (number of digits, exponent of the first
/// digit). `x = d.ddd * 10^exp`.
///
/// Rust's `{:e}` gives the shortest digits too, but when two candidates of
/// that length are exactly equally close to `x` it takes the larger one,
/// while Python (David Gay's dtoa) takes the one whose last digit is even:
/// `568082211600105.25` is `...105.2` in Python. So on an exact tie this
/// switches to the even neighbour.
fn shortest_digits(x: f64, digits: &mut [u8; 32]) -> (usize, i32) {
    let mut sci = StackBuf::new();
    let _ = write!(sci, "{:e}", x);
    let sci = sci.bytes();
    let e_at = sci.iter().position(|&c| c == b'e').unwrap_or(sci.len());
    let mut exp: i32 = 0;
    let mut neg_exp = false;
    for &c in &sci[e_at + 1..] {
        if c == b'-' {
            neg_exp = true;
        } else {
            exp = exp * 10 + (c - b'0') as i32;
        }
    }
    if neg_exp {
        exp = -exp;
    }
    let mut n = 0usize;
    let mut d: u64 = 0;
    for &c in &sci[..e_at] {
        if c.is_ascii_digit() {
            digits[n] = c;
            d = d * 10 + (c - b'0') as u64;
            n += 1;
        }
    }
    if d % 2 == 1 && n <= 17 {
        for neighbour in [d - 1, d + 1] {
            // The midpoint between `d` and its neighbour, one digit longer:
            // `x` must be exactly that number for a tie.
            let mid = if neighbour < d { d * 10 - 5 } else { d * 10 + 5 };
            if neighbour == 0 || !exactly(x, mid, exp - n as i32) {
                continue;
            }
            let (mut m, mut e) = (neighbour, exp);
            let mut len = 0;
            let mut t = m;
            while t > 0 {
                len += 1;
                t /= 10;
            }
            if len > n {
                e += 1; // 99 + 1 = 100
            }
            while m % 10 == 0 {
                m /= 10;
                len -= 1;
            }
            let mut buf = [0u8; 32];
            for i in (0..len).rev() {
                buf[i] = b'0' + (m % 10) as u8;
                m /= 10;
            }
            // It must also read back as `x` (the gap to the next float can
            // differ on the two sides of a power of two).
            let mut text = StackBuf::new();
            text.push(&buf[..len]);
            let _ = write!(text, "e{}", e - len as i32 + 1);
            let back = core::str::from_utf8(text.bytes()).ok().and_then(|s| s.parse::<f64>().ok());
            if back == Some(x) {
                digits[..len].copy_from_slice(&buf[..len]);
                return (len, e);
            }
        }
    }
    (n, exp)
}

/// True if `x` (finite, > 0) is exactly `mid * 10^e10` (`mid` odd).
fn exactly(x: f64, mid: u64, e10: i32) -> bool {
    // x = m * 2^e2 with m odd.
    let bits = x.to_bits();
    let biased = ((bits >> 52) & 0x7ff) as i32;
    let frac = bits & ((1u64 << 52) - 1);
    let (mut m, mut e2) = if biased == 0 { (frac, -1074) } else { (frac | (1u64 << 52), biased - 1075) };
    let tz = m.trailing_zeros();
    m >>= tz;
    e2 += tz as i32;
    // mid * 10^e10 = mid * 5^e10 * 2^e10, and mid * 5^k is odd, so the powers
    // of two must match.
    if e2 != e10 {
        return false;
    }
    let pow5 = |k: u32| -> Option<u128> {
        let mut p: u128 = 1;
        for _ in 0..k {
            p = p.checked_mul(5)?;
        }
        Some(p)
    };
    if e10 >= 0 {
        pow5(e10 as u32).and_then(|p| p.checked_mul(mid as u128)) == Some(m as u128)
    } else {
        pow5((-e10) as u32).and_then(|p| p.checked_mul(m as u128)) == Some(mid as u128)
    }
}

/// `format_float` into a fixed buffer, for tests in the host crate.
pub fn format_float_to(x: f64, dst: &mut [u8]) -> usize {
    let mut b = StackBuf::new();
    format_float(x, &mut b);
    let n = b.len.min(dst.len());
    dst[..n].copy_from_slice(&b.buf[..n]);
    n
}

// --------------------------------------------------------------- strings

/// A Gexo string. Registers hold a `*mut GxStr` (null = never written).
///
/// `rc < 0` marks an immortal string (a literal in the program's read-only
/// data): `incref`/`decref` leave it alone and it is never freed. Literals
/// are emitted by the translator with exactly this layout:
/// `[rc: i64 = -1][len: i64][cap: i64 = len][bytes...]`, 8-byte aligned.
#[repr(C)]
pub struct GxStr {
    pub rc: i64,
    pub len: i64,
    /// Bytes allocated after the header (heap strings grow in place).
    pub cap: i64,
    // followed by `cap` bytes, the first `len` of them UTF-8
}

pub const STR_HEADER: usize = 24;
pub const IMMORTAL: i64 = -1;

// --------------------------------------------------------------- errors

/// Error codes the translator passes to `gx_error`.
pub const ERR_OVERFLOW: i32 = 1;
pub const ERR_DIV_ZERO: i32 = 2;
pub const ERR_CALL_DEPTH: i32 = 3;
pub const ERR_INVALID_CHAR: i32 = 4;

/// The site argument of a call-depth error raised on entry to a function:
/// the error is at the call in the caller (`gx_call_sites[depth - 1]`).
pub const NO_SITE: u32 = u32::MAX;

/// Size of `gx_call_sites`: one slot per possible depth (the GVM allows
/// 1000 frames; the callee that finds itself at 1001 reports the error).
pub const MAX_DEPTH: usize = 1002;

/// The messages of the error codes (the same text as the GVM's).
pub fn error_message(code: i32) -> &'static [u8] {
    match code {
        ERR_OVERFLOW => b"integer overflow",
        ERR_DIV_ZERO => b"division by zero",
        ERR_CALL_DEPTH => b"maximum call depth exceeded",
        ERR_INVALID_CHAR => b"invalid character code",
        _ => b"unknown error",
    }
}

// --------------------------------------------------------------- arrays

/// The element kind of an array: what its slots hold. Used by compiled code
/// (`GxArr::kind`, see array.rs) and by the GVM's heap (`gvm/src/heap.rs`).
pub const ARR_INT: u8 = 1;
pub const ARR_FLOAT: u8 = 2;
pub const ARR_BOOL: u8 = 3;
pub const ARR_STR: u8 = 4;
/// Arrays of arrays (`int[][]`): the slots hold arrays, whose own kind is
/// checked when an element is read.
pub const ARR_ARR: u8 = 5;

/// An object of a class (`GxArr::kind` of an object, see object.rs): its
/// slots are its fields, the class says what each one holds.
pub const ARR_OBJ: u8 = 6;
/// The kind of `null`, the one "no object" value (`gx_null_obj`): an empty
/// heap value that every array and object operation refuses.
pub const ARR_NULL: u8 = 7;

// ------------------------------------------------------- Python values

/// A Python object (`py`, see pyffi.rs): a `GxArr` whose `data[0]` is the
/// `PyObject*` (one reference); `len` is 0, so the collector never looks
/// inside, and freeing it gives the reference back to Python.
pub const ARR_PY: u8 = 12;

/// The Python instructions (`PY_*`, docs/language/bytecode.md), as the
/// engines and the runtime number them.
pub const PY_IMPORT: u8 = 1;
pub const PY_GETATTR: u8 = 2;
pub const PY_CALL: u8 = 3;
pub const PY_CALL_METHOD: u8 = 4;
pub const PY_GETITEM: u8 = 5;
pub const PY_FROM: u8 = 6;
pub const PY_TO: u8 = 7;
pub const PY_LIST: u8 = 8;
pub const PY_LEN: u8 = 9;
pub const PY_EQ: u8 = 10;

/// The Gexo type of a value going into Python or coming out: one of these,
/// plus `PY_ARRAY * depth` for an array (`int[]` is `PY_T_INT + PY_ARRAY`).
pub const PY_T_INT: u8 = 1;
pub const PY_T_FLOAT: u8 = 2;
pub const PY_T_BOOL: u8 = 3;
pub const PY_T_STR: u8 = 4;
pub const PY_T_CHAR: u8 = 5;
pub const PY_T_PY: u8 = 6;
pub const PY_ARRAY: u8 = 16;

/// The message when Python cannot be used at all (WebAssembly, or a GVM
/// built without the `native` feature).
pub const PY_UNAVAILABLE_PLAYGROUND: &str = "Python imports are not available in the playground";

/// The message of every field read or write (and method call) on `null`.
pub const NULL_OBJECT: &str = "null object";

/// The bytecode name of an object operation, for a type mismatch (only
/// hand-written bytecode can cause one): `OBJ_GET_<kind>` is
/// `array_get_op(kind)`, then OBJ_SET and OBJ_CHECK.
pub fn object_op_name(op: i32) -> &'static str {
    match op {
        0 => "OBJ_GET_INT",
        1 => "OBJ_GET_FLOAT",
        2 => "OBJ_GET_BOOL",
        3 => "OBJ_GET_STR",
        4 => "OBJ_GET_REF",
        5 => "OBJ_SET",
        _ => "OBJ_CHECK",
    }
}

/// A class as compiled code sees it, laid out as bytes with no pointers
/// (so it can sit in an executable's data): `u32` field count `n`, `u32`
/// name length, then `n` field kinds (`ARR_INT` ... `ARR_STR`, or `ARR_ARR`
/// for an object or an array; plus `CLASS_CHAR` if the field's type is
/// `char`, `char[]`, ...: printed as characters), then the name, then each
/// field's name as `u32` length and bytes. Written by the GVM
/// (`native/translate.rs`), read by the runtime (`object.rs`).
pub const CLASS_KINDS_OFFSET: usize = 8;
pub const CLASS_CHAR: u8 = 0x80;

/// The most elements an array can have (2 GB of 8-byte slots).
pub const MAX_ARRAY_LEN: i64 = 1 << 28;

/// The bytecode name of an array operation, for the message of a kind
/// mismatch (only hand-written bytecode can cause one).
pub fn array_op_name(op: i32) -> &'static str {
    match op {
        0 => "ARR_GET_INT",
        1 => "ARR_GET_FLOAT",
        2 => "ARR_GET_BOOL",
        3 => "ARR_GET_STR",
        4 => "ARR_GET_ARR",
        5 => "ARR_SET",
        6 => "ARR_PUSH",
        7 => "ARR_POP_INT",
        8 => "ARR_POP_FLOAT",
        9 => "ARR_POP_BOOL",
        10 => "ARR_POP_STR",
        11 => "ARR_POP_ARR",
        _ => "ARR_LIT",
    }
}

/// Arrays nested deeper than this print as `[...]`.
pub const MAX_PRINT_DEPTH: usize = 1000;

/// The op code of `ARR_GET_<kind>` (+ 7 for `ARR_POP_<kind>`).
pub fn array_get_op(kind: u8) -> i32 {
    kind as i32 - 1
}
