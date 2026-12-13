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
        ("gx_str_from_char", gx_str_from_char as *const u8),
        ("gx_float_mod", gx_float_mod as *const u8),
        ("gx_error", gx_error as *const u8),
        ("gx_error_str", gx_error_str as *const u8),
        ("gx_exit", gx_exit as *const u8),
        ("gx_rt_start", gx_rt_start as *const u8),
        ("gx_rt_finish", gx_rt_finish as *const u8),
        ("gx_call_sites", &gx_call_sites as *const CallSites as *const u8),
        // The standard library (gvm/src/builtins.rs).
        ("gx_b_math_pow", gx_b_math_pow as *const u8),
        ("gx_b_math_fpow", gx_b_math_fpow as *const u8),
        ("gx_b_math_sqrt", gx_b_math_sqrt as *const u8),
        ("gx_b_math_floor", gx_b_math_floor as *const u8),
        ("gx_b_math_ceil", gx_b_math_ceil as *const u8),
        ("gx_b_math_round", gx_b_math_round as *const u8),
        ("gx_b_math_sin", gx_b_math_sin as *const u8),
        ("gx_b_math_cos", gx_b_math_cos as *const u8),
        ("gx_b_math_tan", gx_b_math_tan as *const u8),
        ("gx_b_math_log", gx_b_math_log as *const u8),
        ("gx_b_math_exp", gx_b_math_exp as *const u8),
        ("gx_b_math_to_int", gx_b_math_to_int as *const u8),
        ("gx_b_math_to_float", gx_b_math_to_float as *const u8),
        ("gx_b_strings_len", gx_b_strings_len as *const u8),
        ("gx_b_strings_upper", gx_b_strings_upper as *const u8),
        ("gx_b_strings_lower", gx_b_strings_lower as *const u8),
        ("gx_b_strings_trim", gx_b_strings_trim as *const u8),
        ("gx_b_strings_index_of", gx_b_strings_index_of as *const u8),
        ("gx_b_strings_starts_with", gx_b_strings_starts_with as *const u8),
        ("gx_b_strings_ends_with", gx_b_strings_ends_with as *const u8),
        ("gx_b_strings_substring", gx_b_strings_substring as *const u8),
        ("gx_b_strings_replace", gx_b_strings_replace as *const u8),
        ("gx_b_strings_to_int", gx_b_strings_to_int as *const u8),
        ("gx_b_strings_to_float", gx_b_strings_to_float as *const u8),
        ("gx_b_strings_from_int", gx_b_strings_from_int as *const u8),
        ("gx_b_strings_from_float", gx_b_strings_from_float as *const u8),
        ("gx_b_files_read", gx_b_files_read as *const u8),
        ("gx_b_files_write", gx_b_files_write as *const u8),
        ("gx_b_files_append", gx_b_files_append as *const u8),
        ("gx_b_files_exists", gx_b_files_exists as *const u8),
        ("gx_b_io_read_line", gx_b_io_read_line as *const u8),
        ("gx_b_io_at_end", gx_b_io_at_end as *const u8),
        ("gx_b_c_box", gx_b_c_box as *const u8),
        ("gx_b_c_unbox", gx_b_c_unbox as *const u8),
        ("gx_b_c_free", gx_b_c_free as *const u8),
        ("gx_b_c_string_at", gx_b_c_string_at as *const u8),
        // C functions (native/c_calls.rs).
        ("gx_c_sym", gx_c_sym as *const u8),
        ("gx_c_cstr", gx_c_cstr as *const u8),
        ("gx_c_free", gx_c_free as *const u8),
        ("gx_c_str", gx_c_str as *const u8),
        ("gx_c_arg_error", gx_c_arg_error as *const u8),
        ("gx_c_ret_error", gx_c_ret_error as *const u8),
        ("gx_arr_new", gx_arr_new as *const u8),
        ("gx_arr_lit", gx_arr_lit as *const u8),
        ("gx_arr_push", gx_arr_push as *const u8),
        ("gx_arr_pop", gx_arr_pop as *const u8),
        ("gx_arr_print", gx_arr_print as *const u8),
        ("gx_arr_globals", gx_arr_globals as *const u8),
        ("gx_arr_index_error", gx_arr_index_error as *const u8),
        ("gx_arr_kind_error", gx_arr_kind_error as *const u8),
        ("gx_shadow_top", &gx_shadow_top as *const ShadowTop as *const u8),
        ("gx_obj_new", gx_obj_new as *const u8),
        ("gx_obj_error", gx_obj_error as *const u8),
        ("gx_null_obj", &gx_null_obj as *const NullObj as *const u8),
        ("gx_py_op", gx_py_op as *const u8),
        ("gx_py_config", gx_py_config as *const u8),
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

    /// Frees every array and object (for the leak tests), then returns the garbage
    /// collector's counters: (collections, most bytes of arrays alive at
    /// once).
    pub fn finish_arrays() -> (u64, usize) {
        let (collections, peak, _) = gexo_rt::gc_stats();
        // SAFETY: compiled code has finished; nothing uses an array any more.
        unsafe { gexo_rt::gx_arr_free_all() };
        (collections, peak)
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
