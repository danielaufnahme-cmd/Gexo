//! GVM — the Gexo Virtual Machine.
//!
//! Runs bytecode made by the Gexo compiler (`gexo build`):
//!
//!     gvm program.gxb      run a .gxb file
//!     gvm -                read the bytecode from stdin (used by `gexo run file.gx`)
//!     gvm --json-errors .. a runtime error is one JSON line on stderr (for `gexo run`)
//!
//! A runtime error prints `Runtime error: <message> at <file>:<line>:<column>`
//! after the program's output and exits with status 1 (the place comes from
//! the bytecode's line tables). The engines live in the library (`lib.rs`).
//!
//! How it is fast:
//!
//! * It is a register machine. Every function has numbered registers (its
//!   parameters, locals and temporaries), and an instruction names them
//!   directly: `ADD_INT [x, y, z]` is `x = y + z` in one step.
//! * Instructions are typed. The compiler knows the types, so `ADD_INT` only
//!   has to add two ints; it never has to work out what kind of `+` it is.
//! * Common pairs are one instruction: compare-and-jump, `x + 5`, `x < 100`.
//! * Before running, `load` checks every register number, jump target and
//!   call. So the main loops can skip those checks (see the `unsafe` notes).
//! * `verify.rs` works out the type of every register at every instruction.
//!   When that succeeds (always for compiler output), `fast.rs` runs the
//!   program with untagged 8-byte registers and no type checks. Otherwise
//!   `execute_checked` below runs it with tagged values, checking each type.
//! * Calls copy nothing: the caller computes the arguments right where the
//!   called function's parameters will be.
//!
//! Faster still, by default (feature `native`): a program the fast loop can
//! run is compiled to machine code with Cranelift and runs as that (the JIT,
//! `src/native/`). `gvm --native-out FILE` writes it as a standalone
//! executable instead. `GVM_MODE` picks the engine:
//!
//!     (unset)    JIT; else the fast loop; else the checked loop
//!     jit        JIT only: says why and exits 1 if it cannot
//!     interp     fast loop if it can, else the checked loop (no JIT)
//!     fast       fast loop only (refuses programs it cannot run)
//!     checked    checked loop only

use std::io::{self, IsTerminal, Read, Write};
use std::process;

use gvm::{errors, load, run, Program, RunError};

/// How a runtime error is shown: one plain line on stdout, or (with
/// `--json-errors`, for `gexo run`) one JSON line on stderr.
#[derive(Clone, Copy, PartialEq)]
enum ErrorFormat {
    Plain,
    Json,
}

/// Prints a runtime error and ends the process with status 1.
fn report(program: &Program, error: &RunError, format: ErrorFormat) -> ! {
    let info = errors::describe(program, error);
    match format {
        ErrorFormat::Plain => println!("Runtime error: {}", info.plain()),
        ErrorFormat::Json => eprintln!("{}", info.to_json()),
    }
    let _ = io::stdout().flush();
    process::exit(1)
}

/// An error before the program runs (no place in the source).
fn fail(message: &str, format: ErrorFormat) -> ! {
    match format {
        ErrorFormat::Plain => println!("Runtime error: {}", message),
        ErrorFormat::Json => eprintln!("{}", gvm::RuntimeErrorInfo::without_place(message.into()).to_json()),
    }
    process::exit(1)
}

#[cfg(feature = "native")]
thread_local! {
    /// The program the JIT runs and the error format, for `jit_error`.
    static JIT_CONTEXT: std::cell::Cell<Option<(*const Program, ErrorFormat)>> =
        const { std::cell::Cell::new(None) };
}

/// The runtime's error hook while JIT code runs: shows the error with the
/// program's line tables, like the interpreters.
#[cfg(feature = "native")]
fn jit_error(message: &[u8], site: u32, depth: i64) -> ! {
    let Some((program, format)) = JIT_CONTEXT.with(|c| c.get()) else {
        process::exit(1);
    };
    // SAFETY: set in `run_jit` from a program that outlives the run.
    let program = unsafe { &*program };
    let error = RunError {
        message: String::from_utf8_lossy(message).into_owned(),
        frames: gvm::native::jit::error_frames(program, site, depth),
    };
    report(program, &error, format)
}

/// Compiles and runs the program as machine code. Returns only if it cannot
/// be compiled (with the reason); after running, it ends the process (a
/// runtime error inside exits with status 1 right there).
#[cfg(feature = "native")]
fn run_jit(program: &Program, format: ErrorFormat) -> String {
    use gvm::native;
    let Some(analysis) = gvm::verify::analyze(program) else {
        return "the type of some values cannot be proven".into();
    };
    match native::jit::compile(program, &analysis) {
        Ok(compiled) => {
            JIT_CONTEXT.with(|c| c.set(Some((program as *const Program, format))));
            gexo_rt::set_error_hook(jit_error);
            compiled.run();
            if std::env::var_os("GVM_GC_STATS").is_some() || std::env::var_os("GVM_LIVE_STRINGS").is_some() {
                let (collections, peak) = native::jit::Compiled::finish_arrays();
                if std::env::var_os("GVM_GC_STATS").is_some() {
                    eprintln!("gc: {} collections, peak {} bytes", collections, peak);
                }
            }
            if std::env::var_os("GVM_LIVE_STRINGS").is_some() {
                // For the leak tests (after every array is freed).
                eprintln!("live strings: {}", native::jit::Compiled::live_strings());
            }
            process::exit(0);
        }
        Err(e) => e,
    }
}

/// `gvm --native-out FILE`: writes the program as a standalone executable.
fn build_native(program: &Program, out: &str) -> Result<(), String> {
    #[cfg(feature = "native")]
    {
        use gvm::native;
        let cannot = |why: &str| {
            format!("this program cannot be compiled to a native executable: {}; use `gexo run`", why)
        };
        let analysis =
            gvm::verify::analyze(program).ok_or_else(|| cannot("the type of some values cannot be proven"))?;
        native::translate::check(program, &analysis).map_err(|e| cannot(&e))?;
        native::aot::build_executable(program, &analysis, std::path::Path::new(out)).map(|_| ())
    }
    #[cfg(not(feature = "native"))]
    {
        let _ = (program, out);
        Err("this GVM was built without native code support (cargo feature `native`)".into())
    }
}

fn main() {
    let mut args: Vec<String> = std::env::args().collect();
    let mut format = ErrorFormat::Plain;
    if let Some(i) = args.iter().position(|a| a == "--json-errors") {
        args.remove(i);
        format = ErrorFormat::Json;
    }
    let mut native_out = None;
    if args.len() == 4 && args[1] == "--native-out" {
        native_out = Some(args.remove(2));
        args.remove(1);
    }
    if args.len() != 2 {
        println!("Usage: gvm [--json-errors] <file.gxb>");
        println!("       gvm [--json-errors] -   (read bytecode from stdin)");
        println!("       gvm --native-out <executable> <file.gxb or ->");
        process::exit(1);
    }
    let file = &args[1];

    let (text, shown_name) = if file == "-" {
        let mut text = String::new();
        if io::stdin().read_to_string(&mut text).is_err() {
            fail("could not read bytecode from stdin", format);
        }
        (text, "<stdin>".to_string())
    } else {
        match std::fs::read(file) {
            Ok(bytes) => (String::from_utf8_lossy(&bytes).into_owned(), file.clone()),
            Err(_) => {
                println!("GEXO: file '{}' not found", file);
                process::exit(1);
            }
        }
    };

    let program = match load(&text, &shown_name) {
        Ok(p) => p,
        Err(e) => fail(&e, format),
    };

    if let Some(out) = native_out {
        if let Err(e) = build_native(&program, &out) {
            println!("GEXO: {}", e);
            process::exit(1);
        }
        return;
    }

    let mode = std::env::var("GVM_MODE").unwrap_or_default();
    if !matches!(mode.as_str(), "checked" | "fast" | "interp") {
        #[cfg(feature = "native")]
        let why = run_jit(&program, format);
        #[cfg(not(feature = "native"))]
        let why = "this GVM was built without the JIT (cargo feature `native`)";
        if mode == "jit" {
            fail(&format!("GVM_MODE=jit, but the program cannot be compiled: {}", why), format);
        }
    }

    // Buffered output: line by line in a terminal, in big blocks otherwise.
    let stdout = io::stdout();
    let mut out: Box<dyn Write> = if stdout.is_terminal() {
        Box::new(io::LineWriter::new(stdout.lock()))
    } else {
        Box::new(io::BufWriter::with_capacity(64 * 1024, stdout.lock()))
    };

    let result = run(&program, &mode, &mut *out);
    let _ = out.flush();
    drop(out);
    if std::env::var_os("GVM_GC_STATS").is_some() {
        let stats = gvm::heap::last_stats();
        eprintln!("gc: {} collections, peak {} bytes", stats.collections, stats.peak_bytes);
    }
    if let Err(e) = result {
        report(&program, &e, format);
    }
}
