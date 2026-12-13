//! The GVM's engines must all print the same: every program in
//! tests/programs runs on the checked loop, the fast loop, the JIT, the
//! default engine and as a native executable (`gvm --native-out`), and each
//! must print exactly the `.out` file and exit with 1 if it ends in a runtime
//! error, else 0.
//!
//! Without the `native` feature only the interpreters run.
//!
//! The programs are compiled with the Python compiler (`python3`, else
//! `python`; GEXO_PYTHON overrides) into this test's temporary folder.

use std::path::{Path, PathBuf};
use std::process::{Command, Output};

fn programs() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/programs")
}

fn gvm() -> Command {
    Command::new(env!("CARGO_BIN_EXE_gvm"))
}

fn check(name: &str, mode: &str, output: &Output) {
    let want = std::fs::read_to_string(programs().join(format!("{name}.out"))).unwrap();
    let code = if want.contains("Runtime error: ") { 1 } else { 0 };
    let got = String::from_utf8_lossy(&output.stdout);
    assert_eq!(got, want, "{name} ({mode}): wrong output; stderr: {}", String::from_utf8_lossy(&output.stderr));
    assert_eq!(output.status.code(), Some(code), "{name} ({mode}): wrong exit status");
}

/// Compiles tests/programs/<name>.gx to a new .gxb file (tests run in
/// parallel, so each call gets its own file).
fn compiled(name: &str) -> PathBuf {
    use std::sync::atomic::{AtomicUsize, Ordering};
    static COUNT: AtomicUsize = AtomicUsize::new(0);
    let n = COUNT.fetch_add(1, Ordering::Relaxed);
    let gxb = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!("{name}-{}-{n}.gxb", std::process::id()));
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
    let script = "import json, sys; sys.path.insert(0, sys.argv[1]); \
                  from gexo import bytecode_document, compile_source; \
                  source = open(sys.argv[2]).read(); \
                  open(sys.argv[3], 'w').write(json.dumps(bytecode_document(compile_source(source)[2])))";
    let pythons = match std::env::var("GEXO_PYTHON") {
        Ok(p) => vec![p],
        Err(_) => vec!["python3".to_string(), "python".to_string()],
    };
    for python in pythons {
        let Ok(out) = Command::new(&python)
            .args(["-c", script])
            .arg(root)
            .arg(programs().join(format!("{name}.gx")))
            .arg(&gxb)
            .output()
        else {
            continue;
        };
        assert!(out.status.success(), "compiling {name}.gx failed: {}", String::from_utf8_lossy(&out.stdout));
        return gxb;
    }
    panic!("these tests need Python 3 to compile the Gexo programs (set GEXO_PYTHON)");
}

fn build_native(gxb: &Path, exe: &Path) -> PathBuf {
    let build = gvm().arg("--native-out").arg(exe).arg(gxb).output().unwrap();
    assert!(build.status.success(), "{}: build failed: {}", gxb.display(), String::from_utf8_lossy(&build.stdout));
    if cfg!(windows) {
        exe.with_extension("exe")
    } else {
        exe.to_path_buf()
    }
}

fn every_mode(name: &str) {
    let gxb = compiled(name);
    for mode in ["checked", "fast", "interp", "jit", ""] {
        if mode == "jit" && cfg!(not(feature = "native")) {
            continue;
        }
        let output = gvm().arg(&gxb).env("GVM_MODE", mode).output().unwrap();
        check(name, if mode.is_empty() { "default" } else { mode }, &output);
    }
    if cfg!(not(feature = "native")) {
        return;
    }
    let exe = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!("native_{name}"));
    let exe = build_native(&gxb, &exe);
    check(name, "native executable", &Command::new(&exe).output().unwrap());
}

macro_rules! programs {
    ($($name:ident),* $(,)?) => {
        $( #[test] fn $name() { every_mode(stringify!($name)); } )*

        #[test]
        fn every_program_is_listed() {
            let listed = [$(stringify!($name)),*];
            for entry in std::fs::read_dir(programs()).unwrap() {
                let p = entry.unwrap().path();
                if p.extension().is_some_and(|e| e == "gx") {
                    let stem = p.file_stem().unwrap().to_string_lossy().to_string();
                    assert!(listed.contains(&stem.as_str()) || stem == "c_sqlite", "{stem}.gx is not in the programs! list");
                }
            }
        }
    };
}

programs!(
    break_continue,
    call_depth_exceeded,
    call_depth_ok,
    calls,
    chars,
    compare_branch,
    counting_overflow,
    div_zero,
    float_div_zero,
    float_mod_zero,
    floats,
    globals,
    hello,
    infinite_recursion,
    int_arith,
    invalid_char,
    loops,
    mod_zero,
    mod_zero_k,
    overflow_add,
    overflow_div,
    overflow_mul,
    overflow_neg,
    overflow_sub,
    stdlib,
    strings,
    arrays,
    array_strings,
    array_index_error,
    array_pop_empty,
    array_gc_stress,
    mixed_features,
    objects,
    object_null,
    object_gc_stress,
    python_basics,
    python_error,
    c_libm,
    c_int_range,
    c_extern,
);

/// SQLite through `import c.sqlite3;` in every engine; skipped where the
/// library is not installed.
#[test]
fn c_sqlite() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
    let python = std::env::var("GEXO_PYTHON").unwrap_or_else(|_| "python3".to_string());
    let found = Command::new(python)
        .args(["-c", "import sys; sys.path.insert(0, sys.argv[1]); from compiler import c_imports; c_imports.find_library('sqlite3')"])
        .arg(root)
        .output()
        .is_ok_and(|out| out.status.success());
    if !found {
        eprintln!("c_sqlite skipped: the C library sqlite3 is not installed");
        return;
    }
    every_mode("c_sqlite");
}

/// Refcounting in compiled code is balanced: every heap string is freed by
/// the end.
#[cfg(feature = "native")]
#[test]
fn strings_do_not_leak() {
    for name in [
        "strings", "globals", "calls", "hello", "chars", "stdlib", "arrays", "array_strings", "array_gc_stress",
        "mixed_features", "objects", "object_gc_stress", "c_libm", "c_extern",
    ] {
        let output = gvm().arg(compiled(name)).env("GVM_MODE", "jit").env("GVM_LIVE_STRINGS", "1").output().unwrap();
        assert_eq!(String::from_utf8_lossy(&output.stderr), "live strings: 0\n", "{name}");
    }
}

/// The garbage collector keeps memory bounded: array_gc_stress makes 300000
/// arrays (about 160 MB in all), object_gc_stress 400000 objects in cycles
/// (each pair points at each other) with strings and arrays in them, but at
/// most a few MB are alive at once, in the interpreters and in compiled code
/// (where the roots are the shadow stack, see runtime/src/array.rs).
#[test]
fn garbage_is_collected() {
    for (name, mode) in ["array_gc_stress", "object_gc_stress"]
        .into_iter()
        .flat_map(|name| ["checked", "fast", "jit"].map(|mode| (name, mode)))
    {
        let gxb = compiled(name);
        if mode == "jit" && cfg!(not(feature = "native")) {
            continue;
        }
        let output = gvm().arg(&gxb).env("GVM_MODE", mode).env("GVM_GC_STATS", "1").output().unwrap();
        let stats = String::from_utf8_lossy(&output.stderr).to_string();
        let words: Vec<&str> = stats.split_whitespace().collect();
        // "gc: N collections, peak B bytes"
        assert!(words.len() >= 6 && words[0] == "gc:", "{name} {mode}: {stats}");
        let collections: u64 = words[1].parse().unwrap();
        let peak: u64 = words[4].parse().unwrap();
        assert!(collections > 10, "{name} {mode}: {stats}");
        assert!(peak < 8_000_000, "{name} {mode}: {stats}");
    }
}

#[cfg(feature = "native")]
/// Hand-written bytecode that adds a string to an int: `verify` refuses it,
/// so it cannot be compiled.
const BADLY_TYPED: &str = r#"{"format": "gxb", "version": 7, "functions": {"<main>": {"params": [], "locals": [],
    "registers": 3, "code": [["LOAD_CONST", [0, 1]], ["PRINTLN", 0], ["LOAD_CONST", [1, "x"]],
    ["ADD_INT", [2, 0, 1]], ["HALT", null]]}}}"#;

#[cfg(feature = "native")]
fn with_stdin(mut cmd: Command, input: &str) -> Output {
    use std::io::Write;
    use std::process::Stdio;
    let mut child = cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().unwrap();
    child.stdin.take().unwrap().write_all(input.as_bytes()).unwrap();
    child.wait_with_output().unwrap()
}

/// By default a program the JIT cannot take runs in the checked loop,
/// without a word; GVM_MODE=jit says why and fails.
#[cfg(feature = "native")]
#[test]
fn programs_the_jit_cannot_take() {
    let mut cmd = gvm();
    cmd.arg("-");
    let out = with_stdin(cmd, BADLY_TYPED);
    assert_eq!(
        String::from_utf8_lossy(&out.stdout),
        "1\nRuntime error: Operator 'ADD_INT' cannot be applied to int and string\n"
    );
    assert_eq!(out.status.code(), Some(1));

    let mut cmd = gvm();
    cmd.arg("-").env("GVM_MODE", "jit");
    let out = with_stdin(cmd, BADLY_TYPED);
    assert_eq!(
        String::from_utf8_lossy(&out.stdout),
        "Runtime error: GVM_MODE=jit, but the program cannot be compiled: the type of some values cannot be proven\n"
    );
    assert_eq!(out.status.code(), Some(1));

    let exe = Path::new(env!("CARGO_TARGET_TMPDIR")).join("native_badly_typed");
    let mut cmd = gvm();
    cmd.arg("--native-out").arg(&exe).arg("-");
    let out = with_stdin(cmd, BADLY_TYPED);
    assert_eq!(
        String::from_utf8_lossy(&out.stdout),
        "GEXO: this program cannot be compiled to a native executable: the type of some values cannot be \
         proven; use `gexo run`\n"
    );
    assert_eq!(out.status.code(), Some(1));
    assert!(!exe.exists());
}

#[cfg(feature = "native")]
#[test]
fn missing_linker_is_reported() {
    let exe = Path::new(env!("CARGO_TARGET_TMPDIR")).join("native_no_linker");
    let out = gvm()
        .arg("--native-out")
        .arg(&exe)
        .arg(compiled("hello"))
        .env("GEXO_LINKER", "/no/such/linker")
        .output()
        .unwrap();
    let text = String::from_utf8_lossy(&out.stdout);
    assert!(text.starts_with("GEXO: could not run the linker '/no/such/linker'"), "{text}");
    assert_eq!(out.status.code(), Some(1));
}

/// A closed output ends the program quietly with status 0 in every engine.
#[cfg(all(unix, feature = "native"))]
#[test]
fn closed_output_stops_quietly() {
    use std::process::Stdio;
    let gxb = compiled("loops");
    let exe = build_native(&gxb, &Path::new(env!("CARGO_TARGET_TMPDIR")).join("native_closed"));
    for (mut cmd, what) in [(gvm(), "jit"), (Command::new(&exe), "native")] {
        if what == "jit" {
            cmd.arg(&gxb).env("GVM_MODE", "jit");
        }
        let mut child = cmd.stdout(Stdio::piped()).spawn().unwrap();
        drop(child.stdout.take()); // closed before anything is written
        assert_eq!(child.wait().unwrap().code(), Some(0), "{what}");
    }
}

/// Rust's shortest float formatting, as the GVM printed floats before: on an
/// exact decimal tie it took the larger candidate.
fn old_format(x: f64) -> String {
    format!("{:e}", x.abs())
}

/// Floats print exactly like Python's `repr`, on thousands of values that
/// Python printed (random bit patterns, short decimals and many exact
/// decimal ties, where Python rounds half to even). GVM_FLOAT_CASES can
/// name a bigger file of the same format.
#[test]
fn floats_print_like_python() {
    let path = std::env::var("GVM_FLOAT_CASES")
        .map(PathBuf::from)
        .unwrap_or_else(|_| Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/float_cases.txt"));
    let cases = std::fs::read_to_string(path).unwrap();
    let (mut n, mut ties) = (0, 0);
    for line in cases.lines().filter(|l| !l.starts_with('#')) {
        let (bits, python) = line.split_once(' ').unwrap();
        let x = f64::from_bits(u64::from_str_radix(bits, 16).unwrap());
        let mut buf = [0u8; 64];
        let len = gexo_rt::format_float_to(x, &mut buf);
        assert_eq!(std::str::from_utf8(&buf[..len]).unwrap(), python, "bits {bits}");
        // A tie: Python's digits differ from Rust's shortest ones.
        let digits: String = python.split('e').next().unwrap().chars().filter(|c| c.is_ascii_digit()).collect();
        let old: String = old_format(x).split('e').next().unwrap().chars().filter(|c| c.is_ascii_digit()).collect();
        if digits.trim_matches('0') != old.trim_matches('0') {
            ties += 1;
        }
        n += 1;
    }
    assert!(n >= 4000, "{n} cases");
    assert!(ties >= 50, "only {ties} ties among the cases");
}
