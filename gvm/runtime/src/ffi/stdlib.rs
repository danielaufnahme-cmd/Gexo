//! The standard library's builtins for compiled code (the JIT and native
//! executables). Each is `gx_b_<module>_<name>(arguments..., site, depth)`:
//! ints are `i64`, floats `f64`, bools `i8`, strings borrowed `*const GxStr`;
//! a string result is a new owned reference. `site` and `depth` say where a
//! failure is reported (like `gx_error`). The table of names and types is
//! `gvm/src/builtins.rs`; the string work itself is in `text.rs`, shared
//! with the GVM's interpreters, so every engine gives the same results.

use super::*;
use crate::text::{self, Sink};

extern "C" {
    fn sqrt(x: f64) -> f64;
    fn floor(x: f64) -> f64;
    fn ceil(x: f64) -> f64;
    fn round(x: f64) -> f64;
    fn sin(x: f64) -> f64;
    fn cos(x: f64) -> f64;
    fn tan(x: f64) -> f64;
    fn log(x: f64) -> f64;
    fn exp(x: f64) -> f64;
    fn pow(x: f64, y: f64) -> f64;

    fn fopen(path: *const u8, mode: *const u8) -> *mut c_void;
    fn fread(buf: *mut c_void, size: usize, count: usize, file: *mut c_void) -> usize;
    fn fwrite(buf: *const c_void, size: usize, count: usize, file: *mut c_void) -> usize;
    fn fclose(file: *mut c_void) -> c_int;
    fn ferror(file: *mut c_void) -> c_int;
}

#[cfg(any(target_os = "linux", target_os = "android"))]
extern "C" {
    fn __errno_location() -> *mut c_int;
}
#[cfg(any(target_os = "macos", target_os = "ios", target_os = "freebsd"))]
extern "C" {
    fn __error() -> *mut c_int;
}
#[cfg(windows)]
extern "C" {
    fn _errno() -> *mut c_int;
    #[link_name = "_access"]
    fn access(path: *const u8, mode: c_int) -> c_int;
    #[link_name = "_read"]
    fn win_read(fd: c_int, buf: *mut c_void, count: u32) -> c_int;
}
#[cfg(not(windows))]
extern "C" {
    fn access(path: *const u8, mode: c_int) -> c_int;
    fn read(fd: c_int, buf: *mut c_void, count: usize) -> isize;
}

fn errno() -> i32 {
    #[cfg(any(target_os = "linux", target_os = "android"))]
    return unsafe { *__errno_location() };
    #[cfg(any(target_os = "macos", target_os = "ios", target_os = "freebsd"))]
    return unsafe { *__error() };
    #[cfg(windows)]
    return unsafe { *_errno() };
    #[allow(unreachable_code)]
    0
}

fn set_errno_zero() {
    #[cfg(any(target_os = "linux", target_os = "android"))]
    unsafe {
        *__errno_location() = 0
    };
    #[cfg(any(target_os = "macos", target_os = "ios", target_os = "freebsd"))]
    unsafe {
        *__error() = 0
    };
    #[cfg(windows)]
    unsafe {
        *_errno() = 0
    };
}

/// A new heap string that grows as text is pushed.
struct Builder {
    p: *mut GxStr,
}

impl Builder {
    fn new(cap: usize) -> Self {
        Builder {
            p: unsafe { str_alloc(0, cap.max(16)) },
        }
    }

    fn finish(self) -> *mut GxStr {
        self.p
    }

    fn bytes(&self) -> &[u8] {
        unsafe { str_bytes(self.p) }
    }
}

impl Sink for Builder {
    fn push(&mut self, b: &[u8]) {
        unsafe {
            let len = (*self.p).len as usize;
            let need = len + b.len();
            if need > (*self.p).cap as usize {
                let cap = need.max(2 * (*self.p).cap as usize);
                let p = realloc(self.p as *mut c_void, STR_HEADER + cap) as *mut GxStr;
                if p.is_null() {
                    error_at(b"Out of memory", NO_SITE, 0);
                }
                (*p).cap = cap as i64;
                self.p = p;
            }
            core::ptr::copy_nonoverlapping(
                b.as_ptr(),
                (self.p as *mut u8).add(STR_HEADER + len),
                b.len(),
            );
            (*self.p).len = need as i64;
        }
    }
}

/// A Gexo string as `&str` (compiled code only makes valid UTF-8).
unsafe fn text_of<'a>(s: *const GxStr) -> &'a str {
    core::str::from_utf8_unchecked(str_bytes(s))
}

fn new_str(s: &str) -> *mut GxStr {
    let mut b = Builder::new(s.len());
    b.push_str(s);
    b.finish()
}

/// Stops the program with the message the builder holds.
fn fail_with(b: Builder, site: u32, depth: i64) -> ! {
    // Never freed: the program ends here.
    error_at(b.bytes(), site, depth)
}

// ------------------------------------------------------------------- math

#[no_mangle]
pub extern "C" fn gx_b_math_pow(base: i64, exponent: i64, site: u32, depth: i64) -> i64 {
    match text::int_pow(base, exponent) {
        Ok(v) => v,
        Err(message) => error_at(message.as_bytes(), site, depth),
    }
}

macro_rules! float_fn {
    ($name:ident, $f:ident) => {
        #[no_mangle]
        pub extern "C" fn $name(x: f64, _site: u32, _depth: i64) -> f64 {
            unsafe { $f(x) }
        }
    };
}
float_fn!(gx_b_math_sqrt, sqrt);
float_fn!(gx_b_math_floor, floor);
float_fn!(gx_b_math_ceil, ceil);
float_fn!(gx_b_math_round, round);
float_fn!(gx_b_math_sin, sin);
float_fn!(gx_b_math_cos, cos);
float_fn!(gx_b_math_tan, tan);
float_fn!(gx_b_math_log, log);
float_fn!(gx_b_math_exp, exp);

#[no_mangle]
pub extern "C" fn gx_b_math_fpow(x: f64, y: f64, _site: u32, _depth: i64) -> f64 {
    unsafe { pow(x, y) }
}

#[no_mangle]
pub extern "C" fn gx_b_math_to_int(x: f64, site: u32, depth: i64) -> i64 {
    match text::float_to_int(x) {
        Some(v) => v,
        None => {
            let mut b = Builder::new(64);
            text::float_to_int_error(x, &mut b);
            fail_with(b, site, depth)
        }
    }
}

#[no_mangle]
pub extern "C" fn gx_b_math_to_float(x: i64, _site: u32, _depth: i64) -> f64 {
    x as f64
}

// ---------------------------------------------------------------- strings

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_len(s: *const GxStr, _site: u32, _depth: i64) -> i64 {
    text::len(text_of(s))
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_upper(
    s: *const GxStr,
    _site: u32,
    _depth: i64,
) -> *mut GxStr {
    let t = text_of(s);
    let mut b = Builder::new(t.len());
    text::upper(t, &mut b);
    b.finish()
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_lower(
    s: *const GxStr,
    _site: u32,
    _depth: i64,
) -> *mut GxStr {
    let t = text_of(s);
    let mut b = Builder::new(t.len());
    text::lower(t, &mut b);
    b.finish()
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_trim(s: *const GxStr, _site: u32, _depth: i64) -> *mut GxStr {
    new_str(text::trim(text_of(s)))
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_index_of(
    s: *const GxStr,
    part: *const GxStr,
    _site: u32,
    _depth: i64,
) -> i64 {
    text::index_of(text_of(s), text_of(part))
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_starts_with(
    s: *const GxStr,
    part: *const GxStr,
    _site: u32,
    _depth: i64,
) -> i8 {
    text_of(s).starts_with(text_of(part)) as i8
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_ends_with(
    s: *const GxStr,
    part: *const GxStr,
    _site: u32,
    _depth: i64,
) -> i8 {
    text_of(s).ends_with(text_of(part)) as i8
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_substring(
    s: *const GxStr,
    start: i64,
    end: i64,
    site: u32,
    depth: i64,
) -> *mut GxStr {
    let t = text_of(s);
    match text::substring(t, start, end) {
        Some(part) => new_str(part),
        None => {
            let mut b = Builder::new(80);
            text::substring_error(t, start, end, &mut b);
            fail_with(b, site, depth)
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_replace(
    s: *const GxStr,
    old: *const GxStr,
    new: *const GxStr,
    site: u32,
    depth: i64,
) -> *mut GxStr {
    let t = text_of(s);
    let mut b = Builder::new(t.len());
    if !text::replace(t, text_of(old), text_of(new), &mut b) {
        error_at(text::REPLACE_EMPTY.as_bytes(), site, depth);
    }
    b.finish()
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_to_int(s: *const GxStr, site: u32, depth: i64) -> i64 {
    let t = text_of(s);
    match text::parse_int(t) {
        Some(v) => v,
        None => {
            let mut b = Builder::new(64);
            text::parse_error(t, "an int", &mut b);
            fail_with(b, site, depth)
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_strings_to_float(s: *const GxStr, site: u32, depth: i64) -> f64 {
    let t = text_of(s);
    match text::parse_float(t) {
        Some(v) => v,
        None => {
            let mut b = Builder::new(64);
            text::parse_error(t, "a float", &mut b);
            fail_with(b, site, depth)
        }
    }
}

#[no_mangle]
pub extern "C" fn gx_b_strings_from_int(x: i64, _site: u32, _depth: i64) -> *mut GxStr {
    let mut b = Builder::new(24);
    text::write_int(x, &mut b);
    b.finish()
}

#[no_mangle]
pub extern "C" fn gx_b_strings_from_float(x: f64, _site: u32, _depth: i64) -> *mut GxStr {
    let mut b = Builder::new(32);
    text::write_float(x, &mut b);
    b.finish()
}

// ------------------------------------------------------------------ files

/// `path` as a NUL-terminated C string (in a builder, so it is freed with it).
unsafe fn c_path(path: *const GxStr) -> Builder {
    let mut b = Builder::new((*path).len as usize + 1);
    b.push(str_bytes(path));
    b.push(b"\0");
    b
}

fn file_failure(verb: &str, path: &str, errno: i32, site: u32, depth: i64) -> ! {
    let mut b = Builder::new(64);
    text::file_error_start(verb, path, &mut b);
    text::os_error_text(errno, &mut b);
    fail_with(b, site, depth)
}

/// The path holds a NUL byte: no such file can exist.
fn has_nul(path: &str) -> bool {
    path.as_bytes().contains(&0)
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_files_read(path: *const GxStr, site: u32, depth: i64) -> *mut GxStr {
    let shown = text_of(path);
    if has_nul(shown) {
        file_failure("read", shown, 2, site, depth);
    }
    let c = c_path(path);
    set_errno_zero();
    let file = fopen(c.bytes().as_ptr(), c"rb".as_ptr().cast());
    gx_str_decref(c.finish());
    if file.is_null() {
        file_failure("read", shown, errno(), site, depth);
    }
    let mut b = Builder::new(4096);
    let mut chunk = [0u8; 8192];
    loop {
        let n = fread(chunk.as_mut_ptr() as *mut c_void, 1, chunk.len(), file);
        b.push(&chunk[..n]);
        if n < chunk.len() {
            if ferror(file) != 0 {
                let e = errno();
                fclose(file);
                file_failure("read", shown, e, site, depth);
            }
            break;
        }
    }
    fclose(file);
    if core::str::from_utf8(b.bytes()).is_err() {
        let mut m = Builder::new(64);
        text::file_error_start("read", shown, &mut m);
        m.push_str(text::NOT_UTF8);
        fail_with(m, site, depth);
    }
    b.finish()
}

unsafe fn put(
    path: *const GxStr,
    data: *const GxStr,
    mode: &[u8],
    verb: &str,
    site: u32,
    depth: i64,
) {
    let shown = text_of(path);
    if has_nul(shown) {
        file_failure(verb, shown, 2, site, depth);
    }
    let c = c_path(path);
    set_errno_zero();
    let file = fopen(c.bytes().as_ptr(), mode.as_ptr());
    gx_str_decref(c.finish());
    if file.is_null() {
        file_failure(verb, shown, errno(), site, depth);
    }
    let bytes = str_bytes(data);
    let written = if bytes.is_empty() {
        0
    } else {
        fwrite(bytes.as_ptr() as *const c_void, 1, bytes.len(), file)
    };
    let e = errno();
    let closed = fclose(file);
    if written != bytes.len() || closed != 0 {
        let e = if e != 0 { e } else { errno() };
        file_failure(verb, shown, e, site, depth);
    }
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_files_write(
    path: *const GxStr,
    data: *const GxStr,
    site: u32,
    depth: i64,
) {
    put(path, data, b"wb\0", "write to", site, depth)
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_files_append(
    path: *const GxStr,
    data: *const GxStr,
    site: u32,
    depth: i64,
) {
    put(path, data, b"ab\0", "append to", site, depth)
}

#[no_mangle]
pub unsafe extern "C" fn gx_b_files_exists(path: *const GxStr, _site: u32, _depth: i64) -> i8 {
    if has_nul(text_of(path)) {
        return 0;
    }
    let c = c_path(path);
    let found = access(c.bytes().as_ptr(), 0) == 0;
    gx_str_decref(c.finish());
    found as i8
}

// ------------------------------------------------------------------- input

const IN_CAP: usize = 16 * 1024;

struct In {
    buf: [u8; IN_CAP],
    start: usize,
    end: usize,
    /// No more input (read returned 0 or failed).
    closed: bool,
    /// `io.at_end()`: the last `read_line` found nothing.
    at_end: bool,
}

static IN: Global<In> = Global(UnsafeCell::new(In {
    buf: [0; IN_CAP],
    start: 0,
    end: 0,
    closed: false,
    at_end: false,
}));

/// Refills the input buffer; false at the end of the input.
fn fill(input: &mut In) -> bool {
    if input.closed {
        return false;
    }
    #[cfg(not(windows))]
    let n = unsafe { read(0, input.buf.as_mut_ptr() as *mut c_void, IN_CAP) };
    #[cfg(windows)]
    let n = unsafe { win_read(0, input.buf.as_mut_ptr() as *mut c_void, IN_CAP as u32) as isize };
    if n <= 0 {
        input.closed = true;
        return false;
    }
    input.start = 0;
    input.end = n as usize;
    true
}

#[no_mangle]
pub extern "C" fn gx_b_io_read_line(site: u32, depth: i64) -> *mut GxStr {
    // What was printed so far (a question) shows before waiting.
    flush();
    // SAFETY: single-threaded.
    let input = unsafe { &mut *IN.0.get() };
    let mut b = Builder::new(64);
    let mut any = false;
    loop {
        if input.start == input.end && !fill(input) {
            break;
        }
        any = true;
        let chunk = &input.buf[input.start..input.end];
        match chunk.iter().position(|&c| c == b'\n') {
            Some(i) => {
                b.push(&chunk[..i]);
                input.start += i + 1;
                break;
            }
            None => {
                b.push(chunk);
                input.start = input.end;
            }
        }
    }
    input.at_end = !any;
    let p = b.finish();
    unsafe {
        let len = (*p).len as usize;
        if len > 0 && str_bytes(p)[len - 1] == b'\r' {
            (*p).len -= 1;
        }
        if core::str::from_utf8(str_bytes(p)).is_err() {
            error_at(text::INPUT_NOT_UTF8.as_bytes(), site, depth);
        }
    }
    p
}

#[no_mangle]
pub extern "C" fn gx_b_io_at_end(_site: u32, _depth: i64) -> i8 {
    // SAFETY: single-threaded.
    unsafe { (*IN.0.get()).at_end as i8 }
}
