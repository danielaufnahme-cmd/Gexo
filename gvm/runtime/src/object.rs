//! Objects for compiled code.
//!
//! An object is a `GxArr` (array.rs) of kind `ARR_OBJ`: one 8-byte slot per
//! field in `data`, and `class` pointing at its class, laid out as bytes
//! (see `CLASS_KINDS_OFFSET` in lib.rs). The class says what each slot
//! holds: an int, the bits of a float, a bool, a `*mut GxStr` (the object
//! owns one reference) or a `*mut GxArr` (another object, an array or
//! `null`). Objects live in the same list as arrays and are collected the
//! same way (array.rs marks their reference fields and drops their
//! strings).
//!
//! Compiled code reads and writes fields itself: it compares the object's
//! `class` with the class it expects (one load and one compare, which also
//! catches `null` and arrays, whose `class` is null) and then loads or
//! stores `data[field]`. Only `new` and the errors call in here.
//!
//! `null` is `gx_null_obj`, a static empty `GxArr` of kind `ARR_NULL`. It
//! is never freed and never written: it is always marked, its length is 0
//! and every array operation refuses its kind.

use super::array::{alloc, maybe_collect, print_char, print_cut, print_ref, Printing, EMPTY_STR};
use super::*;

/// The one `null` value.
#[repr(transparent)]
pub struct NullObj(GxArr);
// SAFETY: never written (see the module docs).
unsafe impl Sync for NullObj {}

#[no_mangle]
#[allow(non_upper_case_globals)]
pub static gx_null_obj: NullObj = NullObj(GxArr {
    kind: ARR_NULL as i64,
    len: 0,
    cap: 0,
    data: core::ptr::null_mut(),
    next: core::ptr::null_mut(),
    mark: 1,
    class: core::ptr::null(),
});

pub(crate) fn null_obj() -> *mut GxArr {
    &gx_null_obj as *const NullObj as *mut GxArr
}

unsafe fn read_u32(p: *const u8) -> usize {
    core::ptr::read_unaligned(p as *const u32) as usize
}

/// The number of fields of a class.
pub(crate) unsafe fn class_fields(class: *const u8) -> usize {
    read_u32(class)
}

/// `new C`: an object of `class` with every field at its zero value (0,
/// 0.0, false, "", null). The constructor (compiled code) sets the rest.
#[no_mangle]
pub unsafe extern "C" fn gx_obj_new(class: *const u8) -> *mut GxArr {
    maybe_collect();
    let n = class_fields(class) as i64;
    let a = alloc(ARR_OBJ, n, n);
    (*a).class = class;
    let kinds = class.add(CLASS_KINDS_OFFSET);
    for i in 0..n as usize {
        *(*a).data.add(i) = match *kinds.add(i) & !CLASS_CHAR {
            ARR_STR => &EMPTY_STR as *const _ as u64,
            ARR_ARR => null_obj() as u64,
            _ => 0,
        };
    }
    a
}

/// A field read or write, or a method call, on something that is not an
/// object of the expected class: `null` (the usual case: "null object"),
/// or, in hand-written bytecode only, an array or another class.
#[no_mangle]
pub unsafe extern "C" fn gx_obj_error(o: *const GxArr, op: i32, site: u32, depth: i64) -> ! {
    if o.is_null() || (*o).kind == ARR_NULL as i64 {
        error_at(NULL_OBJECT.as_bytes(), site, depth);
    }
    let mut b = StackBuf::new();
    let _ = write!(b, "object type mismatch in {}", object_op_name(op));
    error_at(b.bytes(), site, depth)
}

/// The name a class prints with: the part after the last `.` (a class of a
/// module is `lib.shapes.Circle` in the bytecode, `Circle` when printed).
unsafe fn class_name<'a>(class: *const u8) -> &'a [u8] {
    let n = class_fields(class);
    let len = read_u32(class.add(4));
    let name = core::slice::from_raw_parts(class.add(CLASS_KINDS_OFFSET + n), len);
    match name.iter().rposition(|&c| c == b'.') {
        Some(dot) => &name[dot + 1..],
        None => name,
    }
}

/// Prints an object like `Point{x: 1, y: 2}`: strings in double quotes,
/// chars in single quotes, objects and arrays inside it the same way. An
/// object inside itself prints as `Point{...}`.
pub(crate) unsafe fn print_object(a: *const GxArr, outer: *const Printing) {
    let class = (*a).class;
    emit(class_name(class));
    if print_cut(a, outer) {
        emit(b"{...}");
        return;
    }
    let depth = if outer.is_null() { 0 } else { (*outer).depth + 1 };
    let here = Printing { array: a, outer, depth };
    let n = class_fields(class);
    let kinds = class.add(CLASS_KINDS_OFFSET);
    let mut name = class.add(CLASS_KINDS_OFFSET + n + read_u32(class.add(4)));
    emit(b"{");
    for i in 0..n {
        if i > 0 {
            emit(b", ");
        }
        let len = read_u32(name);
        emit(core::slice::from_raw_parts(name.add(4), len));
        name = name.add(4 + len);
        emit(b": ");
        let v = *(*a).data.add(i);
        let kind = *kinds.add(i);
        let chars = kind & CLASS_CHAR != 0;
        match kind & !CLASS_CHAR {
            ARR_INT if chars => print_char(v),
            ARR_INT => {
                let mut b = StackBuf::new();
                let _ = write!(b, "{}", v as i64);
                emit(b.bytes());
            }
            ARR_FLOAT => {
                let mut b = StackBuf::new();
                format_float(f64::from_bits(v), &mut b);
                emit(b.bytes());
            }
            ARR_BOOL => emit(if v != 0 { b"true" } else { b"false" }),
            ARR_STR => {
                emit(b"\"");
                emit(str_bytes(v as *const GxStr));
                emit(b"\"");
            }
            _ => print_ref(v as *const GxArr, &here, chars),
        }
    }
    emit(b"}");
}
