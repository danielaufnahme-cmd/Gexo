//! C functions in the interpreters: the bytecode's `"c_functions"` table and
//! the instruction `C_CALL [name, first, argc, d]` (like `BUILTIN`: the
//! arguments are in registers `first ..`, the result goes to `d`, `null`
//! for none).
//!
//! ```json
//! "c_functions": {"c.sqlite3.sqlite3_open": {"symbol": "sqlite3_open",
//!     "library": "sqlite3", "files": ["libsqlite3.so.0"],
//!     "params": ["str", "ptr"], "result": "i32"}}
//! ```
//!
//! A library is opened at the first call of one of its functions
//! (`gexo_rt::cffi::resolve`, with `dlopen` / `LoadLibraryA`), never linked.
//!
//! How a call is made without libffi: every C type is passed either in an
//! integer register (ints, bools, pointers, sign- or zero-extended to 64
//! bits) or in a float register (`double`; a `float` is passed as the low 32
//! bits of one). On x86-64 System V (Linux, macOS on Intel) and on AArch64
//! (Linux, macOS, Windows on ARM) integer and float arguments go into two
//! separate rows of registers, each in its own order. So calling the
//! address as `fn(i64 x 8, f64 x 8)` puts every argument where the callee
//! looks for it; the callee ignores the rest. On x86-64 System V the 7th
//! and 8th integer arguments go on the stack in the same order. Windows on
//! x86-64 passes the first four arguments by position (an integer or a
//! float register each) and the rest on the stack in 8-byte slots: there
//! each mix of int/float in the first four positions has its own function
//! type (16 of them). The result is read from the integer or the float
//! return register; narrow ints are cut to their size here. Variadic
//! functions (`printf`) and structs by value are refused by the compiler.
//! The JIT and native executables call with the exact signature instead
//! (`native/translate.rs`).

use std::cell::Cell;

use gexo_rt::cffi::{self, CType};
use serde_json::Value as Json;

use crate::builtins::Ty;

/// One C function the program calls.
pub struct CFunc {
    /// The Gexo name (`c.sqlite3.sqlite3_open`), as `C_CALL` names it.
    pub name: String,
    pub symbol: String,
    pub library: String,
    /// Library files the compiler found (tried first).
    pub files: Vec<String>,
    pub params: Vec<CType>,
    pub result: CType,
    /// The address, once looked up.
    address: Cell<usize>,
}

/// The Gexo type of a C type (verify.rs checks the registers with it).
pub fn gexo_type(t: CType) -> Ty {
    match t {
        CType::F32 | CType::F64 => Ty::Float,
        CType::Bool => Ty::Bool,
        CType::Str => Ty::Str,
        CType::Void => Ty::Void,
        _ => Ty::Int,
    }
}

/// Reads the `"c_functions"` table (absent: none).
pub fn load_table(data: &Json) -> Result<Vec<CFunc>, String> {
    let Some(table) = data.get("c_functions") else {
        return Ok(Vec::new());
    };
    let table = table.as_object().ok_or("Invalid c_functions table")?;
    let mut out = Vec::with_capacity(table.len());
    for (name, entry) in table {
        let bad = || format!("Invalid C function '{}'", name);
        let text = |key: &str| entry.get(key).and_then(Json::as_str).map(str::to_string).ok_or_else(bad);
        let ctype = |v: &Json| v.as_str().and_then(CType::parse).ok_or_else(bad);
        let params: Vec<CType> = entry
            .get("params")
            .and_then(Json::as_array)
            .ok_or_else(bad)?
            .iter()
            .map(ctype)
            .collect::<Result<_, _>>()?;
        if params.len() > cffi::MAX_PARAMS || params.contains(&CType::Void) {
            return Err(bad());
        }
        let files = match entry.get("files") {
            None => Vec::new(),
            Some(list) => list
                .as_array()
                .ok_or_else(bad)?
                .iter()
                .map(|f| f.as_str().map(str::to_string).ok_or_else(bad))
                .collect::<Result<_, _>>()?,
        };
        let symbol = text("symbol")?;
        let library = text("library")?;
        if symbol.is_empty() || symbol.contains('\0') || library.contains('\0') || files.iter().any(|f| f.contains('\0')) {
            return Err(bad());
        }
        out.push(CFunc {
            name: name.clone(),
            symbol,
            library,
            files,
            params,
            result: ctype(entry.get("result").ok_or_else(bad)?)?,
            address: Cell::new(0),
        });
    }
    Ok(out)
}

/// The index of `name` in the table.
pub fn find(table: &[CFunc], name: &str) -> Option<u16> {
    table.iter().position(|f| f.name == name).map(|i| i as u16)
}

/// An argument, as the interpreters hand it over (its Gexo value).
pub use crate::builtins::Arg;
pub use crate::builtins::Ret;

struct Text(String);

impl gexo_rt::text::Sink for Text {
    fn push(&mut self, b: &[u8]) {
        self.0.push_str(&String::from_utf8_lossy(b));
    }
}

fn text(f: impl FnOnce(&mut Text)) -> String {
    let mut t = Text(String::new());
    f(&mut t);
    t.0
}

impl CFunc {
    fn address(&self) -> Result<usize, String> {
        let a = self.address.get();
        if a != 0 {
            return Ok(a);
        }
        let files = || self.files.iter().map(String::as_str);
        match cffi::resolve(&self.library, files(), &self.symbol) {
            Ok(p) => {
                self.address.set(p as usize);
                Ok(p as usize)
            }
            Err(missing) => {
                Err(text(|t| cffi::missing_message(missing, &self.library, files(), &self.symbol, t)))
            }
        }
    }
}

/// Calls C function `f` with `args` (of the Gexo types `gexo_type` gives;
/// the callers check them).
pub fn call(f: &CFunc, args: &[Arg]) -> Result<Ret, String> {
    if cfg!(target_arch = "wasm32") {
        return Err(cffi::NO_C_PLAYGROUND.into());
    }
    let address = f.address()?;
    // Each argument as a 64-bit word, and whether it goes in a float register.
    let mut words = [0u64; cffi::MAX_PARAMS];
    let mut floats = [false; cffi::MAX_PARAMS];
    // C copies of the string arguments; they live until after the call.
    let mut strings: Vec<std::ffi::CString> = Vec::new();
    for (i, (&t, arg)) in f.params.iter().zip(args).enumerate() {
        words[i] = match (t, *arg) {
            (CType::F64, Arg::Float(x)) => {
                floats[i] = true;
                x.to_bits()
            }
            (CType::F32, Arg::Float(x)) => {
                floats[i] = true;
                (x as f32).to_bits() as u64
            }
            (CType::Bool, Arg::Bool(b)) => b as u64,
            (CType::Str, Arg::Str(s)) => {
                let c = std::ffi::CString::new(s).map_err(|_| cffi::NUL_IN_STRING.to_string())?;
                let p = c.as_ptr() as u64;
                strings.push(c);
                p
            }
            (CType::Ptr, Arg::Int(v)) => v as u64,
            (t, Arg::Int(v)) if t.is_int() => {
                if !cffi::int_fits(t, v) {
                    return Err(text(|m| cffi::arg_range_error(v, t, m)));
                }
                v as u64
            }
            _ => return Err(format!("C function '{}' got an argument of the wrong type", f.name)),
        };
    }
    let raw = invoke(address, &words[..f.params.len()], &floats[..f.params.len()], f.result.is_float())?;
    drop(strings);
    Ok(match f.result {
        CType::Void => Ret::Void,
        CType::F64 => Ret::Float(f64::from_bits(raw)),
        CType::F32 => Ret::Float(f32::from_bits(raw as u32) as f64),
        CType::Bool => Ret::Bool(raw & 0xff != 0),
        CType::Ptr => Ret::Int(raw as i64),
        // SAFETY: the C function returns a C string (or NULL).
        CType::Str => Ret::Str(unsafe { string_at(raw as *const u8) }),
        t => match cffi::int_from_raw(t, raw) {
            Some(v) => Ret::Int(v),
            None => return Err(text(|m| cffi::result_range_error(raw, t, m))),
        },
    })
}

/// A copy of the C string at `p` (`""` for NULL), invalid UTF-8 replaced
/// like compiled code does.
///
/// # Safety
/// `p` is NULL or a NUL-terminated string.
pub unsafe fn string_at(p: *const u8) -> String {
    let mut out = Vec::new();
    cffi::lossy_pieces(cffi::c_string_bytes(p), |piece| out.extend_from_slice(piece));
    String::from_utf8(out).unwrap_or_default()
}

/// Calls the C function at `address`: `words` are the arguments (a float's
/// bits where `floats` says so); the result is the raw return register.
#[cfg(all(not(target_arch = "wasm32"), not(all(windows, target_arch = "x86_64")), any(target_arch = "x86_64", target_arch = "aarch64")))]
fn invoke(address: usize, words: &[u64], floats: &[bool], float_result: bool) -> Result<u64, String> {
    let mut ints = [0i64; 8];
    let mut fls = [0f64; 8];
    let (mut ni, mut nf) = (0, 0);
    for (&w, &is_float) in words.iter().zip(floats) {
        if is_float {
            fls[nf] = f64::from_bits(w);
            nf += 1;
        } else {
            ints[ni] = w as i64;
            ni += 1;
        }
    }
    type IntFn = unsafe extern "C" fn(i64, i64, i64, i64, i64, i64, i64, i64, f64, f64, f64, f64, f64, f64, f64, f64) -> i64;
    type FloatFn = unsafe extern "C" fn(i64, i64, i64, i64, i64, i64, i64, i64, f64, f64, f64, f64, f64, f64, f64, f64) -> f64;
    let [i0, i1, i2, i3, i4, i5, i6, i7] = ints;
    let [f0, f1, f2, f3, f4, f5, f6, f7] = fls;
    // SAFETY: `address` is the C function the program declared with these
    // parameter types; see the module docs for why the extra arguments are
    // harmless.
    unsafe {
        if float_result {
            let f: FloatFn = std::mem::transmute::<usize, FloatFn>(address);
            Ok(f(i0, i1, i2, i3, i4, i5, i6, i7, f0, f1, f2, f3, f4, f5, f6, f7).to_bits())
        } else {
            let f: IntFn = std::mem::transmute::<usize, IntFn>(address);
            Ok(f(i0, i1, i2, i3, i4, i5, i6, i7, f0, f1, f2, f3, f4, f5, f6, f7) as u64)
        }
    }
}

#[cfg(all(windows, target_arch = "x86_64"))]
fn invoke(address: usize, words: &[u64], floats: &[bool], float_result: bool) -> Result<u64, String> {
    let mut w = [0u64; 8];
    w[..words.len()].copy_from_slice(words);
    let mut mask = 0usize;
    for (i, &is_float) in floats.iter().enumerate().take(4) {
        if is_float {
            mask |= 1 << i;
        }
    }
    // The first four positions: an i64 or an f64 each; the rest are stack
    // slots (an f64's bits in an i64 slot are the same bytes).
    macro_rules! arm {
        ($a:ty, $b:ty, $c:ty, $d:ty) => {{
            fn get<T: Word>(x: u64) -> T {
                T::from_word(x)
            }
            // SAFETY: see the module docs.
            unsafe {
                if float_result {
                    type F = unsafe extern "C" fn($a, $b, $c, $d, i64, i64, i64, i64) -> f64;
                    let f: F = std::mem::transmute::<usize, F>(address);
                    f(get(w[0]), get(w[1]), get(w[2]), get(w[3]), w[4] as i64, w[5] as i64, w[6] as i64, w[7] as i64)
                        .to_bits()
                } else {
                    type F = unsafe extern "C" fn($a, $b, $c, $d, i64, i64, i64, i64) -> i64;
                    let f: F = std::mem::transmute::<usize, F>(address);
                    f(get(w[0]), get(w[1]), get(w[2]), get(w[3]), w[4] as i64, w[5] as i64, w[6] as i64, w[7] as i64)
                        as u64
                }
            }
        }};
    }
    Ok(match mask {
        0 => arm!(i64, i64, i64, i64),
        1 => arm!(f64, i64, i64, i64),
        2 => arm!(i64, f64, i64, i64),
        3 => arm!(f64, f64, i64, i64),
        4 => arm!(i64, i64, f64, i64),
        5 => arm!(f64, i64, f64, i64),
        6 => arm!(i64, f64, f64, i64),
        7 => arm!(f64, f64, f64, i64),
        8 => arm!(i64, i64, i64, f64),
        9 => arm!(f64, i64, i64, f64),
        10 => arm!(i64, f64, i64, f64),
        11 => arm!(f64, f64, i64, f64),
        12 => arm!(i64, i64, f64, f64),
        13 => arm!(f64, i64, f64, f64),
        14 => arm!(i64, f64, f64, f64),
        _ => arm!(f64, f64, f64, f64),
    })
}

#[cfg(all(windows, target_arch = "x86_64"))]
trait Word {
    fn from_word(x: u64) -> Self;
}

#[cfg(all(windows, target_arch = "x86_64"))]
impl Word for i64 {
    fn from_word(x: u64) -> Self {
        x as i64
    }
}

#[cfg(all(windows, target_arch = "x86_64"))]
impl Word for f64 {
    fn from_word(x: u64) -> Self {
        f64::from_bits(x)
    }
}

#[cfg(any(target_arch = "wasm32", not(any(target_arch = "x86_64", target_arch = "aarch64"))))]
fn invoke(_: usize, _: &[u64], _: &[bool], _: bool) -> Result<u64, String> {
    Err(if cfg!(target_arch = "wasm32") { cffi::NO_C_PLAYGROUND } else { cffi::NO_C_HERE }.into())
}

// ------------------------------------------------ the module `c` (builtins)

#[cfg(not(target_arch = "wasm32"))]
extern "C" {
    fn malloc(size: usize) -> *mut std::ffi::c_void;
    fn free(p: *mut std::ffi::c_void);
}

/// `c.box()`, `c.unbox(b)`, `c.free(p)`, `c.string_at(p)` for the
/// interpreters (`builtins::call`); compiled code has `gx_b_c_*`.
pub fn builtin(name: &str, args: &[Arg]) -> Result<Ret, String> {
    if cfg!(target_arch = "wasm32") {
        return Err(cffi::NO_C_PLAYGROUND.into());
    }
    let p = match args.first() {
        Some(Arg::Int(p)) => *p,
        _ => 0,
    };
    #[cfg(not(target_arch = "wasm32"))]
    // SAFETY: C memory the program manages itself, like in C.
    unsafe {
        return Ok(match name {
            "c.box" => {
                let b = malloc(8) as *mut u64;
                if b.is_null() {
                    return Err("Out of memory".into());
                }
                *b = 0;
                Ret::Int(b as i64)
            }
            "c.unbox" if p == 0 => return Err(cffi::NULL_BOX.into()),
            "c.unbox" => Ret::Int(*(p as *const i64)),
            "c.free" => {
                free(p as *mut std::ffi::c_void);
                Ret::Void
            }
            "c.string_at" if p == 0 => return Err(cffi::NULL_STRING.into()),
            "c.string_at" => Ret::Str(string_at(p as *const u8)),
            other => return Err(format!("Unknown builtin '{other}'")),
        });
    }
    #[allow(unreachable_code)]
    {
        let _ = (name, p);
        Err(cffi::NO_C_PLAYGROUND.into())
    }
}

/// The label and help line of a runtime error from a C call, for
/// errors.rs, or None if `message` is not one.
pub fn error_help(message: &str) -> Option<(&'static str, Option<String>)> {
    use gexo_rt::cffi::{NULL_BOX, NULL_STRING, NUL_IN_STRING};
    Some(if message.contains(" does not fit in the C type ") {
        ("this number does not fit the C parameter", Some("check the value before the call; C numbers are smaller than a Gexo int".into()))
    } else if message.starts_with("the C function returned the ") {
        ("its result does not fit in an int", None)
    } else if message == NUL_IN_STRING {
        ("this string has a '\\0' in it", Some("C reads a string only up to its first '\\0'".into()))
    } else if message.starts_with("cannot load the C library ") {
        ("the C library is missing", Some("install the library on this computer, or run the program where it is installed".into()))
    } else if message.starts_with("the C library ") && message.contains(" has no function ") {
        ("this function is missing", Some("the installed version of the library is older or newer than the one the program was built with".into()))
    } else if message == NULL_BOX || message == NULL_STRING {
        ("this pointer is null", Some("check `!= null` first".into()))
    } else {
        return None;
    })
}
