//! AOT: compile a program to a native object file with `cranelift-object`
//! and link it with the embedded runtime into a standalone executable using
//! the system linker.
//!
//! The object holds the compiled Gexo functions (local symbols), the string
//! literals and a C `main(argc, argv)` that does
//! `gx_rt_start(); gexo_main(1); gx_rt_finish(); return 0`.
//! The runtime (`gexo_rt`, about 300 KB, no Rust std) is embedded in the
//! GVM by `build.rs` and written next to the object at link time, so a
//! user only needs a C linker, not Rust.

use std::path::{Path, PathBuf};
use std::process::Command;

use cranelift_codegen::ir::{types, AbiParam, InstBuilder};
use cranelift_codegen::settings::{self, Configurable};
use cranelift_frontend::{FunctionBuilder, FunctionBuilderContext};
use cranelift_module::{default_libcall_names, DataDescription, Linkage, Module};
use cranelift_object::{ObjectBuilder, ObjectModule};

use super::translate::translate;
use crate::verify::Analysis;
use crate::Program;

/// The runtime staticlib for the target this crate was built for.
pub static RUNTIME_LIB: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/gexo_rt_static"));
/// "object" (one relocatable object) or "archive" (a full staticlib).
pub static RUNTIME_KIND: &str = include_str!(concat!(env!("OUT_DIR"), "/gexo_rt_kind.txt"));
/// System libraries the runtime needs (`rustc --print native-static-libs`).
pub static RUNTIME_LIBS: &str = include_str!(concat!(env!("OUT_DIR"), "/gexo_rt_libs.txt"));

/// Compiles `program` into the bytes of a native object file for the host
/// (ELF on Linux, Mach-O on macOS, COFF on Windows).
pub fn object_bytes(program: &Program, analysis: &Analysis) -> Result<Vec<u8>, String> {
    let mut flags = settings::builder();
    flags.set("opt_level", "speed").unwrap();
    flags.set("enable_multi_ret_implicit_sret", "true").unwrap();
    // Position-independent code: modern Linux/macOS link PIE by default.
    flags.set("is_pic", "true").unwrap();
    let isa = cranelift_native::builder()
        .map_err(|e| format!("cannot compile native code for this machine: {e}"))?
        .finish(settings::Flags::new(flags))
        .map_err(|e| e.to_string())?;
    let builder = ObjectBuilder::new(isa, "gexo_program", default_libcall_names()).map_err(|e| e.to_string())?;
    let mut module = ObjectModule::new(builder);
    let t = translate(&mut module, program, analysis)?;

    // Where each site is, for runtime error messages.
    let table_id = module.declare_data("gx_site_table", Linkage::Local, false, false).map_err(|e| e.to_string())?;
    let mut desc = DataDescription::new();
    desc.define(crate::errors::site_table(program).into_boxed_slice());
    desc.set_align(4);
    module.define_data(table_id, &desc).map_err(|e| e.to_string())?;

    // int main(int argc, char **argv)
    let ptr = module.target_config().pointer_type();
    let mut sites_sig = module.make_signature();
    sites_sig.params.push(AbiParam::new(ptr));
    let sites_id = module.declare_function("gx_rt_sites", Linkage::Import, &sites_sig).map_err(|e| e.to_string())?;
    let mut sig = module.make_signature();
    sig.params.push(AbiParam::new(types::I32));
    sig.params.push(AbiParam::new(ptr));
    sig.returns.push(AbiParam::new(types::I32));
    let main_id = module.declare_function("main", Linkage::Export, &sig).map_err(|e| e.to_string())?;
    let tcfg = module.target_config();
    let mut ctx = module.make_context();
    ctx.func.signature = sig;
    {
        let mut fbc = FunctionBuilderContext::new();
        let mut b = FunctionBuilder::new(&mut ctx.func, &mut fbc);
        let entry = b.create_block();
        b.append_block_params_for_function_params(entry);
        b.switch_to_block(entry);
        let start = module.declare_func_in_func(t.rt_start, b.func);
        let finish = module.declare_func_in_func(t.rt_finish, b.func);
        let gexo_main = module.declare_func_in_func(t.main, b.func);
        let set_sites = module.declare_func_in_func(sites_id, b.func);
        let table = module.declare_data_in_func(table_id, b.func);
        let table = b.ins().symbol_value(ptr, table);
        b.ins().call(set_sites, &[table]);
        b.ins().call(start, &[]);
        let depth = b.ins().iconst(types::I64, 1);
        b.ins().call(gexo_main, &[depth]);
        b.ins().call(finish, &[]);
        let zero = b.ins().iconst(types::I32, 0);
        b.ins().return_(&[zero]);
        b.seal_all_blocks();
        b.finalize(tcfg);
    }
    module.define_function(main_id, &mut ctx).map_err(|e| format!("{e:?}"))?;
    module.finish().emit().map_err(|e| e.to_string())
}

/// What kind of linker command line to build.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Flavor {
    /// cc / clang / gcc (Linux, macOS, MinGW).
    Gcc,
    /// link.exe / lld-link (Windows MSVC).
    Msvc,
}

/// A linker that was found.
pub struct Linker {
    cmd: Command,
    flavor: Flavor,
    pub name: String,
}

fn on_path(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path) {
        let p = dir.join(name);
        if p.is_file() {
            return Some(p);
        }
        if cfg!(windows) {
            let p = dir.join(format!("{name}.exe"));
            if p.is_file() {
                return Some(p);
            }
        }
    }
    None
}

/// Finds the system linker. `GEXO_LINKER` overrides the search (a program
/// name or path; its flavor is guessed from the name).
pub fn find_linker() -> Result<Linker, String> {
    let flavor_of = |name: &str| {
        let stem = Path::new(name).file_stem().map(|s| s.to_string_lossy().to_ascii_lowercase()).unwrap_or_default();
        if stem == "link" || stem == "lld-link" {
            Flavor::Msvc
        } else {
            Flavor::Gcc
        }
    };
    if let Ok(l) = std::env::var("GEXO_LINKER") {
        return Ok(Linker { cmd: Command::new(&l), flavor: flavor_of(&l), name: l });
    }
    if cfg!(all(windows, target_env = "msvc")) {
        #[cfg(all(windows, target_env = "msvc"))]
        {
            // Finds link.exe through the Visual Studio installation even
            // outside a "Developer Command Prompt".
            if let Some(cmd) = cc::windows_registry::find_tool("x86_64-pc-windows-msvc", "link.exe")
                .or_else(|| cc::windows_registry::find_tool("aarch64-pc-windows-msvc", "link.exe"))
                .map(|t| t.to_command())
            {
                return Ok(Linker { cmd, flavor: Flavor::Msvc, name: "link.exe".into() });
            }
        }
        for name in ["link.exe", "lld-link.exe"] {
            if let Some(p) = on_path(name) {
                return Ok(Linker { cmd: Command::new(p), flavor: Flavor::Msvc, name: name.into() });
            }
        }
        return Err("no linker found: install the Visual Studio Build Tools (\"Desktop development with C++\"), \
                    or put link.exe / lld-link.exe on PATH, or set GEXO_LINKER"
            .into());
    }
    for name in ["cc", "clang", "gcc"] {
        if let Some(p) = on_path(name) {
            return Ok(Linker { cmd: Command::new(p), flavor: Flavor::Gcc, name: name.into() });
        }
    }
    Err(if cfg!(target_os = "macos") {
        "no C linker found: run `xcode-select --install`, or set GEXO_LINKER".into()
    } else if cfg!(windows) {
        "no C linker found: install MinGW-w64 gcc or clang, or set GEXO_LINKER".into()
    } else {
        "no C linker found (tried cc, clang, gcc): install gcc or clang (e.g. `sudo apt install gcc`, \
         `sudo pacman -S gcc`), or set GEXO_LINKER"
            .into()
    })
}

/// Links `object` (from `object_bytes`) with the runtime into the
/// executable `out`. Temporary files go to a private temp folder that is
/// removed afterwards.
pub fn link(object: &[u8], out: &Path) -> Result<PathBuf, String> {
    let mut linker = find_linker()?;
    let mut out = out.to_path_buf();
    if cfg!(windows) && out.extension().is_none() {
        out.set_extension("exe");
    }
    let tmp = std::env::temp_dir().join(format!(
        "gexo-link-{}-{}",
        std::process::id(),
        std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0)
    ));
    std::fs::create_dir_all(&tmp).map_err(|e| format!("cannot create {}: {e}", tmp.display()))?;
    let result = (|| {
        let msvc = linker.flavor == Flavor::Msvc;
        let obj = tmp.join(if msvc { "program.obj" } else { "program.o" });
        let lib = tmp.join(match (RUNTIME_KIND, msvc) {
            ("object", false) => "gexo_rt.o",
            ("object", true) => "gexo_rt.obj",
            (_, false) => "libgexo_rt.a",
            (_, true) => "gexo_rt.lib",
        });
        std::fs::write(&obj, object).map_err(|e| e.to_string())?;
        std::fs::write(&lib, RUNTIME_LIB).map_err(|e| e.to_string())?;
        let cmd = &mut linker.cmd;
        if msvc {
            cmd.arg("/NOLOGO").arg(format!("/OUT:{}", out.display())).arg(&obj).arg(&lib);
            // 64 MB of stack: 1000 nested Gexo calls (the limit) fit with
            // room to spare (Windows' default is 1 MB).
            cmd.args(["/SUBSYSTEM:CONSOLE", "/OPT:REF", "/OPT:ICF", "/STACK:67108864"]);
            cmd.args(RUNTIME_LIBS.split_whitespace());
            cmd.args(["msvcrt.lib", "ucrt.lib", "vcruntime.lib", "legacy_stdio_definitions.lib"]);
        } else {
            cmd.arg("-o").arg(&out).arg(&obj).arg(&lib);
            cmd.args(RUNTIME_LIBS.split_whitespace());
            if cfg!(target_os = "macos") {
                cmd.arg("-Wl,-dead_strip");
            } else if cfg!(windows) {
                // MinGW; 64 MB of stack as with MSVC above.
                cmd.args(["-lm", "-Wl,--gc-sections", "-s", "-Wl,--stack,67108864"]);
            } else {
                cmd.args(["-lm", "-Wl,--gc-sections", "-s"]);
            }
        }
        let output = cmd.output().map_err(|e| format!("could not run the linker '{}': {e}", linker.name))?;
        if !output.status.success() {
            return Err(format!(
                "linking with '{}' failed:\n{}{}",
                linker.name,
                String::from_utf8_lossy(&output.stdout),
                String::from_utf8_lossy(&output.stderr)
            ));
        }
        Ok(out.clone())
    })();
    let _ = std::fs::remove_dir_all(&tmp); // only our own temp files
    result
}

/// `object_bytes` + `link`.
pub fn build_executable(program: &Program, analysis: &Analysis, out: &Path) -> Result<PathBuf, String> {
    let obj = object_bytes(program, analysis)?;
    link(&obj, out)
}
