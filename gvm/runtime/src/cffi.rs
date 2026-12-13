//! C functions (`import c.sqlite3;`, `extern "m" double cos(double x);`):
//! what every engine shares. The interpreters (`gvm/src/ffi_c.rs`) and
//! compiled code (`ffi/c_calls.rs`) both use these C types, range checks,
//! library names and error texts, so every engine behaves the same.
//!
//! Libraries are opened while the program runs (`dlopen` / `LoadLibraryA`),
//! never linked: the GVM and native executables have no link-time
//! dependency on any C library. Uses only `core`.

use core::ffi::c_void;

use crate::text::Sink;

/// The C type of a parameter or result, as the bytecode's `"c_functions"`
/// table names it (`CType::parse`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u8)]
pub enum CType {
    I8,
    U8,
    I16,
    U16,
    I32,
    U32,
    I64,
    U64,
    /// C `long`: 32 bits on Windows, 64 bits elsewhere.
    Long,
    ULong,
    F32,
    F64,
    Bool,
    /// `const char *`: a Gexo string (a NUL-terminated copy is passed; a
    /// returned one is copied into a Gexo string).
    Str,
    /// Any other pointer: a Gexo `c.ptr` (an int holding the address).
    Ptr,
    Void,
}

/// The most parameters a C function may have (see `gvm/src/ffi_c.rs`).
pub const MAX_PARAMS: usize = 8;

impl CType {
    pub const ALL: [CType; 16] = [
        CType::I8,
        CType::U8,
        CType::I16,
        CType::U16,
        CType::I32,
        CType::U32,
        CType::I64,
        CType::U64,
        CType::Long,
        CType::ULong,
        CType::F32,
        CType::F64,
        CType::Bool,
        CType::Str,
        CType::Ptr,
        CType::Void,
    ];

    /// The name in the bytecode: `i32`, `f64`, `str`, `ptr`, ...
    pub fn name(self) -> &'static str {
        match self {
            CType::I8 => "i8",
            CType::U8 => "u8",
            CType::I16 => "i16",
            CType::U16 => "u16",
            CType::I32 => "i32",
            CType::U32 => "u32",
            CType::I64 => "i64",
            CType::U64 => "u64",
            CType::Long => "long",
            CType::ULong => "ulong",
            CType::F32 => "f32",
            CType::F64 => "f64",
            CType::Bool => "bool",
            CType::Str => "str",
            CType::Ptr => "ptr",
            CType::Void => "void",
        }
    }

    pub fn parse(name: &str) -> Option<CType> {
        CType::ALL.iter().copied().find(|t| t.name() == name)
    }

    /// How C writes it, for messages.
    pub fn c_name(self) -> &'static str {
        match self {
            CType::I8 => "signed char",
            CType::U8 => "unsigned char",
            CType::I16 => "short",
            CType::U16 => "unsigned short",
            CType::I32 => "int",
            CType::U32 => "unsigned int",
            CType::I64 => "long long",
            CType::U64 => "unsigned long long",
            CType::Long => "long",
            CType::ULong => "unsigned long",
            CType::F32 => "float",
            CType::F64 => "double",
            CType::Bool => "bool",
            CType::Str => "const char *",
            CType::Ptr => "void *",
            CType::Void => "void",
        }
    }

    /// Bits of an integer type (0 for the others).
    pub fn bits(self) -> u32 {
        match self {
            CType::I8 | CType::U8 => 8,
            CType::I16 | CType::U16 => 16,
            CType::I32 | CType::U32 => 32,
            CType::I64 | CType::U64 => 64,
            CType::Long | CType::ULong => {
                if cfg!(windows) {
                    32
                } else {
                    64
                }
            }
            _ => 0,
        }
    }

    pub fn is_int(self) -> bool {
        self.bits() > 0
    }

    pub fn signed(self) -> bool {
        matches!(self, CType::I8 | CType::I16 | CType::I32 | CType::I64 | CType::Long)
    }

    pub fn is_float(self) -> bool {
        matches!(self, CType::F32 | CType::F64)
    }
}

/// Whether the Gexo int `v` fits the C integer type `t`.
pub fn int_fits(t: CType, v: i64) -> bool {
    let bits = t.bits();
    if t.signed() {
        bits >= 64 || (v >= -(1i64 << (bits - 1)) && v < (1i64 << (bits - 1)))
    } else {
        v >= 0 && (bits >= 64 || v < (1i64 << bits))
    }
}

/// The Gexo int for what a C function returned in an integer register
/// (only the low `bits` of it count). `None`: an unsigned 64-bit value too
/// big for an int.
pub fn int_from_raw(t: CType, raw: u64) -> Option<i64> {
    let bits = t.bits();
    if bits >= 64 {
        return if t.signed() || raw <= i64::MAX as u64 { Some(raw as i64) } else { None };
    }
    let low = raw & ((1u64 << bits) - 1);
    if t.signed() && low >> (bits - 1) != 0 {
        Some((low | !((1u64 << bits) - 1)) as i64)
    } else {
        Some(low as i64)
    }
}

fn push_int<S: Sink + ?Sized>(v: i128, out: &mut S) {
    let mut buf = [0u8; 48];
    let mut i = buf.len();
    let negative = v < 0;
    let mut n = v.unsigned_abs();
    loop {
        i -= 1;
        buf[i] = b'0' + (n % 10) as u8;
        n /= 10;
        if n == 0 {
            break;
        }
    }
    if negative {
        i -= 1;
        buf[i] = b'-';
    }
    out.push(&buf[i..]);
}

/// `5000000000 does not fit in the C type `int``
pub fn arg_range_error<S: Sink + ?Sized>(v: i64, t: CType, out: &mut S) {
    push_int(v as i128, out);
    out.push_str(" does not fit in the C type `");
    out.push_str(t.c_name());
    out.push_str("`");
}

/// The message for an `unsigned long long` result above the biggest int.
pub fn result_range_error<S: Sink + ?Sized>(raw: u64, t: CType, out: &mut S) {
    out.push_str("the C function returned the `");
    out.push_str(t.c_name());
    out.push_str("` ");
    push_int(raw as i128, out);
    out.push_str(", which is too big for an int");
}

pub const NUL_IN_STRING: &str = "a string passed to a C function cannot contain the character '\\0'";
pub const NO_C_PLAYGROUND: &str = "C libraries are not available in the playground";
pub const NO_C_HERE: &str = "C functions cannot be called on this kind of processor yet";
pub const NULL_BOX: &str = "c.unbox got a null pointer";
pub const NULL_STRING: &str = "c.string_at got a null pointer";

/// Why a C function could not be found.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Missing {
    Library,
    Function,
    /// WebAssembly (the playground): no C at all.
    NoC,
}

/// The library names this system tries for `lib`, after the files the
/// compiler found (`files`): `libsqlite3.so` on Linux, `libsqlite3.dylib`
/// on macOS, `sqlite3.dll` on Windows. `f` gets each name (without a NUL)
/// and returns true to stop.
pub fn for_each_candidate<'a>(lib: &str, files: impl Iterator<Item = &'a str>, mut f: impl FnMut(&[&str]) -> bool) {
    for file in files {
        if !file.is_empty() && f(&[file]) {
            return;
        }
    }
    let system = matches!(lib, "c" | "m");
    if cfg!(target_os = "macos") {
        if system {
            f(&["/usr/lib/libSystem.B.dylib"]);
            return;
        }
        for (pre, post) in [
            ("lib", ".dylib"),
            ("/opt/homebrew/lib/lib", ".dylib"),
            ("/usr/local/lib/lib", ".dylib"),
            ("/usr/lib/lib", ".dylib"),
        ] {
            if f(&[pre, lib, post]) {
                return;
            }
        }
    } else if cfg!(windows) {
        if system {
            f(&["ucrtbase.dll"]);
            return;
        }
        for (pre, post) in [("", ".dll"), ("lib", ".dll"), ("lib", "-0.dll")] {
            if f(&[pre, lib, post]) {
                return;
            }
        }
    } else {
        let parts: &[&str] = match lib {
            "c" => &["libc.so.6"],
            "m" => &["libm.so.6"],
            _ => &["lib", lib, ".so"],
        };
        f(parts);
    }
}

/// `cannot load the C library `sqlite3` (tried libsqlite3.so.0, libsqlite3.so)`,
/// and the others.
pub fn missing_message<'a, S: Sink + ?Sized>(
    missing: Missing,
    lib: &str,
    files: impl Iterator<Item = &'a str>,
    symbol: &str,
    out: &mut S,
) {
    match missing {
        Missing::NoC => out.push_str(NO_C_PLAYGROUND),
        Missing::Function => {
            out.push_str("the C library `");
            out.push_str(lib);
            out.push_str("` has no function `");
            out.push_str(symbol);
            out.push_str("`");
        }
        Missing::Library => {
            out.push_str("cannot load the C library `");
            out.push_str(lib);
            out.push_str("` (tried ");
            let mut first = true;
            for_each_candidate(lib, files, |parts| {
                if !first {
                    out.push_str(", ");
                }
                first = false;
                for p in parts {
                    out.push_str(p);
                }
                false
            });
            out.push_str(")");
        }
    }
}

// ------------------------------------------------------- loading libraries

#[cfg(all(unix, not(target_arch = "wasm32")))]
#[cfg_attr(all(target_os = "linux", target_env = "gnu"), link(name = "dl"))]
extern "C" {
    fn dlopen(name: *const u8, flags: i32) -> *mut c_void;
    fn dlsym(handle: *mut c_void, name: *const u8) -> *mut c_void;
}

#[cfg(windows)]
#[link(name = "kernel32")]
extern "system" {
    fn LoadLibraryA(name: *const u8) -> *mut c_void;
    fn GetProcAddress(module: *mut c_void, name: *const u8) -> *mut c_void;
}

/// `parts` joined, NUL-terminated, in `buf` (None: too long).
fn joined<'b>(parts: &[&str], buf: &'b mut [u8; 512]) -> Option<&'b [u8]> {
    let mut n = 0;
    for p in parts {
        let b = p.as_bytes();
        if n + b.len() + 1 > buf.len() || b.contains(&0) {
            return None;
        }
        buf[n..n + b.len()].copy_from_slice(b);
        n += b.len();
    }
    buf[n] = 0;
    Some(&buf[..=n])
}

#[allow(unused_variables)]
unsafe fn open(name: &[u8]) -> *mut c_void {
    #[cfg(all(unix, not(target_arch = "wasm32")))]
    return dlopen(name.as_ptr(), 2 /* RTLD_NOW */);
    #[cfg(windows)]
    return LoadLibraryA(name.as_ptr());
    #[allow(unreachable_code)]
    core::ptr::null_mut()
}

#[allow(unused_variables)]
unsafe fn symbol(handle: *mut c_void, name: &[u8]) -> *mut c_void {
    #[cfg(all(unix, not(target_arch = "wasm32")))]
    return dlsym(handle, name.as_ptr());
    #[cfg(windows)]
    return GetProcAddress(handle, name.as_ptr());
    #[allow(unreachable_code)]
    core::ptr::null_mut()
}

/// The address of the C function `name` of the library `lib`: the first
/// candidate library (see [`for_each_candidate`]) that loads must have it.
/// For libc and libm (`c`, `m`) on Unix the GVM's own process is the last
/// resort (it always has them).
pub fn resolve<'a>(lib: &str, files: impl Iterator<Item = &'a str>, name: &str) -> Result<*mut c_void, Missing> {
    if cfg!(target_arch = "wasm32") {
        return Err(Missing::NoC);
    }
    let mut sym_buf = [0u8; 512];
    let Some(sym) = joined(&[name], &mut sym_buf) else {
        return Err(Missing::Function);
    };
    let mut buf = [0u8; 512];
    let mut handle: *mut c_void = core::ptr::null_mut();
    for_each_candidate(lib, files, |parts| {
        if let Some(file) = joined(parts, &mut buf) {
            // SAFETY: a NUL-terminated name; loading runs the library's
            // initializers, which is what using it means.
            handle = unsafe { open(file) };
        }
        !handle.is_null()
    });
    #[cfg(all(unix, not(target_arch = "wasm32")))]
    if handle.is_null() && matches!(lib, "c" | "m") {
        // SAFETY: dlopen(NULL) is the program itself.
        handle = unsafe { dlopen(core::ptr::null(), 2) };
    }
    if handle.is_null() {
        return Err(Missing::Library);
    }
    // SAFETY: a valid handle and a NUL-terminated name.
    let address = unsafe { symbol(handle, sym) };
    if address.is_null() {
        return Err(Missing::Function);
    }
    Ok(address)
}

/// The C string at `p` as UTF-8 text: invalid bytes become U+FFFD (like
/// Rust's `String::from_utf8_lossy`), so every engine reads it the same.
/// `f` gets the pieces.
pub fn lossy_pieces(mut bytes: &[u8], mut f: impl FnMut(&[u8])) {
    loop {
        match core::str::from_utf8(bytes) {
            Ok(s) => {
                f(s.as_bytes());
                return;
            }
            Err(e) => {
                let good = e.valid_up_to();
                f(&bytes[..good]);
                f("\u{fffd}".as_bytes());
                match e.error_len() {
                    Some(n) => bytes = &bytes[good + n..],
                    None => return,
                }
            }
        }
    }
}

/// The bytes of the NUL-terminated C string at `p` (empty for NULL).
///
/// # Safety
/// `p` is NULL or points to a NUL-terminated string.
pub unsafe fn c_string_bytes<'a>(p: *const u8) -> &'a [u8] {
    if p.is_null() {
        return &[];
    }
    let mut n = 0;
    while *p.add(n) != 0 {
        n += 1;
    }
    core::slice::from_raw_parts(p, n)
}
