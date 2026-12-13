//! The part of the runtime that compiled code calls (C ABI) and that
//! needs libc: output, strings, runtime errors. See lib.rs.

use core::cell::UnsafeCell;

use super::*;

// The standard library's builtins (`strings.upper`, `files.read`, ...).
mod stdlib;
pub use stdlib::*;
// C functions (`import c.sqlite3;`) and the module `c`.
mod c_calls;
pub use c_calls::*;

// ------------------------------------------------------------------ libc

#[allow(non_camel_case_types)]
type c_int = i32;
use core::ffi::c_void;

extern "C" {
    fn malloc(size: usize) -> *mut c_void;
    fn realloc(p: *mut c_void, size: usize) -> *mut c_void;
    fn free(p: *mut c_void);
    fn exit(code: c_int) -> !;
}

#[cfg(not(windows))]
extern "C" {
    fn write(fd: c_int, buf: *const c_void, count: usize) -> isize;
    fn isatty(fd: c_int) -> c_int;
    fn signal(signum: c_int, handler: usize) -> usize;
}

#[cfg(windows)]
extern "C" {
    #[link_name = "_write"]
    fn win_write(fd: c_int, buf: *const u8, count: u32) -> c_int;
    #[link_name = "_isatty"]
    fn isatty(fd: c_int) -> c_int;
    /// Binary mode: no "\n" -> "\r\n" translation, so output bytes match
    /// the GVM's (Rust's stdout writes raw bytes).
    fn _setmode(fd: c_int, mode: c_int) -> c_int;
}

/// Writes all of `bytes` to stdout. Returns false if stdout is closed.
fn write_all(mut bytes: &[u8]) -> bool {
    while !bytes.is_empty() {
        #[cfg(not(windows))]
        let n = unsafe { write(1, bytes.as_ptr() as *const c_void, bytes.len()) };
        #[cfg(windows)]
        let n = unsafe { win_write(1, bytes.as_ptr(), bytes.len().min(1 << 30) as u32) as isize };
        if n <= 0 {
            return false;
        }
        bytes = &bytes[n as usize..];
    }
    true
}

#[cfg(gx_staticlib)]
#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    // Nothing in here should panic; if it does, fail like a runtime error.
    write_all(b"Runtime error: internal runtime panic\n");
    unsafe { exit(1) }
}

// ---------------------------------------------------------------- output

const OUT_CAP: usize = 64 * 1024;

struct Out {
    buf: [u8; OUT_CAP],
    len: usize,
    /// Terminal: flush at every newline (like the GVM's LineWriter).
    line_buffered: bool,
}

struct OutCell(UnsafeCell<Out>);
// SAFETY: compiled Gexo code is single-threaded (see the module docs).
unsafe impl Sync for OutCell {}

static OUT: OutCell = OutCell(UnsafeCell::new(Out { buf: [0; OUT_CAP], len: 0, line_buffered: false }));

fn out() -> &'static mut Out {
    // SAFETY: single-threaded, and no caller keeps two of these alive.
    unsafe { &mut *OUT.0.get() }
}

fn flush() {
    let o = out();
    if o.len > 0 {
        let ok = write_all(&o.buf[..o.len]);
        o.len = 0;
        if !ok {
            // A closed output (e.g. `| head`) stops the program quietly,
            // like the GVM.
            unsafe { exit(0) }
        }
    }
}

fn emit(bytes: &[u8]) {
    let o = out();
    if bytes.len() > OUT_CAP - o.len {
        flush();
        if bytes.len() > OUT_CAP {
            if !write_all(bytes) {
                unsafe { exit(0) }
            }
            return;
        }
    }
    let o = out();
    o.buf[o.len..o.len + bytes.len()].copy_from_slice(bytes);
    o.len += bytes.len();
    if o.line_buffered && bytes.contains(&b'\n') {
        flush();
    }
}

/// Call once before running compiled code.
#[no_mangle]
pub extern "C" fn gx_rt_start() {
    let o = out();
    o.len = 0;
    o.line_buffered = unsafe { isatty(1) } != 0;
    // A closed output (e.g. `| head`) must end the program quietly with
    // status 0, like the GVM, not kill it with SIGPIPE (13 on Linux and macOS).
    #[cfg(not(windows))]
    unsafe {
        signal(13, 1); // SIG_IGN
    }
    #[cfg(windows)]
    unsafe {
        _setmode(1, 0x8000); // _O_BINARY
    }
}

/// Call once after compiled code returns: writes out what is buffered.
#[no_mangle]
pub extern "C" fn gx_rt_finish() {
    flush();
}

/// `HALT` outside `<main>`: writes out what is buffered and ends the
/// program with status 0.
#[no_mangle]
pub extern "C" fn gx_exit() -> ! {
    flush();
    unsafe { exit(0) }
}

unsafe fn str_bytes<'a>(s: *const GxStr) -> &'a [u8] {
    if s.is_null() {
        return &[];
    }
    core::slice::from_raw_parts((s as *const u8).add(STR_HEADER), (*s).len as usize)
}

/// Heap strings alive right now (for leak tests).
static LIVE_STRINGS: core::sync::atomic::AtomicI64 = core::sync::atomic::AtomicI64::new(0);

/// Number of heap strings not freed yet. 0 after a program ends means the
/// translator's refcounting is balanced.
#[no_mangle]
pub extern "C" fn gx_rt_live_strings() -> i64 {
    LIVE_STRINGS.load(core::sync::atomic::Ordering::Relaxed)
}

unsafe fn str_alloc(len: usize, cap: usize) -> *mut GxStr {
    let p = malloc(STR_HEADER + cap.max(1)) as *mut GxStr;
    if p.is_null() {
        error_at(b"Out of memory", NO_SITE, 0);
    }
    (*p).rc = 1;
    (*p).len = len as i64;
    (*p).cap = cap as i64;
    LIVE_STRINGS.fetch_add(1, core::sync::atomic::Ordering::Relaxed);
    p
}

#[no_mangle]
pub unsafe extern "C" fn gx_str_incref(s: *mut GxStr) {
    if !s.is_null() && (*s).rc > 0 {
        (*s).rc += 1;
    }
}

#[no_mangle]
pub unsafe extern "C" fn gx_str_decref(s: *mut GxStr) {
    if !s.is_null() && (*s).rc > 0 {
        (*s).rc -= 1;
        if (*s).rc == 0 {
            LIVE_STRINGS.fetch_sub(1, core::sync::atomic::Ordering::Relaxed);
            free(s as *mut c_void);
        }
    }
}

/// `a + b` for strings. Borrows both, returns a new owned string (rc 1).
#[no_mangle]
pub unsafe extern "C" fn gx_str_concat(a: *const GxStr, b: *const GxStr) -> *mut GxStr {
    let (x, y) = (str_bytes(a), str_bytes(b));
    let p = str_alloc(x.len() + y.len(), x.len() + y.len());
    let data = (p as *mut u8).add(STR_HEADER);
    core::ptr::copy_nonoverlapping(x.as_ptr(), data, x.len());
    core::ptr::copy_nonoverlapping(y.as_ptr(), data.add(x.len()), y.len());
    p
}

/// `s = s + b`: takes over the caller's reference to `s` and returns the
/// owned result. When nothing else shares `s` it grows in place (doubling
/// its room, like the interpreter's `String`), so a loop of `s += "x"` is
/// linear, not quadratic. Borrows `b`.
#[no_mangle]
pub unsafe extern "C" fn gx_str_append(s: *mut GxStr, b: *const GxStr) -> *mut GxStr {
    let y = str_bytes(b);
    if s.is_null() || (*s).rc != 1 {
        let p = gx_str_concat(s, b);
        gx_str_decref(s);
        return p;
    }
    let len = (*s).len as usize;
    let need = len + y.len();
    let mut p = s;
    if need > (*s).cap as usize {
        let cap = need.max(2 * (*s).cap as usize);
        p = realloc(s as *mut c_void, STR_HEADER + cap) as *mut GxStr;
        if p.is_null() {
            error_at(b"Out of memory", NO_SITE, 0);
        }
        (*p).cap = cap as i64;
    }
    core::ptr::copy_nonoverlapping(y.as_ptr(), (p as *mut u8).add(STR_HEADER + len), y.len());
    (*p).len = need as i64;
    p
}

/// The one-character string of the char with code point `c`, owned (rc 1).
/// Null if `c` is not a Unicode scalar value (the caller reports the error).
#[no_mangle]
pub unsafe extern "C" fn gx_str_from_char(c: i64) -> *mut GxStr {
    let Some(ch) = u32::try_from(c).ok().and_then(char::from_u32) else {
        return core::ptr::null_mut();
    };
    let mut buf = [0u8; 4];
    let bytes = ch.encode_utf8(&mut buf).as_bytes();
    let p = str_alloc(bytes.len(), bytes.len());
    core::ptr::copy_nonoverlapping(bytes.as_ptr(), (p as *mut u8).add(STR_HEADER), bytes.len());
    p
}

/// `a == b` for strings (1 or 0).
#[no_mangle]
pub unsafe extern "C" fn gx_str_eq(a: *const GxStr, b: *const GxStr) -> i8 {
    (a == b || str_bytes(a) == str_bytes(b)) as i8
}

/// The refcount of a string, for tests (immortal = -1, null = 0).
#[no_mangle]
pub unsafe extern "C" fn gx_str_refcount(s: *const GxStr) -> i64 {
    if s.is_null() {
        0
    } else {
        (*s).rc
    }
}

// -------------------------------------------------------------- printing

#[no_mangle]
pub extern "C" fn gx_print_int(x: i64, newline: i32) {
    let mut b = StackBuf::new();
    let _ = write!(b, "{}", x);
    if newline != 0 {
        b.push(b"\n");
    }
    emit(b.bytes());
}

#[no_mangle]
pub extern "C" fn gx_print_float(x: f64, newline: i32) {
    let mut b = StackBuf::new();
    format_float(x, &mut b);
    if newline != 0 {
        b.push(b"\n");
    }
    emit(b.bytes());
}

#[no_mangle]
pub extern "C" fn gx_print_bool(x: i8, newline: i32) {
    let s: &[u8] = match (x != 0, newline != 0) {
        (true, false) => b"true",
        (true, true) => b"true\n",
        (false, false) => b"false",
        (false, true) => b"false\n",
    };
    emit(s);
}

#[no_mangle]
pub unsafe extern "C" fn gx_print_str(s: *const GxStr, newline: i32) {
    emit(str_bytes(s));
    if newline != 0 {
        emit(b"\n");
    }
}

#[no_mangle]
pub extern "C" fn gx_print_none(newline: i32) {
    emit(if newline != 0 { b"None\n" } else { b"None" });
}

#[no_mangle]
pub extern "C" fn gx_print_newline() {
    emit(b"\n");
}

// ----------------------------------------------------------------- math

/// Float `%`: the sign follows the right side, like Python (and the GVM).
/// The translator checks for a zero divisor before calling this.
#[no_mangle]
pub extern "C" fn gx_float_mod(x: f64, y: f64) -> f64 {
    // core has no fmod; `x % y` on f64 lowers to the fmod libcall/instruction.
    let mut r = x % y;
    if r != 0.0 && (r < 0.0) != (y < 0.0) {
        r += y;
    } else if r == 0.0 {
        r = 0.0f64.copysign(y);
    }
    r
}

// --------------------------------------------------------------- errors

#[repr(transparent)]
pub struct CallSites(UnsafeCell<[u32; MAX_DEPTH]>);
// SAFETY: single-threaded (see the module docs).
unsafe impl Sync for CallSites {}

/// `gx_call_sites[d]`: the site id of the call the function running at
/// depth `d` is making right now. Compiled code writes it before every
/// call, so a runtime error can tell which calls led to it.
#[no_mangle]
#[allow(non_upper_case_globals)]
pub static gx_call_sites: CallSites = CallSites(UnsafeCell::new([0; MAX_DEPTH]));

/// The site of the call being made at depth `depth` (0 if out of range).
pub fn call_site(depth: i64) -> u32 {
    if depth < 0 || depth as usize >= MAX_DEPTH {
        return 0;
    }
    // SAFETY: single-threaded; in range.
    unsafe { (*gx_call_sites.0.get())[depth as usize] }
}

/// Reports a runtime error instead of the plain message (the GVM's JIT
/// sets one, to show the place with its line tables). Gets the message,
/// the site id and the depth of the function the error is in. The output
/// so far is already written.
pub type ErrorHook = fn(message: &[u8], site: u32, depth: i64) -> !;

struct Global<T>(UnsafeCell<T>);
// SAFETY: single-threaded (see the module docs).
unsafe impl<T> Sync for Global<T> {}

static HOOK: Global<Option<ErrorHook>> = Global(UnsafeCell::new(None));
/// Executables: where each site is, as text (see `gx_rt_sites`).
static SITES: Global<*const u8> = Global(UnsafeCell::new(core::ptr::null()));

pub fn set_error_hook(hook: ErrorHook) {
    // SAFETY: single-threaded, set before compiled code runs.
    unsafe { *HOOK.0.get() = Some(hook) }
}

/// Executables call this first: the place of every site, as
/// `[count: u32][offsets: u32 * (count + 1)][text]`, where text `i` is
/// `text[offsets[i]..offsets[i + 1]]` (empty: unknown), for example
/// `prog.gx:7:17`. Site `s` has two: `2 * s` for most errors, `2 * s + 1`
/// for division by zero (it points at the divisor).
#[no_mangle]
pub unsafe extern "C" fn gx_rt_sites(table: *const u8) {
    *SITES.0.get() = table;
}

fn site_text(index: u64) -> &'static [u8] {
    // SAFETY: the table was made by the GVM in the layout above and lives
    // as long as the program (read-only data).
    unsafe {
        let table = *SITES.0.get();
        if table.is_null() {
            return &[];
        }
        let word = |i: usize| core::ptr::read_unaligned((table as *const u32).add(i)) as usize;
        let count = word(0);
        if index >= count as u64 {
            return &[];
        }
        let index = index as usize;
        let (start, end) = (word(1 + index), word(2 + index));
        let text = table.add(4 * (count + 2));
        core::slice::from_raw_parts(text.add(start), end - start)
    }
}

fn error_at(msg: &[u8], mut site: u32, mut depth: i64) -> ! {
    flush();
    if site == NO_SITE && depth > 1 {
        // Raised on entry to a function: the error is the caller's call.
        depth -= 1;
        site = call_site(depth);
    }
    // SAFETY: single-threaded.
    if let Some(hook) = unsafe { *HOOK.0.get() } {
        hook(msg, site, depth);
    }
    emit(b"Runtime error: ");
    emit(msg);
    let zero = msg == error_message(ERR_DIV_ZERO);
    let place = site_text(2 * site as u64 + zero as u64);
    if !place.is_empty() {
        emit(b" at ");
        emit(place);
    }
    emit(b"\n");
    flush();
    unsafe { exit(1) }
}

/// Prints `Runtime error: <msg> at <place>` (after everything printed so
/// far) and exits with status 1. Never returns. `site` is where it
/// happened, `depth` the depth of the running function.
#[no_mangle]
pub extern "C" fn gx_error(code: i32, site: u32, depth: i64) -> ! {
    error_at(error_message(code), site, depth)
}

/// Same, with a message given as a Gexo string (for errors the compiler
/// spells out itself).
#[no_mangle]
pub unsafe extern "C" fn gx_error_str(msg: *const GxStr, site: u32, depth: i64) -> ! {
    error_at(str_bytes(msg), site, depth)
}

// Arrays and their garbage collector.
#[path = "array.rs"]
mod array;
pub use array::*;
// Objects: classes, `new`, `null` (on the same heap as arrays).
#[path = "object.rs"]
mod object;
pub use object::*;
// Python imports (`import py.math;`): CPython, loaded at run time.
#[path = "pyffi.rs"]
mod pyffi;
pub use pyffi::*;
