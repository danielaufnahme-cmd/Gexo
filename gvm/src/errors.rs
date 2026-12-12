//! Runtime errors: where they happened, and how to explain them.
//!
//! Every engine reports an error as a [`RunError`]: the message and the
//! running functions with the instruction each one is at, innermost first.
//! [`describe`] turns that into a [`RuntimeErrorInfo`] with the place in the
//! source (from the bytecode's line table), a label for the underline, a
//! help line and the calls that led there. The `gvm` program prints it as
//! one plain line (`Runtime error: division by zero at prog.gx:7:17`) or,
//! for `gexo run`, as one JSON line that `gexo` renders with the source.

use std::fmt;

use crate::{Instr, Program};

pub const DIV_ZERO: &str = "division by zero";
pub const OVERFLOW: &str = "integer overflow";
pub const CALL_DEPTH: &str = "maximum call depth exceeded";
pub const INVALID_CHAR: &str = "invalid character code";

/// At most this many "called from" lines (after folding repeats).
pub const MAX_STACK: usize = 10;

/// Where an instruction comes from in the source (an entry of the
/// bytecode's line table).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Site {
    pub line: u32,
    pub col: u32,
    pub len: u32,
    /// The divisor of a division: line, column, length and its name (empty
    /// if it is not a plain variable).
    pub zero: Option<(u32, u32, u32, String)>,
    /// The calls this code was inlined through by the optimizer, innermost
    /// first: (calling function, line, column, length of the call, the
    /// imported module's file the call is in, if not the main file).
    pub inlined: Vec<(String, u32, u32, u32, Option<String>)>,
    /// The imported module's file this code comes from (`None`: the main
    /// file, the bytecode's `"source"`).
    pub file: Option<String>,
}

/// An error while running, as an engine reports it.
#[derive(Clone, Debug, PartialEq)]
pub struct RunError {
    pub message: String,
    /// The running functions, innermost first: (function index, index of
    /// the instruction it is at). Empty if unknown.
    pub frames: Vec<(u32, u32)>,
}

impl From<String> for RunError {
    fn from(message: String) -> Self {
        RunError { message, frames: Vec::new() }
    }
}

impl fmt::Display for RunError {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str(&self.message)
    }
}

/// One "called from" line: the call in `function` at `line:col` (`len`
/// characters long) that is waiting for the error's function, `repeat`
/// times in a row (recursion).
#[derive(Clone, Debug, PartialEq)]
pub struct StackFrame {
    pub function: String,
    /// The file the call is in, if not the one the error is in.
    pub file: Option<String>,
    pub line: u32,
    pub col: u32,
    pub len: u32,
    pub repeat: u32,
}

/// A runtime error ready to show: what, where, and how to fix it.
#[derive(Clone, Debug, PartialEq)]
pub struct RuntimeErrorInfo {
    /// For example `division by zero`.
    pub message: String,
    /// The source file named in the bytecode (`"source"`), if any.
    pub file: Option<String>,
    /// 1-based line and column of the mistake, and its length in
    /// characters. `None` when the bytecode has no line table for it.
    pub line: Option<u32>,
    pub col: Option<u32>,
    pub len: Option<u32>,
    /// A short text for under the mistake, like `this is 0`.
    pub label: Option<String>,
    /// A suggested fix.
    pub help: Option<String>,
    /// The calls that led here, innermost first (at most [`MAX_STACK`]).
    pub stack: Vec<StackFrame>,
    /// Calls left out of `stack`.
    pub more: u32,
}

impl RuntimeErrorInfo {
    /// An error with no place in the source (e.g. a file that cannot be loaded).
    pub fn without_place(message: String) -> Self {
        RuntimeErrorInfo {
            message,
            file: None,
            line: None,
            col: None,
            len: None,
            label: None,
            help: None,
            stack: Vec::new(),
            more: 0,
        }
    }

    /// `prog.gx:7:17`, or `line 7, column 17` with no file name.
    fn place(&self, line: u32, col: u32) -> String {
        match &self.file {
            Some(file) => format!("{file}:{line}:{col}"),
            None => format!("line {line}, column {col}"),
        }
    }

    /// Where it happened as text (`prog.gx:7:17`), if known.
    pub fn place_text(&self) -> Option<String> {
        Some(self.place(self.line?, self.col?))
    }

    /// One line, for when the source cannot be shown:
    /// `division by zero at prog.gx:7:17`.
    pub fn plain(&self) -> String {
        match self.place_text() {
            Some(place) => format!("{} at {}", self.message, place),
            None => self.message.clone(),
        }
    }

    /// One line of JSON (what `gvm --json-errors` writes to stderr):
    /// `{"error": .., "file": .., "line": .., "col": .., "len": .., "label": ..,
    /// "help": .., "stack": [{"function": .., "line": .., "col": .., "len": ..,
    /// "repeat": ..}], "more": ..}`.
    pub fn to_json(&self) -> String {
        let stack: Vec<serde_json::Value> = self
            .stack
            .iter()
            .map(|f| {
                let mut frame = serde_json::json!({
                    "function": f.function, "line": f.line, "col": f.col, "len": f.len, "repeat": f.repeat,
                });
                if let Some(file) = &f.file {
                    frame["file"] = serde_json::json!(file);
                }
                frame
            })
            .collect();
        serde_json::json!({
            "error": self.message,
            "file": self.file,
            "line": self.line,
            "col": self.col,
            "len": self.len,
            "label": self.label,
            "help": self.help,
            "stack": stack,
            "more": self.more,
        })
        .to_string()
    }
}

/// How a function is named in "called from" lines.
fn shown_name(name: &str) -> String {
    if name == "<main>" {
        "main".into()
    } else {
        name.into()
    }
}

/// Turns an engine's error into what the user sees.
pub fn describe(program: &Program, error: &RunError) -> RuntimeErrorInfo {
    let mut info = RuntimeErrorInfo::without_place(error.message.clone());
    info.file = program.source.clone();
    let Some(&(function, ip)) = error.frames.first() else {
        return info;
    };
    let Some(f) = program.functions.get(function as usize) else {
        return info;
    };
    let Some(site) = f.site(ip as usize) else {
        return info;
    };
    let instr = f.code.get(ip as usize).copied();
    (info.line, info.col, info.len) = (Some(site.line), Some(site.col), Some(site.len));
    // Code from an imported module: the error is in that module's file.
    let main_file = program.source.clone();
    if site.file.is_some() {
        info.file = site.file.clone();
    }

    match error.message.as_str() {
        DIV_ZERO => {
            let float = matches!(
                instr,
                Some(Instr::DivFloat { .. } | Instr::ModFloat { .. } | Instr::DivFloatK { .. } | Instr::RDivFloatK { .. })
            );
            let modulo = matches!(instr, Some(Instr::ModInt { .. } | Instr::ModIntK { .. } | Instr::ModFloat { .. }));
            let doing = if modulo { "using `%`" } else { "dividing" };
            let zero = if float { "0.0" } else { "0" };
            if let Some((line, col, len, name)) = &site.zero {
                (info.line, info.col, info.len) = (Some(*line), Some(*col), Some(*len));
                info.label = Some(format!("this is {zero}"));
                info.help = Some(if name.is_empty() {
                    format!("check that this is not {zero} before {doing}")
                } else {
                    format!("check that `{name}` is not {zero} before {doing}")
                });
            } else {
                info.label = Some("this divides by 0".into());
            }
        }
        OVERFLOW => {
            info.label = Some(if matches!(instr, Some(Instr::Fail { .. })) {
                "this number does not fit in an int".into()
            } else {
                "the result does not fit in an int".into()
            });
            info.help = Some("an int holds up to 9223372036854775807; use a float for bigger numbers".into());
        }
        INVALID_CHAR => {
            info.label = Some("this is not the code of a character".into());
            info.help = Some(
                "`char(n)` needs a Unicode code point: 0 to 1114111, but not 55296 to 57343".into(),
            );
        }
        CALL_DEPTH => {
            info.label = Some("this call is one too many".into());
            if let Some(Instr::Call { function: callee, .. }) = instr {
                let name = shown_name(&program.functions[callee as usize].name);
                info.help = Some(format!("a function keeps calling itself; check the stop condition of `{name}`"));
            }
        }
        message if message.starts_with("index ") && message.contains(" is out of bounds for length ") => {
            let len: i64 = message.rsplit(' ').next().and_then(|n| n.parse().ok()).unwrap_or(0);
            info.label = Some("this index is out of bounds".into());
            info.help = Some(match len {
                0 => "the array is empty; check `len(...) > 0` before reading or writing an element".into(),
                1 => "the array has 1 element: the only valid index is 0".into(),
                _ => format!("the array has {len} elements: valid indexes are 0 to {}", len - 1),
            });
        }
        crate::heap::POP_EMPTY => {
            info.label = Some("this array is empty".into());
            info.help = Some("check that `len(...) > 0` before calling `pop()`".into());
        }
        message if message.starts_with("negative array size") => {
            info.label = Some("this size is negative".into());
            info.help = Some("the size in `new T[size]` must be 0 or more".into());
        }
        message if message.starts_with("array size ") => {
            info.label = Some("this array is too big".into());
        }
        gexo_rt::NULL_OBJECT => {
            info.label = Some("this object is null".into());
            info.help = Some("set it to an object first (`new ...`), or check `!= null` before using it".into());
        }
        // Python imports (ffi_py.rs, runtime pyffi.rs).
        message if message.starts_with("Python error: ") => {
            info.label = Some("Python raised an exception here".into());
        }
        message if message.starts_with("Python is not available") => {
            info.label = Some("Python is needed here".into());
            info.help = Some(
                "Gexo loads the Python that built the program; set GEXO_PYTHON_LIB to the path of a libpython to use another one".into(),
            );
        }
        message if message.starts_with("Python imports are not available") => {
            info.label = Some("a Python module is used here".into());
        }
        message if crate::ffi_c::error_help(message).is_some() => {
            let (label, help) = crate::ffi_c::error_help(message).unwrap();
            info.label = Some(label.into());
            info.help = help;
        }
        _ => {}
    }

    // The calls below: first the ones the optimizer inlined, then the real
    // frames (each with the calls inlined around its call site).
    let mut calls: Vec<(String, u32, u32, u32, Option<String>)> = site.inlined.clone();
    for &(caller, call_ip) in &error.frames[1..] {
        let Some(g) = program.functions.get(caller as usize) else { continue };
        let Some(call) = g.site(call_ip as usize) else { continue };
        calls.push((shown_name(&g.name), call.line, call.col, call.len, call.file.clone()));
        calls.extend(call.inlined.iter().cloned());
    }
    for (name, line, col, len, file) in calls {
        let name = shown_name(&name);
        // Each call's file: named when it is not the file of the error.
        let file = file.or_else(|| main_file.clone());
        let file = if file == info.file { None } else { file };
        let full = info.stack.len() == MAX_STACK;
        match info.stack.last_mut() {
            Some(last) if last.function == name && (last.line, last.col) == (line, col) && last.file == file => {
                last.repeat += 1
            }
            _ if full => info.more += 1,
            _ => info.stack.push(StackFrame { function: name, file, line, col, len, repeat: 1 }),
        }
    }
    info
}

/// For native executables, which cannot read line tables: the place of
/// every instruction as text, two per site id (`2 * id`: for most errors,
/// `2 * id + 1`: for division by zero, which points at the divisor), in
/// the layout `gx_rt_sites` reads.
pub fn site_table(program: &Program) -> Vec<u8> {
    let mut texts: Vec<String> = Vec::new();
    for (f, function) in program.functions.iter().enumerate() {
        for ip in 0..function.code.len() {
            if function.site(ip).is_none() {
                texts.push(String::new());
                texts.push(String::new());
                continue;
            }
            for message in [OVERFLOW, DIV_ZERO] {
                let error = RunError { message: message.into(), frames: vec![(f as u32, ip as u32)] };
                texts.push(describe(program, &error).place_text().unwrap_or_default());
            }
        }
    }
    let mut table = Vec::new();
    table.extend_from_slice(&(texts.len() as u32).to_ne_bytes());
    let mut offset = 0u32;
    table.extend_from_slice(&offset.to_ne_bytes());
    for text in &texts {
        offset += text.len() as u32;
        table.extend_from_slice(&offset.to_ne_bytes());
    }
    for text in &texts {
        table.extend_from_slice(text.as_bytes());
    }
    table
}
