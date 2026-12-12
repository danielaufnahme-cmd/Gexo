//! Builds the AOT runtime: `runtime/src/lib.rs` compiled as a no_std
//! staticlib for the target with fat LTO, embedded into the compiler with
//! `include_bytes!` (see `src/native/aot.rs`). Also records which system libraries it
//! needs.
//!
//! Size: the raw staticlib is ~5 MB because it carries all of
//! `compiler_builtins`. With fat LTO, our code plus the parts of `core` it
//! uses end up in ONE object (~230 KB) that only needs libc and `__udivti3`
//! (libgcc / compiler-rt, which `cc` links anyway). So on Unix-like targets
//! we embed just that object. On MSVC `__udivti3` is not in the C runtime,
//! so there we embed the whole archive.

use std::env;
use std::path::PathBuf;
use std::process::Command;

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    // Only the `native` feature (JIT + `--native-out`) needs the AOT runtime.
    if env::var_os("CARGO_FEATURE_NATIVE").is_none() {
        return;
    }
    let target = env::var("TARGET").unwrap();
    // JIT code keeps Gexo's call frames on the machine stack (up to 1000 of
    // them). Windows gives the main thread only 1 MB; reserve 64 MB like
    // the 8 MB or more of Linux and macOS, with room to spare.
    if target.contains("windows") {
        if target.contains("msvc") {
            println!("cargo:rustc-link-arg-bins=/STACK:67108864");
        } else {
            println!("cargo:rustc-link-arg-bins=-Wl,--stack,67108864");
        }
    }
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    let rustc = env::var("RUSTC").unwrap_or_else(|_| "rustc".into());
    let src = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap()).join("runtime/src/lib.rs");
    println!("cargo:rerun-if-changed={}", src.display());
    println!("cargo:rerun-if-changed={}", src.with_file_name("ffi.rs").display());
    println!("cargo:rerun-if-changed={}", src.with_file_name("text.rs").display());
    println!("cargo:rerun-if-changed={}", src.with_file_name("ffi").join("stdlib.rs").display());
    println!("cargo:rerun-if-changed={}", src.with_file_name("array.rs").display());
    println!("cargo:rerun-if-changed={}", src.with_file_name("object.rs").display());
    println!("cargo:rerun-if-changed={}", src.with_file_name("pyffi.rs").display());
    println!("cargo:rerun-if-changed={}", src.with_file_name("cffi.rs").display());
    println!("cargo:rerun-if-changed={}", src.with_file_name("ffi").join("c_calls.rs").display());

    let lib = out.join("gexo_rt_full.a");
    let output = Command::new(&rustc)
        .args(["--crate-type", "staticlib", "--crate-name", "gexo_rt", "--edition", "2021"])
        .args(["--target", &target])
        .args(["-C", "opt-level=3", "-C", "panic=abort", "-C", "codegen-units=1", "-C", "lto=fat"])
        .args(["-C", "debuginfo=0", "-C", "strip=debuginfo"])
        // PIC so the objects fit into position-independent executables.
        .args(["-C", "relocation-model=pic"])
        .args(["--cfg", "gx_staticlib", "--cfg", "feature=\"ffi\""])
        .args(["--print", "native-static-libs"])
        .arg("-o")
        .arg(&lib)
        .arg(&src)
        .output()
        .expect("could not run rustc to build the Gexo runtime");
    let stderr = String::from_utf8_lossy(&output.stderr);
    if !output.status.success() {
        panic!("building the Gexo runtime staticlib failed:\n{stderr}");
    }
    // "note: native-static-libs: -lc -lm ..." tells the linker flags.
    let libs = stderr
        .lines()
        .find_map(|l| l.split_once("native-static-libs:").map(|(_, r)| r.trim().to_string()))
        .unwrap_or_default();
    std::fs::write(out.join("gexo_rt_libs.txt"), libs).unwrap();

    let archive = std::fs::read(&lib).unwrap();
    let object = if target.contains("msvc") { None } else { lto_member(&archive) };
    let (bytes, kind) = match object {
        Some(o) => (o, "object"),
        None => (archive, "archive"),
    };
    std::fs::write(out.join("gexo_rt_static"), bytes).unwrap();
    std::fs::write(out.join("gexo_rt_kind.txt"), kind).unwrap();
}

/// Finds the LTO object of our crate in an `ar` archive (GNU or BSD names).
fn lto_member(ar: &[u8]) -> Option<Vec<u8>> {
    if !ar.starts_with(b"!<arch>\n") {
        return None;
    }
    let mut pos = 8;
    let mut long_names: &[u8] = &[];
    while pos + 60 <= ar.len() {
        let h = &ar[pos..pos + 60];
        let size: usize = std::str::from_utf8(&h[48..58]).ok()?.trim().parse().ok()?;
        let mut data = ar.get(pos + 60..pos + 60 + size)?;
        let raw = std::str::from_utf8(&h[..16]).ok()?.trim_end();
        let name: String = if raw == "//" {
            long_names = data;
            String::new()
        } else if let Some(n) = raw.strip_prefix("#1/") {
            // BSD: the name is the start of the data.
            let n: usize = n.parse().ok()?;
            let name = String::from_utf8_lossy(&data[..n]).trim_end_matches('\0').to_string();
            data = &data[n..];
            name
        } else if let Some(off) = raw.strip_prefix('/').and_then(|o| o.parse::<usize>().ok()) {
            let rest = long_names.get(off..)?;
            let end = rest.iter().position(|&c| c == b'\n' || c == 0).unwrap_or(rest.len());
            String::from_utf8_lossy(&rest[..end]).trim_end_matches('/').to_string()
        } else {
            raw.trim_end_matches('/').to_string()
        };
        if name.contains("gexo_rt") && name.ends_with(".o") {
            return Some(data.to_vec());
        }
        pos += 60 + size + (size & 1);
    }
    None
}
