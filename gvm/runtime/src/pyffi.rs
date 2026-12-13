//! Python imports (`import py.math;`): CPython, loaded while the program
//! runs. Used by every engine: compiled code (JIT and executables) calls
//! `gx_py_op`; the GVM's interpreters (`gvm/src/ffi_py.rs`) call the `py_*`
//! functions below.
//!
//! Nothing here is linked against Python. The first Python instruction a
//! program runs opens the Python library (`dlopen` / `LoadLibraryExW`) that
//! the compiler recorded in the bytecode (`"python"`: the library, its home
//! folder and `sys.path` of the Python that runs `gexo`), finds the C API
//! functions it needs by name (`dlsym`; only long-stable functions that
//! every Python 3.9+ exports), and starts the interpreter. A program
//! without Python instructions never gets here, so it neither loads Python
//! nor gets slower.
//!
//! `GEXO_PYTHON_LIB` (a path to libpython / python3X.dll) replaces the
//! recorded library. If neither can be opened (an executable copied to a
//! computer without that Python), the library of the same Python version is
//! looked for by its usual name; if that fails too, the instruction stops
//! the program with `Python is not available: ...`.
//!
//! Values: a `py` value is a `GxArr` of kind `ARR_PY` holding one reference
//! to its `PyObject` in `data[0]` (compiled code), or a heap slot holding
//! one (the interpreters). The collector frees it like an array; freeing
//! gives the reference back (`Py_DecRef`). Python's `None` comes back as
//! Gexo's `null`, and `null` goes into Python as `None`.
//!
//! The GIL: the thread that runs the program holds it from its first
//! Python instruction (`py_enter`) until the program ends (`py_leave`), so a
//! call costs no locking. Compiled code runs on one thread and never gives
//! it back. Python's `sys.stdout` is made unbuffered and Gexo's own output
//! is flushed before each call into Python, so the two print in order.

use core::ffi::c_void;
use core::sync::atomic::{AtomicU8, Ordering};

use super::array::{alloc, grew, maybe_collect};
use super::object::null_obj;
use super::*;

/// A `PyObject*`.
pub type PyObj = *mut c_void;

// ------------------------------------------------------------ the C API

type F0<R> = unsafe extern "C" fn() -> R;
type F1<A, R> = unsafe extern "C" fn(A) -> R;
type F2<A, B, R> = unsafe extern "C" fn(A, B) -> R;
type F3<A, B, C, R> = unsafe extern "C" fn(A, B, C) -> R;
type Vectorcall = unsafe extern "C" fn(PyObj, *const PyObj, usize, PyObj) -> PyObj;

/// The CPython functions used, found by name when Python is loaded.
struct Api {
    initialize_ex: F1<i32, ()>,
    is_initialized: F0<i32>,
    save_thread: F0<*mut c_void>,
    gil_ensure: F0<i32>,
    gil_release: F1<i32, ()>,
    gil_check: F0<i32>,
    import_module: F1<*const u8, PyObj>,
    get_attr: F2<PyObj, PyObj, PyObj>,
    call: F3<PyObj, PyObj, PyObj, PyObj>,
    vectorcall: Option<Vectorcall>,
    vectorcall_method: Option<Vectorcall>,
    tuple_new: F1<isize, PyObj>,
    tuple_set_item: F3<PyObj, isize, PyObj, i32>,
    list_new: F1<isize, PyObj>,
    list_set_item: F3<PyObj, isize, PyObj, i32>,
    long_from: F1<i64, PyObj>,
    long_as: F1<PyObj, i64>,
    long_from_ssize: F1<isize, PyObj>,
    float_from: F1<f64, PyObj>,
    float_as: F1<PyObj, f64>,
    str_from: F2<*const u8, isize, PyObj>,
    str_utf8: F2<PyObj, *mut isize, *const u8>,
    intern: F1<*const u8, PyObj>,
    object_str: F1<PyObj, PyObj>,
    is_true: F1<PyObj, i32>,
    number_long: F1<PyObj, PyObj>,
    number_float: F1<PyObj, PyObj>,
    get_item: F2<PyObj, PyObj, PyObj>,
    size: F1<PyObj, isize>,
    sequence_list: F1<PyObj, PyObj>,
    rich_compare: F3<PyObj, PyObj, i32, PyObj>,
    incref: F1<PyObj, ()>,
    decref: F1<PyObj, ()>,
    err_occurred: F0<PyObj>,
    err_fetch: F3<*mut PyObj, *mut PyObj, *mut PyObj, ()>,
    err_normalize: F3<*mut PyObj, *mut PyObj, *mut PyObj, ()>,
    err_clear: F0<()>,
    get_attr_string: F2<PyObj, *const u8, PyObj>,
    sys_set_object: F2<*const u8, PyObj, i32>,
    run_simple: F2<*const u8, *mut c_void, i32>,
    none: PyObj,
    true_: PyObj,
    false_: PyObj,
}

struct Cell<T>(core::cell::UnsafeCell<T>);
// SAFETY: written once, under `STATE`'s lock, before anything reads it.
unsafe impl<T> Sync for Cell<T> {}

static API: Cell<Option<Api>> = Cell(core::cell::UnsafeCell::new(None));

/// 0: not started, 1: starting, 2: ready, 3: failed (see `START_ERROR`).
static STATE: AtomicU8 = AtomicU8::new(0);
/// Why Python could not be started (set once, when `STATE` becomes 3).
static START_ERROR: Cell<Buf> = Cell(core::cell::UnsafeCell::new(Buf::new()));

fn api() -> &'static Api {
    // SAFETY: only called after `py_enter` succeeded (STATE is 2), when
    // `API` is set and never written again.
    unsafe { (*API.0.get()).as_ref().unwrap_unchecked() }
}

// --------------------------------------------------------- small buffer

/// A growable byte buffer on `malloc` (no Rust std here).
pub struct Buf {
    ptr: *mut u8,
    len: usize,
    cap: usize,
}

impl Buf {
    pub const fn new() -> Self {
        Buf { ptr: core::ptr::null_mut(), len: 0, cap: 0 }
    }

    pub fn push(&mut self, bytes: &[u8]) {
        if self.len + bytes.len() + 1 > self.cap {
            let cap = (self.len + bytes.len() + 1).max(2 * self.cap).max(64);
            // SAFETY: realloc of our own block (or null).
            let p = unsafe { realloc(self.ptr as *mut c_void, cap) as *mut u8 };
            if p.is_null() {
                return; // out of memory: keep what fits (only messages)
            }
            self.ptr = p;
            self.cap = cap;
        }
        // SAFETY: room was made above; a NUL always follows the text.
        unsafe {
            core::ptr::copy_nonoverlapping(bytes.as_ptr(), self.ptr.add(self.len), bytes.len());
            self.len += bytes.len();
            *self.ptr.add(self.len) = 0;
        }
    }

    pub fn bytes(&self) -> &[u8] {
        if self.ptr.is_null() {
            return &[];
        }
        // SAFETY: `len` bytes were written.
        unsafe { core::slice::from_raw_parts(self.ptr, self.len) }
    }

    /// The text with a NUL after it.
    fn c_str(&mut self) -> *const u8 {
        if self.ptr.is_null() {
            self.push(b"");
        }
        self.ptr
    }

    fn clear(&mut self) {
        self.len = 0;
        if !self.ptr.is_null() {
            // SAFETY: the block has at least one byte.
            unsafe { *self.ptr = 0 };
        }
    }
}

impl Default for Buf {
    fn default() -> Self {
        Buf::new()
    }
}

impl Drop for Buf {
    fn drop(&mut self) {
        // SAFETY: our own block (free(null) is fine).
        unsafe { free(self.ptr as *mut c_void) }
    }
}

impl core::fmt::Write for Buf {
    fn write_str(&mut self, s: &str) -> core::fmt::Result {
        self.push(s.as_bytes());
        Ok(())
    }
}

// ------------------------------------------------------ loading the library

#[cfg(unix)]
#[cfg_attr(target_os = "linux", link(name = "dl"))]
extern "C" {
    fn dlopen(file: *const u8, flags: i32) -> *mut c_void;
    fn dlsym(handle: *mut c_void, name: *const u8) -> *mut c_void;
    fn dlerror() -> *const u8;
    fn getenv(name: *const u8) -> *const u8;
    fn setenv(name: *const u8, value: *const u8, overwrite: i32) -> i32;
    fn unsetenv(name: *const u8) -> i32;
    fn access(path: *const u8, mode: i32) -> i32;
}

#[cfg(windows)]
#[link(name = "kernel32")]
extern "system" {
    fn LoadLibraryExW(name: *const u16, file: *mut c_void, flags: u32) -> *mut c_void;
    fn GetProcAddress(module: *mut c_void, name: *const u8) -> *mut c_void;
    fn GetFileAttributesW(name: *const u16) -> u32;
}

#[cfg(windows)]
extern "C" {
    fn _wgetenv(name: *const u16) -> *const u16;
    fn _wputenv_s(name: *const u16, value: *const u16) -> i32;
}

/// UTF-8 text as a NUL-terminated UTF-16 string (Windows).
#[cfg(windows)]
struct Wide(*mut u16);

#[cfg(windows)]
impl Wide {
    fn new(text: &[u8]) -> Wide {
        let text = core::str::from_utf8(text).unwrap_or("");
        let n = text.encode_utf16().count() + 1;
        // SAFETY: a fresh block of `n` u16s, filled below.
        unsafe {
            let p = malloc(2 * n) as *mut u16;
            if p.is_null() {
                return Wide(p);
            }
            for (i, c) in text.encode_utf16().enumerate() {
                *p.add(i) = c;
            }
            *p.add(n - 1) = 0;
            Wide(p)
        }
    }
}

#[cfg(windows)]
impl Drop for Wide {
    fn drop(&mut self) {
        // SAFETY: our own block.
        unsafe { free(self.0 as *mut c_void) }
    }
}

/// Opens a shared library for good (`RTLD_GLOBAL`: Python's extension
/// modules find the C API in it). `path` is NUL-terminated.
unsafe fn open_library(path: &[u8]) -> *mut c_void {
    #[cfg(unix)]
    {
        #[cfg(target_os = "macos")]
        const FLAGS: i32 = 0x2 | 0x8; // RTLD_NOW | RTLD_GLOBAL
        #[cfg(not(target_os = "macos"))]
        const FLAGS: i32 = 0x2 | 0x100; // RTLD_NOW | RTLD_GLOBAL
        dlopen(path.as_ptr(), FLAGS)
    }
    #[cfg(windows)]
    {
        let wide = Wide::new(&path[..path.len().saturating_sub(1)]);
        // LOAD_WITH_ALTERED_SEARCH_PATH: python3X.dll's own DLLs come from its folder.
        LoadLibraryExW(wide.0, core::ptr::null_mut(), 0x8)
    }
}

unsafe fn symbol(lib: *mut c_void, name: &[u8]) -> *mut c_void {
    #[cfg(unix)]
    {
        dlsym(lib, name.as_ptr())
    }
    #[cfg(windows)]
    {
        GetProcAddress(lib, name.as_ptr())
    }
}

/// An environment variable as UTF-8 (empty: not set).
unsafe fn env(name: &[u8], out: &mut Buf) {
    out.clear();
    #[cfg(unix)]
    {
        let p = getenv(name.as_ptr());
        if !p.is_null() {
            let mut n = 0;
            while *p.add(n) != 0 {
                n += 1;
            }
            out.push(core::slice::from_raw_parts(p, n));
        }
    }
    #[cfg(windows)]
    {
        let wide = Wide::new(&name[..name.len() - 1]);
        let p = _wgetenv(wide.0);
        if !p.is_null() {
            let mut n = 0;
            while *p.add(n) != 0 {
                n += 1;
            }
            let units = core::slice::from_raw_parts(p, n);
            let mut b = [0u8; 4];
            for c in char::decode_utf16(units.iter().copied()) {
                out.push(c.unwrap_or('\u{FFFD}').encode_utf8(&mut b).as_bytes());
            }
        }
    }
}

/// Sets (`Some`) or removes an environment variable of this process.
unsafe fn set_env(name: &[u8], value: Option<&[u8]>) {
    #[cfg(unix)]
    {
        match value {
            Some(v) => {
                let mut b = Buf::new();
                b.push(v);
                setenv(name.as_ptr(), b.c_str(), 1);
            }
            None => {
                unsetenv(name.as_ptr());
            }
        }
    }
    #[cfg(windows)]
    {
        let n = Wide::new(&name[..name.len() - 1]);
        let v = Wide::new(value.unwrap_or(b""));
        _wputenv_s(n.0, v.0);
    }
}

/// True if a file or folder exists.
unsafe fn exists(path: &[u8]) -> bool {
    let mut b = Buf::new();
    b.push(path);
    #[cfg(unix)]
    {
        access(b.c_str(), 0) == 0
    }
    #[cfg(windows)]
    {
        let wide = Wide::new(b.bytes());
        GetFileAttributesW(wide.0) != u32::MAX
    }
}

/// What the compiler recorded about its Python (the bytecode's `"python"`
/// section, see `gvm/src/lib.rs`): NUL-terminated UTF-8 strings: the
/// library, the home folder (`sys.base_prefix`), the executable, the
/// version (`3.13`), then the `sys.path` entries and an empty string, then
/// the site-packages folders and an empty string.
struct Config<'a> {
    lib: &'a [u8],
    home: &'a [u8],
    executable: &'a [u8],
    version: &'a [u8],
    /// Points at the first path entry (the rest of the blob).
    lists: *const u8,
}

unsafe fn c_text<'a>(p: *const u8) -> (&'a [u8], *const u8) {
    let mut n = 0;
    while *p.add(n) != 0 {
        n += 1;
    }
    (core::slice::from_raw_parts(p, n), p.add(n + 1))
}

impl Config<'_> {
    unsafe fn read(blob: *const u8) -> Self {
        if blob.is_null() {
            return Config { lib: b"", home: b"", executable: b"", version: b"", lists: core::ptr::null() };
        }
        let (lib, p) = c_text(blob);
        let (home, p) = c_text(p);
        let (executable, p) = c_text(p);
        let (version, p) = c_text(p);
        Config { lib, home, executable, version, lists: p }
    }

    /// The strings of the `n`th list (0: paths, 1: site folders).
    unsafe fn list(&self, n: usize, mut each: impl FnMut(&[u8])) {
        if self.lists.is_null() {
            return;
        }
        let mut p = self.lists;
        let mut list = 0;
        loop {
            let (text, next) = c_text(p);
            p = next;
            if text.is_empty() {
                if list == n {
                    return;
                }
                list += 1;
                continue;
            }
            if list == n {
                each(text);
            }
        }
    }
}

/// The usual file names of the library of Python `version` ("3.13").
fn fallback_names(version: &[u8], each: &mut dyn FnMut(&[u8])) {
    let mut b = Buf::new();
    if version.is_empty() {
        // Nothing recorded: Python's stable-ABI library, if there is one.
        each(if cfg!(windows) {
            b"python3.dll"
        } else if cfg!(target_os = "macos") {
            b"libpython3.dylib"
        } else {
            b"libpython3.so"
        });
        return;
    }
    if cfg!(windows) {
        b.push(b"python");
        for &c in version {
            if c != b'.' {
                b.push(&[c]);
            }
        }
        b.push(b".dll");
        each(b.bytes());
    } else if cfg!(target_os = "macos") {
        b.push(b"/Library/Frameworks/Python.framework/Versions/");
        b.push(version);
        b.push(b"/Python");
        each(b.bytes());
        b.clear();
        b.push(b"/opt/homebrew/opt/python@");
        b.push(version);
        b.push(b"/Frameworks/Python.framework/Versions/");
        b.push(version);
        b.push(b"/Python");
        each(b.bytes());
        b.clear();
        b.push(b"libpython");
        b.push(version);
        b.push(b".dylib");
        each(b.bytes());
    } else {
        for suffix in [&b".so.1.0"[..], b".so"] {
            b.clear();
            b.push(b"libpython");
            b.push(version);
            b.push(suffix);
            each(b.bytes());
        }
    }
}

/// Finds every function of `Api` in the library `lib`. `Err`: the name
/// of one that is missing.
unsafe fn resolve(lib: *mut c_void) -> Result<Api, &'static [u8]> {
    /// The function `name` as a `T` (a function pointer type).
    unsafe fn find<T>(lib: *mut c_void, name: &[u8]) -> Option<T> {
        let p = symbol(lib, name);
        // SAFETY (caller): `T` is the C function's type.
        (!p.is_null()).then(|| core::mem::transmute_copy::<*mut c_void, T>(&p))
    }
    macro_rules! get {
        ($name:literal) => {
            match find(lib, concat!($name, "\0").as_bytes()) {
                Some(f) => f,
                None => return Err($name.as_bytes()),
            }
        };
    }
    macro_rules! maybe {
        ($name:literal) => {{
            let p = symbol(lib, concat!($name, "\0").as_bytes());
            if p.is_null() {
                None
            } else {
                Some(core::mem::transmute::<*mut c_void, Vectorcall>(p))
            }
        }};
    }
    macro_rules! data {
        ($name:literal) => {{
            let p = symbol(lib, concat!($name, "\0").as_bytes());
            if p.is_null() {
                return Err($name.as_bytes());
            }
            p
        }};
    }
    Ok(Api {
        initialize_ex: get!("Py_InitializeEx"),
        is_initialized: get!("Py_IsInitialized"),
        save_thread: get!("PyEval_SaveThread"),
        gil_ensure: get!("PyGILState_Ensure"),
        gil_release: get!("PyGILState_Release"),
        gil_check: get!("PyGILState_Check"),
        import_module: get!("PyImport_ImportModule"),
        get_attr: get!("PyObject_GetAttr"),
        call: get!("PyObject_Call"),
        vectorcall: maybe!("PyObject_Vectorcall"),
        vectorcall_method: maybe!("PyObject_VectorcallMethod"),
        tuple_new: get!("PyTuple_New"),
        tuple_set_item: get!("PyTuple_SetItem"),
        list_new: get!("PyList_New"),
        list_set_item: get!("PyList_SetItem"),
        long_from: get!("PyLong_FromLongLong"),
        long_as: get!("PyLong_AsLongLong"),
        long_from_ssize: get!("PyLong_FromSsize_t"),
        float_from: get!("PyFloat_FromDouble"),
        float_as: get!("PyFloat_AsDouble"),
        str_from: get!("PyUnicode_FromStringAndSize"),
        str_utf8: get!("PyUnicode_AsUTF8AndSize"),
        intern: get!("PyUnicode_InternFromString"),
        object_str: get!("PyObject_Str"),
        is_true: get!("PyObject_IsTrue"),
        number_long: get!("PyNumber_Long"),
        number_float: get!("PyNumber_Float"),
        get_item: get!("PyObject_GetItem"),
        size: get!("PyObject_Size"),
        sequence_list: get!("PySequence_List"),
        rich_compare: get!("PyObject_RichCompare"),
        incref: get!("Py_IncRef"),
        decref: get!("Py_DecRef"),
        err_occurred: get!("PyErr_Occurred"),
        err_fetch: get!("PyErr_Fetch"),
        err_normalize: get!("PyErr_NormalizeException"),
        err_clear: get!("PyErr_Clear"),
        get_attr_string: get!("PyObject_GetAttrString"),
        sys_set_object: get!("PySys_SetObject"),
        run_simple: get!("PyRun_SimpleStringFlags"),
        none: data!("_Py_NoneStruct"),
        true_: data!("_Py_TrueStruct"),
        false_: data!("_Py_FalseStruct"),
    })
}

/// Python code run once after the interpreter starts: `sys.path` and the
/// site folders of the Python that compiled the program, and an
/// unbuffered `sys.stdout` (Gexo's output is flushed before every call, so
/// both print in order).
const SETUP: &[u8] = b"import sys\n\
p = sys.__dict__.pop('_gexo_path', None)\n\
s = sys.__dict__.pop('_gexo_site', None)\n\
e = sys.__dict__.pop('_gexo_executable', None)\n\
if p:\n    sys.path[:] = p\n\
if s:\n    import site\n    for d in s:\n        site.addsitedir(d)\n\
if e:\n    sys.executable = e\n\
sys.argv = ['gexo']\n\
import io\n\
try:\n    sys.stdout = io.TextIOWrapper(io.FileIO(1, 'w', closefd=False), encoding='utf-8', errors='replace', write_through=True)\n\
except Exception:\n    pass\n\
del p, s, e\n\0";

/// Starts Python (once per process). On failure the reason goes into
/// `START_ERROR`.
unsafe fn start(config: *const u8) -> bool {
    let cfg = Config::read(config);
    let why = &mut *START_ERROR.0.get();
    let mut lib = Buf::new();
    env(b"GEXO_PYTHON_LIB\0", &mut lib);
    let from_env = !lib.bytes().is_empty();
    if !from_env {
        lib.push(cfg.lib);
    }
    let mut handle = core::ptr::null_mut();
    let mut recorded = false;
    if !lib.bytes().is_empty() {
        handle = open_library(core::slice::from_raw_parts(lib.c_str(), lib.bytes().len() + 1));
        recorded = !handle.is_null() && !from_env;
    }
    if handle.is_null() && !from_env {
        fallback_names(cfg.version, &mut |name| {
            if handle.is_null() {
                let mut b = Buf::new();
                b.push(name);
                let n = b.bytes().len();
                handle = open_library(core::slice::from_raw_parts(b.c_str(), n + 1));
            }
        });
    }
    if handle.is_null() {
        why.push(b"Python is not available: cannot load the Python library");
        if !lib.bytes().is_empty() {
            why.push(b" `");
            why.push(lib.bytes());
            why.push(b"`");
        }
        #[cfg(unix)]
        {
            let e = dlerror();
            if !e.is_null() {
                let (text, _) = c_text(e);
                if !text.is_empty() && !lib.bytes().is_empty() {
                    why.push(b" (");
                    why.push(text);
                    why.push(b")");
                }
            }
        }
        if from_env {
            why.push(b" named by GEXO_PYTHON_LIB");
        } else if !cfg.version.is_empty() {
            why.push(b"; install Python ");
            why.push(cfg.version);
            why.push(b" or set GEXO_PYTHON_LIB to its library");
        } else {
            why.push(b"; set GEXO_PYTHON_LIB to the path of libpython");
        }
        return false;
    }
    let api = match resolve(handle) {
        Ok(api) => api,
        Err(name) => {
            why.push(b"Python is not available: the Python library has no `");
            why.push(name);
            why.push(b"` (Gexo needs Python 3.9 or newer)");
            return false;
        }
    };
    let fresh = (api.is_initialized)() == 0;
    if fresh {
        // The recorded home (and paths) go with the recorded Python, or
        // one of the same version found by name; not with GEXO_PYTHON_LIB.
        let mut use_home = false;
        if !from_env && !cfg.home.is_empty() {
            // The standard library must be there, or Python stops the
            // whole process while starting.
            let mut landmark = Buf::new();
            landmark.push(cfg.home);
            if cfg!(windows) {
                landmark.push(b"\\Lib\\os.py");
            } else {
                landmark.push(b"/lib/python");
                landmark.push(cfg.version);
                landmark.push(b"/os.py");
            }
            use_home = exists(landmark.bytes());
            if recorded && !use_home {
                why.push(b"Python is not available: its standard library is missing (no `");
                why.push(landmark.bytes());
                why.push(b"`)");
                return false;
            }
        }
        let mut old = Buf::new();
        env(b"PYTHONHOME\0", &mut old);
        let had_old = !old.bytes().is_empty();
        if use_home {
            set_env(b"PYTHONHOME\0", Some(cfg.home));
        }
        (api.initialize_ex)(0);
        if use_home {
            set_env(b"PYTHONHOME\0", if had_old { Some(old.bytes()) } else { None });
        }
        if !from_env {
            let make_list = |n: usize| -> PyObj {
                let list = (api.list_new)(0);
                if list.is_null() {
                    return list;
                }
                let mut items = Buf::new();
                cfg.list(n, |_| items.push(b"x"));
                let count = items.bytes().len();
                (api.decref)(list);
                let list = (api.list_new)(count as isize);
                let mut i = 0;
                cfg.list(n, |text| {
                    let s = (api.str_from)(text.as_ptr(), text.len() as isize);
                    if !s.is_null() && !list.is_null() {
                        (api.list_set_item)(list, i, s);
                    }
                    i += 1;
                });
                list
            };
            for (n, name) in [(0, &b"_gexo_path\0"[..]), (1, b"_gexo_site\0")] {
                let list = make_list(n);
                if !list.is_null() {
                    (api.sys_set_object)(name.as_ptr(), list);
                    (api.decref)(list);
                }
            }
            if !cfg.executable.is_empty() {
                let s = (api.str_from)(cfg.executable.as_ptr(), cfg.executable.len() as isize);
                if !s.is_null() {
                    (api.sys_set_object)(c"_gexo_executable".as_ptr() as *const u8, s);
                    (api.decref)(s);
                }
            }
        }
        if (api.run_simple)(SETUP.as_ptr(), core::ptr::null_mut()) != 0 {
            why.push(b"Python is not available: Python could not be set up (see the message above)");
            return false;
        }
        (api.err_clear)();
        // Give the GIL back: `py_enter` takes it on whichever thread runs.
        (api.save_thread)();
    }
    *API.0.get() = Some(api);
    true
}

/// Starts Python if needed and takes the GIL for this thread. `config` is
/// the program's recorded Python (see `Config`; null: none). Returns the
/// token for `py_leave`, or `None` with the reason given to `why`.
///
/// # Safety
/// `config` is null or points at a `Config` blob (only read during this call).
pub unsafe fn py_enter(config: *const u8, why: &mut dyn FnMut(&[u8])) -> Option<i32> {
    loop {
        match STATE.compare_exchange(0, 1, Ordering::Acquire, Ordering::Acquire) {
            Ok(_) => {
                // SAFETY: only this thread runs `start` (STATE is 1).
                let ok = start(config);
                STATE.store(if ok { 2 } else { 3 }, Ordering::Release);
            }
            Err(1) => core::hint::spin_loop(),
            Err(2) => {
                // SAFETY: Python is ready.
                return Some((api().gil_ensure)());
            }
            Err(_) => {
                // SAFETY: written once before STATE became 3.
                why((*START_ERROR.0.get()).bytes());
                return None;
            }
        }
    }
}

/// Gives the GIL back (the token of `py_enter`).
pub unsafe fn py_leave(token: i32) {
    (api().gil_release)(token)
}

// ------------------------------------------------------------- values

/// `None` (borrowed).
pub unsafe fn py_none() -> PyObj {
    api().none
}

pub unsafe fn py_incref(o: PyObj) {
    (api().incref)(o)
}

/// Gives back one reference. The caller holds the GIL.
pub unsafe fn py_decref(o: PyObj) {
    (api().decref)(o)
}

/// Gives back one reference from any thread (takes the GIL if needed).
pub unsafe fn py_decref_anywhere(o: PyObj) {
    let a = api();
    if (a.gil_check)() != 0 {
        (a.decref)(o);
    } else {
        let token = (a.gil_ensure)();
        (a.decref)(o);
        (a.gil_release)(token);
    }
}

/// New references made from Gexo values (null: a Python error is set).
pub unsafe fn py_from_int(x: i64) -> PyObj {
    (api().long_from)(x)
}

pub unsafe fn py_from_float(x: f64) -> PyObj {
    (api().float_from)(x)
}

pub unsafe fn py_from_bool(x: bool) -> PyObj {
    let a = api();
    let o = if x { a.true_ } else { a.false_ };
    (a.incref)(o);
    o
}

pub unsafe fn py_from_str(s: &[u8]) -> PyObj {
    (api().str_from)(s.as_ptr(), s.len() as isize)
}

/// A Python one-character string from a char's code point.
pub unsafe fn py_from_char(c: i64) -> PyObj {
    let ch = u32::try_from(c).ok().and_then(char::from_u32).unwrap_or('\u{FFFD}');
    let mut b = [0u8; 4];
    py_from_str(ch.encode_utf8(&mut b).as_bytes())
}

/// A new list of `n` slots, to fill with `py_list_set`.
pub unsafe fn py_list(n: usize) -> PyObj {
    (api().list_new)(n as isize)
}

/// Puts `item` (its reference is taken over) at `i` of a new list.
pub unsafe fn py_list_set(list: PyObj, i: usize, item: PyObj) {
    (api().list_set_item)(list, i as isize, item);
}

/// `int(o)` (false: a Python error is set).
pub unsafe fn py_to_int(o: PyObj, out: &mut i64) -> bool {
    let a = api();
    let n = (a.number_long)(o);
    if n.is_null() {
        return false;
    }
    let v = (a.long_as)(n);
    (a.decref)(n);
    if v == -1 && !(a.err_occurred)().is_null() {
        return false;
    }
    *out = v;
    true
}

/// `float(o)`.
pub unsafe fn py_to_float(o: PyObj, out: &mut f64) -> bool {
    let a = api();
    let n = (a.number_float)(o);
    if n.is_null() {
        return false;
    }
    let v = (a.float_as)(n);
    (a.decref)(n);
    if v == -1.0 && !(a.err_occurred)().is_null() {
        return false;
    }
    *out = v;
    true
}

/// `bool(o)`: 1, 0, or -1 (a Python error is set).
pub unsafe fn py_to_bool(o: PyObj) -> i32 {
    (api().is_true)(o)
}

/// `str(o)`, handed to `text` as UTF-8 (false: a Python error is set).
pub unsafe fn py_to_str(o: PyObj, text: &mut dyn FnMut(&[u8])) -> bool {
    let a = api();
    let s = (a.object_str)(o);
    if s.is_null() {
        return false;
    }
    let mut n: isize = 0;
    let p = (a.str_utf8)(s, &mut n);
    if p.is_null() {
        (a.decref)(s);
        return false;
    }
    text(core::slice::from_raw_parts(p, n as usize));
    (a.decref)(s);
    true
}

/// Hands the pending Python exception to `text` as `Python error:
/// ValueError: math domain error` and clears it.
pub unsafe fn py_error(text: &mut dyn FnMut(&[u8])) {
    let a = api();
    let (mut kind, mut value, mut tb): (PyObj, PyObj, PyObj) =
        (core::ptr::null_mut(), core::ptr::null_mut(), core::ptr::null_mut());
    (a.err_fetch)(&mut kind, &mut value, &mut tb);
    if kind.is_null() {
        text(b"Python error: an unknown error");
        return;
    }
    (a.err_normalize)(&mut kind, &mut value, &mut tb);
    text(b"Python error: ");
    let name = (a.get_attr_string)(kind, c"__name__".as_ptr() as *const u8);
    let mut named = false;
    if !name.is_null() {
        let mut n: isize = 0;
        let p = (a.str_utf8)(name, &mut n);
        if !p.is_null() {
            text(core::slice::from_raw_parts(p, n as usize));
            named = true;
        }
        (a.decref)(name);
    }
    (a.err_clear)();
    if !named {
        text(b"Exception");
    }
    if !value.is_null() {
        let mut first = true;
        let ok = py_to_str(value, &mut |bytes: &[u8]| {
            if first && !bytes.is_empty() {
                text(b": ");
            }
            first = false;
            text(bytes);
        });
        if !ok {
            (a.err_clear)();
        }
    }
    for o in [kind, value, tb] {
        if !o.is_null() {
            (a.decref)(o);
        }
    }
}

/// The interned Python string for an attribute name, made once and kept
/// in `cache` (a slot owned by the instruction). `name` ends with a NUL.
unsafe fn name_object(name: *const u8, cache: *mut PyObj) -> PyObj {
    if (*cache).is_null() {
        *cache = (api().intern)(name);
    }
    *cache
}

/// Runs one Python instruction (`op`, see `PY_IMPORT` ... in lib.rs) on
/// Python values: `args[0..n]` (borrowed); `args[-1]` must be a free slot
/// (Python may use it for the call). `name` is the module or attribute
/// name (NUL-terminated), `cache` its slot. Returns a new reference, or
/// null with a Python error set.
pub unsafe fn py_op(op: u8, name: *const u8, cache: *mut PyObj, args: *mut PyObj, n: usize) -> PyObj {
    let a = api();
    const OFFSET: usize = 1 << (usize::BITS - 1); // PY_VECTORCALL_ARGUMENTS_OFFSET
    match op {
        PY_IMPORT => (a.import_module)(name),
        PY_GETATTR => {
            let key = name_object(name, cache);
            if key.is_null() {
                return key;
            }
            (a.get_attr)(*args, key)
        }
        PY_CALL => match a.vectorcall {
            Some(call) => call(*args, args.add(1), (n - 1) | OFFSET, core::ptr::null_mut()),
            None => call_with_tuple(*args, args.add(1), n - 1),
        },
        PY_CALL_METHOD => {
            let key = name_object(name, cache);
            if key.is_null() {
                return key;
            }
            match a.vectorcall_method {
                Some(call) => call(key, args, n | OFFSET, core::ptr::null_mut()),
                None => {
                    let f = (a.get_attr)(*args, key);
                    if f.is_null() {
                        return f;
                    }
                    let r = call_with_tuple(f, args.add(1), n - 1);
                    (a.decref)(f);
                    r
                }
            }
        }
        PY_GETITEM => (a.get_item)(*args, *args.add(1)),
        PY_FROM | PY_TO => {
            (a.incref)(*args);
            *args
        }
        PY_LIST => (a.sequence_list)(*args),
        PY_LEN => {
            let size = (a.size)(*args);
            if size < 0 {
                return core::ptr::null_mut();
            }
            (a.long_from_ssize)(size)
        }
        PY_EQ => (a.rich_compare)(*args, *args.add(1), 2),
        _ => {
            (a.incref)(a.none);
            a.none
        }
    }
}

unsafe fn call_with_tuple(f: PyObj, args: *const PyObj, n: usize) -> PyObj {
    let a = api();
    let tuple = (a.tuple_new)(n as isize);
    if tuple.is_null() {
        return tuple;
    }
    for i in 0..n {
        let item = *args.add(i);
        (a.incref)(item);
        (a.tuple_set_item)(tuple, i as isize, item);
    }
    let r = (a.call)(f, tuple, core::ptr::null_mut());
    (a.decref)(tuple);
    r
}

// ------------------------------------------------------- compiled code

static CONFIG: Cell<*const u8> = Cell(core::cell::UnsafeCell::new(core::ptr::null()));
static ENTERED: Cell<bool> = Cell(core::cell::UnsafeCell::new(false));

/// Compiled `<main>` of a program with Python instructions calls this
/// first: the recorded Python (see `Config`), in the program's data.
#[no_mangle]
pub unsafe extern "C" fn gx_py_config(blob: *const u8) {
    *CONFIG.0.get() = blob;
}

/// Stops compiled code with the message in `b`.
unsafe fn fail_with(b: &Buf, site: u32, depth: i64) -> ! {
    error_at(b.bytes(), site, depth)
}

unsafe fn fail_python(site: u32, depth: i64) -> ! {
    let mut b = Buf::new();
    py_error(&mut |t: &[u8]| b.push(t));
    fail_with(&b, site, depth)
}

/// A compiled-code value of Gexo type `code` (`PY_T_*`, arrays) as a new
/// Python reference. Null: a Python error is set, or (`bad` set) the value
/// is not what `code` says (only hand-written bytecode).
unsafe fn word_to_py(w: u64, code: u8, bad: &mut bool) -> PyObj {
    match code {
        PY_T_INT => py_from_int(w as i64),
        PY_T_FLOAT => py_from_float(f64::from_bits(w)),
        PY_T_BOOL => py_from_bool(w & 0xff != 0),
        PY_T_STR => py_from_str(str_bytes(w as *const GxStr)),
        PY_T_CHAR => py_from_char(w as i64),
        PY_T_PY => {
            let a = w as *const GxArr;
            match (*a).kind as u8 {
                ARR_NULL => {
                    let none = py_none();
                    py_incref(none);
                    none
                }
                ARR_PY => {
                    let o = *(*a).data as PyObj;
                    py_incref(o);
                    o
                }
                _ => {
                    *bad = true;
                    core::ptr::null_mut()
                }
            }
        }
        _ => {
            // An array: a new list of its converted elements.
            let a = w as *const GxArr;
            let inner = code - PY_ARRAY;
            let want = match inner {
                PY_T_INT | PY_T_CHAR => ARR_INT,
                PY_T_FLOAT => ARR_FLOAT,
                PY_T_BOOL => ARR_BOOL,
                PY_T_STR => ARR_STR,
                _ => ARR_ARR,
            };
            let kind = (*a).kind as u8;
            if kind == ARR_NULL {
                let none = py_none();
                py_incref(none);
                return none;
            }
            if kind != want || code < PY_ARRAY {
                *bad = true;
                return core::ptr::null_mut();
            }
            let n = (*a).len as usize;
            let list = py_list(n);
            if list.is_null() {
                return list;
            }
            for i in 0..n {
                let item = word_to_py(*(*a).data.add(i), inner, bad);
                if item.is_null() {
                    py_decref(list);
                    return item;
                }
                py_list_set(list, i, item);
            }
            list
        }
    }
}

/// A Python object (a new reference) as a `py` value: a new `ARR_PY`
/// holder, or `null` for `None`. Takes over the reference.
unsafe fn box_py(o: PyObj) -> *mut GxArr {
    if o == py_none() {
        py_decref(o);
        return null_obj();
    }
    maybe_collect();
    let a = alloc(ARR_PY, 0, 1);
    *(*a).data = o as u64;
    // Python objects can be big: count each one as 1 KB, so many of them
    // start a collection sooner.
    grew(PY_OBJECT_BYTES);
    a
}

/// How much a `py` value counts for the garbage collector's threshold.
pub const PY_OBJECT_BYTES: usize = 1024;

/// Frees the Python reference of an `ARR_PY` holder (array.rs).
pub(crate) unsafe fn release(a: *mut GxArr) {
    let o = *(*a).data as PyObj;
    if !o.is_null() {
        py_decref(o);
    }
}

/// Prints a `py` value: `str(o)`.
pub(crate) unsafe fn print_py(a: *const GxArr) {
    let o = *(*a).data as PyObj;
    if !py_to_str(o, &mut |t: &[u8]| emit(t)) {
        fail_python(NO_SITE, 0);
    }
}

/// One Python instruction of compiled code. `desc` is the instruction,
/// written by the translator into the program's writable data:
///
/// ```text
/// [cache: 8 bytes, the interned name (0 at first)]
/// [op: u8][argc: u8][result: u8][0][name length: u32]
/// [argc type codes: u8 each][name bytes][NUL]
/// ```
///
/// `words` holds the arguments, one 8-byte word each (as registers hold
/// them: an int, a float's bits, a bool, a `GxStr*`, a `GxArr*`). The
/// result comes back as a word of the result type (`PY_T_INT`, ...,
/// `PY_T_PY`: a `GxArr*`; a string is a new reference). A Python exception
/// stops the program here (`site`, `depth` as for `gx_error`).
#[no_mangle]
pub unsafe extern "C" fn gx_py_op(desc: *mut u8, words: *const u64, site: u32, depth: i64) -> u64 {
    // Gexo's output first, so it comes before anything Python prints.
    flush();
    if !*ENTERED.0.get() {
        let mut b = Buf::new();
        match py_enter(*CONFIG.0.get(), &mut |t: &[u8]| b.push(t)) {
            Some(_) => *ENTERED.0.get() = true,
            None => fail_with(&b, site, depth),
        }
    }
    let op = *desc.add(8);
    let argc = *desc.add(9) as usize;
    let result = *desc.add(10);
    let codes = desc.add(16);
    let name = codes.add(argc);
    // One spare slot in front of the arguments for the vectorcall protocol.
    let mut small = [core::ptr::null_mut::<c_void>(); 9];
    let slots: *mut PyObj = if argc < small.len() {
        small.as_mut_ptr()
    } else {
        let p = malloc(8 * (argc + 1)) as *mut PyObj;
        if p.is_null() {
            error_at(b"Out of memory", site, depth);
        }
        p
    };
    let free_slots = || {
        if argc >= 9 {
            free(slots as *mut c_void);
        }
    };
    let args = slots.add(1);
    let mut bad = false;
    for i in 0..argc {
        let o = word_to_py(*words.add(i), *codes.add(i), &mut bad);
        if o.is_null() {
            for j in 0..i {
                py_decref(*args.add(j));
            }
            if bad {
                error_at(b"not a value Python can take", site, depth);
            }
            fail_python(site, depth);
        }
        *args.add(i) = o;
    }
    let r = py_op(op, name, desc as *mut PyObj, args, argc);
    for j in 0..argc {
        py_decref(*args.add(j));
    }
    free_slots();
    if r.is_null() {
        fail_python(site, depth);
    }
    match result {
        PY_T_INT => {
            let mut v = 0;
            let ok = py_to_int(r, &mut v);
            py_decref(r);
            if !ok {
                fail_python(site, depth);
            }
            v as u64
        }
        PY_T_FLOAT => {
            let mut v = 0.0;
            let ok = py_to_float(r, &mut v);
            py_decref(r);
            if !ok {
                fail_python(site, depth);
            }
            v.to_bits()
        }
        PY_T_BOOL => {
            let v = py_to_bool(r);
            py_decref(r);
            if v < 0 {
                fail_python(site, depth);
            }
            v as u64
        }
        PY_T_STR => {
            let mut s: *mut GxStr = core::ptr::null_mut();
            let ok = py_to_str(r, &mut |t: &[u8]| {
                let p = str_alloc(t.len(), t.len());
                core::ptr::copy_nonoverlapping(t.as_ptr(), (p as *mut u8).add(STR_HEADER), t.len());
                s = p;
            });
            py_decref(r);
            if !ok {
                fail_python(site, depth);
            }
            s as u64
        }
        _ => box_py(r) as u64,
    }
}
