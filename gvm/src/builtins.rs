//! The standard library's builtins: functions the GVM provides, declared in
//! `std/*.gx` with `builtin` and called with the instruction
//! `BUILTIN [name, first, argc, d]` (arguments in registers `first ..`,
//! result into `d`, `null` for none).
//!
//! [`BUILTINS`] is the table every engine uses: the names, the argument and
//! result types (checked by `verify.rs`) and the runtime function compiled
//! code calls (`gx_b_...` in `runtime/src/ffi/stdlib.rs`). [`call`] runs one
//! for the interpreters. The string work is shared with compiled code
//! (`gexo_rt::text`), so all engines give the same results and messages.

use std::io::Write;

use gexo_rt::text::{self, Sink};

/// A type of an argument or result.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Ty {
    Int,
    Float,
    Bool,
    Str,
    Void,
}

pub struct Builtin {
    /// As in the bytecode: `strings.upper`.
    pub name: &'static str,
    pub params: &'static [Ty],
    pub result: Ty,
    /// The runtime function compiled code calls.
    pub symbol: &'static str,
}

use Ty::{Bool, Float, Int, Str, Void};

macro_rules! table {
    ($( $name:literal, $symbol:literal, [$($p:ident),*] -> $r:ident; )*) => {
        pub static BUILTINS: &[Builtin] = &[
            $( Builtin { name: $name, params: &[$($p),*], result: $r, symbol: $symbol }, )*
        ];
    };
}

table! {
    "math.pow", "gx_b_math_pow", [Int, Int] -> Int;
    "math.fpow", "gx_b_math_fpow", [Float, Float] -> Float;
    "math.sqrt", "gx_b_math_sqrt", [Float] -> Float;
    "math.floor", "gx_b_math_floor", [Float] -> Float;
    "math.ceil", "gx_b_math_ceil", [Float] -> Float;
    "math.round", "gx_b_math_round", [Float] -> Float;
    "math.sin", "gx_b_math_sin", [Float] -> Float;
    "math.cos", "gx_b_math_cos", [Float] -> Float;
    "math.tan", "gx_b_math_tan", [Float] -> Float;
    "math.log", "gx_b_math_log", [Float] -> Float;
    "math.exp", "gx_b_math_exp", [Float] -> Float;
    "math.to_int", "gx_b_math_to_int", [Float] -> Int;
    "math.to_float", "gx_b_math_to_float", [Int] -> Float;
    "strings.len", "gx_b_strings_len", [Str] -> Int;
    "strings.upper", "gx_b_strings_upper", [Str] -> Str;
    "strings.lower", "gx_b_strings_lower", [Str] -> Str;
    "strings.trim", "gx_b_strings_trim", [Str] -> Str;
    "strings.index_of", "gx_b_strings_index_of", [Str, Str] -> Int;
    "strings.starts_with", "gx_b_strings_starts_with", [Str, Str] -> Bool;
    "strings.ends_with", "gx_b_strings_ends_with", [Str, Str] -> Bool;
    "strings.substring", "gx_b_strings_substring", [Str, Int, Int] -> Str;
    "strings.replace", "gx_b_strings_replace", [Str, Str, Str] -> Str;
    "strings.to_int", "gx_b_strings_to_int", [Str] -> Int;
    "strings.to_float", "gx_b_strings_to_float", [Str] -> Float;
    "strings.from_int", "gx_b_strings_from_int", [Int] -> Str;
    "strings.from_float", "gx_b_strings_from_float", [Float] -> Str;
    "files.read", "gx_b_files_read", [Str] -> Str;
    "files.write", "gx_b_files_write", [Str, Str] -> Void;
    "files.append", "gx_b_files_append", [Str, Str] -> Void;
    "files.exists", "gx_b_files_exists", [Str] -> Bool;
    "io.read_line", "gx_b_io_read_line", [] -> Str;
    "io.at_end", "gx_b_io_at_end", [] -> Bool;
    "c.box", "gx_b_c_box", [] -> Int;
    "c.unbox", "gx_b_c_unbox", [Int] -> Int;
    "c.free", "gx_b_c_free", [Int] -> Void;
    "c.string_at", "gx_b_c_string_at", [Int] -> Str;
}

/// The index of a builtin in [`BUILTINS`].
pub fn find(name: &str) -> Option<u16> {
    BUILTINS
        .iter()
        .position(|b| b.name == name)
        .map(|i| i as u16)
}

/// An argument, as the interpreters hand it over.
#[derive(Clone, Copy, Debug)]
pub enum Arg<'a> {
    Int(i64),
    Float(f64),
    Bool(bool),
    Str(&'a str),
}

/// A result.
#[derive(Debug)]
pub enum Ret {
    Int(i64),
    Float(f64),
    Bool(bool),
    Str(String),
    Void,
}

struct Text(String);

impl Sink for Text {
    fn push(&mut self, bytes: &[u8]) {
        // Only ever valid UTF-8 pieces (from `&str`s and number formatting).
        self.0
            .push_str(std::str::from_utf8(bytes).unwrap_or("\u{fffd}"));
    }
}

fn message(f: impl FnOnce(&mut Text)) -> String {
    let mut t = Text(String::new());
    f(&mut t);
    t.0
}

thread_local! {
    /// `io.at_end()`: the last `io.read_line()` found no more input.
    static AT_END: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}

/// Forgets the input state (at the start of every run).
pub fn reset() {
    AT_END.with(|c| c.set(false));
}

/// Runs builtin `id` with arguments of the types its table entry says
/// (the callers check them). `out` is flushed before reading input.
pub fn call(id: u16, args: &[Arg], out: &mut dyn Write) -> Result<Ret, String> {
    let b = &BUILTINS[id as usize];
    let int = |i: usize| match args[i] {
        Arg::Int(x) => x,
        _ => 0,
    };
    let float = |i: usize| match args[i] {
        Arg::Float(x) => x,
        _ => 0.0,
    };
    let s = |i: usize| match args[i] {
        Arg::Str(x) => x,
        _ => "",
    };
    let _ = &out;
    Ok(match b.name {
        "math.pow" => Ret::Int(text::int_pow(int(0), int(1)).map_err(String::from)?),
        "math.fpow" => Ret::Float(float(0).powf(float(1))),
        "math.sqrt" => Ret::Float(float(0).sqrt()),
        "math.floor" => Ret::Float(float(0).floor()),
        "math.ceil" => Ret::Float(float(0).ceil()),
        "math.round" => Ret::Float(float(0).round()),
        "math.sin" => Ret::Float(float(0).sin()),
        "math.cos" => Ret::Float(float(0).cos()),
        "math.tan" => Ret::Float(float(0).tan()),
        "math.log" => Ret::Float(float(0).ln()),
        "math.exp" => Ret::Float(float(0).exp()),
        "math.to_int" => match text::float_to_int(float(0)) {
            Some(v) => Ret::Int(v),
            None => return Err(message(|m| text::float_to_int_error(float(0), m))),
        },
        "math.to_float" => Ret::Float(int(0) as f64),

        "strings.len" => Ret::Int(text::len(s(0))),
        "strings.upper" => Ret::Str(message(|m| text::upper(s(0), m))),
        "strings.lower" => Ret::Str(message(|m| text::lower(s(0), m))),
        "strings.trim" => Ret::Str(text::trim(s(0)).to_string()),
        "strings.index_of" => Ret::Int(text::index_of(s(0), s(1))),
        "strings.starts_with" => Ret::Bool(s(0).starts_with(s(1))),
        "strings.ends_with" => Ret::Bool(s(0).ends_with(s(1))),
        "strings.substring" => match text::substring(s(0), int(1), int(2)) {
            Some(part) => Ret::Str(part.to_string()),
            None => return Err(message(|m| text::substring_error(s(0), int(1), int(2), m))),
        },
        "strings.replace" => {
            let mut t = Text(String::with_capacity(s(0).len()));
            if !text::replace(s(0), s(1), s(2), &mut t) {
                return Err(text::REPLACE_EMPTY.into());
            }
            Ret::Str(t.0)
        }
        "strings.to_int" => match text::parse_int(s(0)) {
            Some(v) => Ret::Int(v),
            None => return Err(message(|m| text::parse_error(s(0), "an int", m))),
        },
        "strings.to_float" => match text::parse_float(s(0)) {
            Some(v) => Ret::Float(v),
            None => return Err(message(|m| text::parse_error(s(0), "a float", m))),
        },
        "strings.from_int" => Ret::Str(message(|m| text::write_int(int(0), m))),
        "strings.from_float" => Ret::Str(message(|m| text::write_float(float(0), m))),

        "files.read" => Ret::Str(files::read(s(0))?),
        "files.write" => {
            files::put(s(0), s(1), false)?;
            Ret::Void
        }
        "files.append" => {
            files::put(s(0), s(1), true)?;
            Ret::Void
        }
        "files.exists" => Ret::Bool(files::exists(s(0))?),
        "io.read_line" => {
            let _ = out.flush();
            Ret::Str(files::read_line()?)
        }
        "io.at_end" => Ret::Bool(AT_END.with(|c| c.get())),
        "c.box" | "c.unbox" | "c.free" | "c.string_at" => crate::ffi_c::builtin(b.name, args)?,
        other => return Err(format!("Unknown builtin '{other}'")),
    })
}

/// Files and input. Not in the playground (WebAssembly): there every one
/// is a clean runtime error.
#[cfg(not(target_arch = "wasm32"))]
mod files {
    use super::*;
    use std::io::BufRead;

    fn failure(verb: &str, path: &str, error: &std::io::Error) -> String {
        message(|m| {
            text::file_error_start(verb, path, m);
            match error.raw_os_error() {
                // The same C errno numbers compiled code reports.
                Some(code) if cfg!(unix) => text::os_error_text(code, m),
                _ => {
                    let code = match error.kind() {
                        std::io::ErrorKind::NotFound => 2,
                        std::io::ErrorKind::PermissionDenied => 13,
                        _ => error.raw_os_error().unwrap_or(0),
                    };
                    text::os_error_text(code, m)
                }
            }
        })
    }

    pub fn read(path: &str) -> Result<String, String> {
        if path.contains('\0') {
            return Err(failure("read", path, &std::io::Error::from_raw_os_error(2)));
        }
        let bytes = std::fs::read(path).map_err(|e| failure("read", path, &e))?;
        String::from_utf8(bytes).map_err(|_| {
            message(|m| {
                text::file_error_start("read", path, m);
                m.push_str(text::NOT_UTF8);
            })
        })
    }

    pub fn put(path: &str, data: &str, append: bool) -> Result<(), String> {
        let verb = if append { "append to" } else { "write to" };
        if path.contains('\0') {
            return Err(failure(verb, path, &std::io::Error::from_raw_os_error(2)));
        }
        let mut options = std::fs::OpenOptions::new();
        if append {
            options.append(true).create(true);
        } else {
            options.write(true).create(true).truncate(true);
        }
        let mut file = options.open(path).map_err(|e| failure(verb, path, &e))?;
        file.write_all(data.as_bytes())
            .map_err(|e| failure(verb, path, &e))
    }

    pub fn exists(path: &str) -> Result<bool, String> {
        Ok(!path.contains('\0') && std::path::Path::new(path).exists())
    }

    pub fn read_line() -> Result<String, String> {
        let mut buf = Vec::new();
        let n = std::io::stdin()
            .lock()
            .read_until(b'\n', &mut buf)
            .unwrap_or(0);
        AT_END.with(|c| c.set(n == 0));
        if buf.last() == Some(&b'\n') {
            buf.pop();
        }
        if buf.last() == Some(&b'\r') {
            buf.pop();
        }
        String::from_utf8(buf).map_err(|_| text::INPUT_NOT_UTF8.to_string())
    }
}

#[cfg(target_arch = "wasm32")]
mod files {
    use super::text;

    pub fn read(_: &str) -> Result<String, String> {
        Err(text::NO_FILES.into())
    }
    pub fn put(_: &str, _: &str, _: bool) -> Result<(), String> {
        Err(text::NO_FILES.into())
    }
    pub fn exists(_: &str) -> Result<bool, String> {
        Err(text::NO_FILES.into())
    }
    pub fn read_line() -> Result<String, String> {
        Err(text::NO_INPUT.into())
    }
}
