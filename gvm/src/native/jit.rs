//! JIT: compile a GVM program into executable memory in this process and
//! run it.
//!
//! Executable memory comes from `cranelift-jit`'s default provider: pages are
//! mapped read+write, code is copied in, then `mprotect`ed to read+execute
//! (`region::protect`; `VirtualProtect` on Windows) after the icache is
//! cleared. Pages are never writable and executable at the same time.
//! On Apple Silicon that works for normal (non-hardened-runtime) binaries;
//! a notarized binary with the hardened runtime needs the
//! `com.apple.security.cs.allow-unsigned-executable-memory` entitlement (or a
//! custom `JITMemoryProvider` using `MAP_JIT` + `allow-jit`).

use cranelift_jit::{JITBuilder, JITModule};
use cranelift_module::default_libcall_names;

use super::translate::translate;
use crate::verify::Analysis;
use crate::Program;

/// Address of every runtime function compiled code may call.
pub fn runtime_symbols() -> Vec<(&'static str, *const u8)> {
    use gexo_rt::*;
    vec![
        ("gx_print_int", gx_print_int as *const u8),
        ("gx_print_float", gx_print_float as *const u8),
        ("gx_print_bool", gx_print_bool as *const u8),
        ("gx_print_str", gx_print_str as *const u8),
        ("gx_print_none", gx_print_none as *const u8),
        ("gx_print_newline", gx_print_newline as *const u8),
        ("gx_str_incref", gx_str_incref as *const u8),
        ("gx_str_decref", gx_str_decref as *const u8),
        ("gx_str_concat", gx_str_concat as *const u8),
        ("gx_str_append", gx_str_append as *const u8),
        ("gx_str_eq", gx_str_eq as *const u8),
        ("gx_float_mod", gx_float_mod as *const u8),
        ("gx_error", gx_error as *const u8),
        ("gx_error_str", gx_error_str as *const u8),
        ("gx_exit", gx_exit as *const u8),
        ("gx_rt_start", gx_rt_start as *const u8),
        ("gx_rt_finish", gx_rt_finish as *const u8),
        ("gx_call_sites", &gx_call_sites as *const CallSites as *const u8),
    ]
}

/// Checks that this machine can JIT (supported ISA).
pub fn available() -> Result<(), String> {
    cranelift_native::builder().map(|_| ()).map_err(|e| format!("JIT not available on this machine: {e}"))
}

/// A compiled program, ready to run. Keeps the code memory alive.
pub struct Compiled {
    _module: JITModule,
    main: extern "C" fn(i64),
}

/// Compiles `program` for the host CPU (Cranelift `opt_level=speed`,
/// host features detected by `cranelift-native`). `Err` says why it cannot
/// (the GVM then runs the program in an interpreter).
pub fn compile(program: &Program, analysis: &Analysis) -> Result<Compiled, String> {
    available()?;
    // Functions may return up to 4 values (one per class of value); past
    // the registers the ABI has for results, they go through memory.
    let flags = [("opt_level", "speed"), ("enable_multi_ret_implicit_sret", "true")];
    let mut builder =
        JITBuilder::with_flags(&flags, default_libcall_names()).map_err(|e| format!("JIT setup failed: {e}"))?;
    for (name, addr) in runtime_symbols() {
        builder.symbol(name, addr);
    }
    let mut module = JITModule::new(builder);
    let t = translate(&mut module, program, analysis)?;
    module.finalize_definitions().map_err(|e| format!("JIT could not finalize code: {e}"))?;
    let ptr = module.get_finalized_function(t.main);
    // SAFETY: `main` was compiled with the host's default (C) calling
    // convention and the signature `fn(depth: i64)`.
    let main = unsafe { std::mem::transmute::<*const u8, extern "C" fn(i64)>(ptr) };
    Ok(Compiled { _module: module, main })
}

impl Compiled {
    /// Runs `main`. Output goes through the runtime's stdout buffer; a
    /// runtime error calls the runtime's error hook (see
    /// `gexo_rt::set_error_hook`) or prints `Runtime error: ...`, and exits
    /// the process with status 1.
    pub fn run(&self) {
        gexo_rt::gx_rt_start();
        (self.main)(1);
        gexo_rt::gx_rt_finish();
    }

    /// Heap strings not freed yet (0 after `run` if refcounting is balanced).
    pub fn live_strings() -> i64 {
        gexo_rt::gx_rt_live_strings()
    }
}


/// The calls that led to an error the runtime reports at `site` in a
/// function running at `depth`, as engine frames (innermost first).
pub fn error_frames(program: &Program, site: u32, depth: i64) -> Vec<(u32, u32)> {
    let mut frames: Vec<(u32, u32)> = program.site_of_id(site).into_iter().collect();
    for d in (1..depth).rev() {
        frames.extend(program.site_of_id(gexo_rt::call_site(d)));
    }
    frames
}
