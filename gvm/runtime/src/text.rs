//! The standard library's string work (`strings.upper`, `strings.substring`,
//! number parsing, ...) and the texts of its error messages, written once
//! for every engine: the GVM's interpreters call it with Rust `String`s, and
//! compiled code (through `stdlib.rs`) with `GxStr`s. So all engines give
//! the same results and the same messages. Uses only `core`.
//!
//! Positions and lengths count characters (Unicode code points), not bytes.

use core::fmt::Write as _;

/// Where a function writes its text (a `String` in the GVM, a growing
/// `GxStr` in compiled code).
pub trait Sink {
    fn push(&mut self, bytes: &[u8]);

    fn push_str(&mut self, s: &str) {
        self.push(s.as_bytes());
    }
}

/// `core::fmt` into a `Sink`.
struct Fmt<'a, S: Sink + ?Sized>(&'a mut S);

impl<S: Sink + ?Sized> core::fmt::Write for Fmt<'_, S> {
    fn write_str(&mut self, s: &str) -> core::fmt::Result {
        self.0.push(s.as_bytes());
        Ok(())
    }
}

/// Number of characters.
pub fn len(s: &str) -> i64 {
    s.chars().count() as i64
}

pub fn upper<S: Sink + ?Sized>(s: &str, out: &mut S) {
    let mut buf = [0u8; 4];
    for c in s.chars() {
        for u in c.to_uppercase() {
            out.push(u.encode_utf8(&mut buf).as_bytes());
        }
    }
}

pub fn lower<S: Sink + ?Sized>(s: &str, out: &mut S) {
    let mut buf = [0u8; 4];
    for c in s.chars() {
        for l in c.to_lowercase() {
            out.push(l.encode_utf8(&mut buf).as_bytes());
        }
    }
}

pub fn trim(s: &str) -> &str {
    s.trim()
}

/// Character position of the first `part` in `s`, or -1.
pub fn index_of(s: &str, part: &str) -> i64 {
    match s.find(part) {
        Some(byte) => s[..byte].chars().count() as i64,
        None => -1,
    }
}

/// Byte offset of character `index` (`index` <= number of characters).
fn byte_at(s: &str, index: i64) -> Option<usize> {
    if index < 0 {
        return None;
    }
    let mut count = 0i64;
    for (byte, _) in s.char_indices() {
        if count == index {
            return Some(byte);
        }
        count += 1;
    }
    (count == index).then_some(s.len())
}

/// Characters `start .. end`, or `None` if not `0 <= start <= end <= len`.
pub fn substring(s: &str, start: i64, end: i64) -> Option<&str> {
    if start > end {
        return None;
    }
    let a = byte_at(s, start)?;
    let b = byte_at(s, end)?;
    Some(&s[a..b])
}

pub fn substring_error<S: Sink + ?Sized>(s: &str, start: i64, end: i64, out: &mut S) {
    let _ = write!(
        Fmt(out),
        "substring({start}, {end}) is out of range for a string of length {}",
        len(s)
    );
}

/// Every `old` replaced by `new`; `false` (and nothing written) if `old` is empty.
#[must_use]
pub fn replace<S: Sink + ?Sized>(s: &str, old: &str, new: &str, out: &mut S) -> bool {
    if old.is_empty() {
        return false;
    }
    let mut rest = s;
    while let Some(i) = rest.find(old) {
        out.push_str(&rest[..i]);
        out.push_str(new);
        rest = &rest[i + old.len()..];
    }
    out.push_str(rest);
    true
}

pub const REPLACE_EMPTY: &str = "strings.replace needs a text to look for, not \"\"";

/// A user's text in a message, shortened if long.
fn quoted<S: Sink + ?Sized>(s: &str, out: &mut S) {
    out.push(b"\"");
    let mut chars = s.chars();
    let shown: usize = chars.by_ref().take(40).map(char::len_utf8).sum();
    out.push_str(&s[..shown]);
    if chars.next().is_some() {
        out.push(b"...");
    }
    out.push(b"\"");
}

/// `strings.to_int`: an optional sign and digits, spaces around allowed.
pub fn parse_int(s: &str) -> Option<i64> {
    s.trim().parse::<i64>().ok()
}

/// `strings.to_float`: a decimal number (also `1e5`, `inf`, `nan`), spaces
/// around allowed.
pub fn parse_float(s: &str) -> Option<f64> {
    let t = s.trim();
    // Rust also reads "infinity"; keep to what `print` writes and plain numbers.
    if t.is_empty() {
        return None;
    }
    t.parse::<f64>().ok()
}

pub fn parse_error<S: Sink + ?Sized>(s: &str, what: &str, out: &mut S) {
    out.push_str("cannot turn ");
    quoted(s, out);
    out.push_str(" into ");
    out.push_str(what);
}

pub fn write_int<S: Sink + ?Sized>(x: i64, out: &mut S) {
    let _ = write!(Fmt(out), "{x}");
}

pub fn write_float<S: Sink + ?Sized>(x: f64, out: &mut S) {
    let mut b = crate::StackBuf::new();
    crate::format_float(x, &mut b);
    out.push(b.bytes());
}

/// `math.pow` for ints. `Err(message)`.
pub fn int_pow(base: i64, exponent: i64) -> Result<i64, &'static str> {
    if exponent < 0 {
        return Err("math.pow needs an exponent of 0 or more");
    }
    let mut result: i64 = 1;
    let mut b = base;
    let mut e = exponent;
    // Square-and-multiply; the overflow check must not fire for a square
    // that is never used.
    while e > 0 {
        if e & 1 == 1 {
            result = result.checked_mul(b).ok_or("integer overflow")?;
        }
        e >>= 1;
        if e > 0 {
            b = b.checked_mul(b).ok_or("integer overflow")?;
        }
    }
    Ok(result)
}

/// `math.to_int`: the whole part of `x`, if it fits.
pub fn float_to_int(x: f64) -> Option<i64> {
    if x.is_nan() || !(-9223372036854775808.0..9223372036854775808.0).contains(&x) {
        return None;
    }
    Some(x as i64)
}

pub fn float_to_int_error<S: Sink + ?Sized>(x: f64, out: &mut S) {
    out.push_str("math.to_int: ");
    write_float(x, out);
    out.push_str(" does not fit in an int");
}

// ------------------------------------------------------------------ files

pub const NO_FILES: &str = "files are not available in the playground";
pub const NO_INPUT: &str = "reading input is not available in the playground";
pub const NOT_UTF8: &str = "it is not UTF-8 text";
pub const INPUT_NOT_UTF8: &str = "the input is not UTF-8 text";

/// What went wrong, from a C `errno` value (the same numbers on Linux,
/// macOS and Windows for these).
pub fn os_error_text<S: Sink + ?Sized>(errno: i32, out: &mut S) {
    let text = match errno {
        2 => "file not found",
        1 | 13 => "permission denied",
        20 => "a part of the path is not a folder",
        21 => "it is a folder",
        28 => "no space left",
        30 => "the file system is read-only",
        36 => "the path is too long",
        _ => {
            let _ = write!(Fmt(out), "system error {errno}");
            return;
        }
    };
    out.push_str(text);
}

/// `cannot read "x.txt": ` (then the reason). `verb`: "read", "write to",
/// "append to".
pub fn file_error_start<S: Sink + ?Sized>(verb: &str, path: &str, out: &mut S) {
    out.push_str("cannot ");
    out.push_str(verb);
    out.push(b" ");
    quoted(path, out);
    out.push(b": ");
}
