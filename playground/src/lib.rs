//! The GVM for the browser playground: a WebAssembly module with a tiny
//! C-style API, used by the playground's run worker (website/src/playground/).
//!
//! The page compiles Gexo to a `.gxb` JSON document (with the Python compiler
//! in Pyodide) and hands that JSON to [`gexo_run`]:
//!
//! 1. `gexo_alloc(len)` gives a buffer; the host copies the UTF-8 JSON into it.
//! 2. `gexo_run(ptr, len, limit)` runs it (and frees the buffer). Output goes
//!    to the one import, `env.gexo_write(ptr, len)`, a line at a time, so the
//!    page can show it while the program runs (and keep it if it is stopped).
//!    At most `limit` bytes are written; then the program is stopped.
//! 3. The result: 0 = finished, 1 = runtime error, 2 = output limit reached.
//!    After 1, `gexo_error_ptr()` / `gexo_error_len()` point at the error as
//!    one JSON object (the same JSON `gvm --json-errors` prints).

use std::cell::RefCell;
use std::io::{self, LineWriter, Write};

#[link(wasm_import_module = "env")]
extern "C" {
    /// Host function: `len` bytes of program output at `ptr` (UTF-8).
    fn gexo_write(ptr: *const u8, len: usize);
}

thread_local! {
    static ERROR: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

/// Sends output to the host and stops the program (with an error, which the
/// GVM treats like a closed pipe) once `limit` bytes are written.
struct HostOut {
    left: usize,
    hit_limit: bool,
}

impl Write for HostOut {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.hit_limit {
            return Err(io::Error::other("output limit"));
        }
        let n = buf.len().min(self.left);
        if n > 0 {
            unsafe { gexo_write(buf.as_ptr(), n) };
            self.left -= n;
        }
        if n < buf.len() {
            self.hit_limit = true;
            return Err(io::Error::other("output limit"));
        }
        Ok(n)
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

/// A buffer of `len` bytes for the host to fill. Freed by [`gexo_run`] or
/// [`gexo_free`].
#[no_mangle]
pub extern "C" fn gexo_alloc(len: usize) -> *mut u8 {
    let mut buf = Vec::<u8>::with_capacity(len.max(1));
    let ptr = buf.as_mut_ptr();
    std::mem::forget(buf);
    ptr
}

/// Frees a buffer from [`gexo_alloc`] that was not passed to [`gexo_run`].
///
/// # Safety
/// `ptr` and `len` must come from one `gexo_alloc(len)` call.
#[no_mangle]
pub unsafe extern "C" fn gexo_free(ptr: *mut u8, len: usize) {
    drop(Vec::from_raw_parts(ptr, 0, len.max(1)));
}

/// Runs the `.gxb` JSON document in the buffer (`len` bytes from
/// [`gexo_alloc`]; it is freed here). Returns 0 (finished), 1 (runtime
/// error, see [`gexo_error_ptr`]) or 2 (stopped at `limit` bytes of output).
///
/// # Safety
/// `ptr` and `len` must come from one `gexo_alloc(len)` call, filled by the host.
#[no_mangle]
pub unsafe extern "C" fn gexo_run(ptr: *mut u8, len: usize, limit: usize) -> u32 {
    let bytes = Vec::from_raw_parts(ptr, len, len.max(1));
    ERROR.with(|e| e.borrow_mut().clear());
    let json = match String::from_utf8(bytes) {
        Ok(json) => json,
        Err(_) => {
            set_error(gvm::RuntimeErrorInfo::without_place("the bytecode is not UTF-8".into()).to_json());
            return 1;
        }
    };
    let mut out = LineWriter::new(HostOut { left: limit, hit_limit: false });
    let result = gvm::run_bytecode(&json, &mut out);
    let _ = out.flush();
    let hit_limit = out.get_ref().hit_limit;
    match result {
        Err(info) => {
            set_error(info.to_json());
            1
        }
        Ok(()) if hit_limit => 2,
        Ok(()) => 0,
    }
}

fn set_error(json: String) {
    ERROR.with(|e| *e.borrow_mut() = json.into_bytes());
}

/// The last runtime error as JSON (valid until the next [`gexo_run`]).
#[no_mangle]
pub extern "C" fn gexo_error_ptr() -> *const u8 {
    ERROR.with(|e| e.borrow().as_ptr())
}

#[no_mangle]
pub extern "C" fn gexo_error_len() -> usize {
    ERROR.with(|e| e.borrow().len())
}
