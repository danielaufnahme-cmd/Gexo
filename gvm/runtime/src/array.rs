//! Arrays for compiled code, and their garbage collector (mark and sweep).
//!
//! An array is a `GxArr` header from `malloc` with its slots in a second
//! block (`data`), so `push` can grow the slots while the header, which
//! registers point at, never moves. Every slot is 8 bytes: an int, the bits
//! of a float, a bool (0 or 1), a `*mut GxStr` (the array owns one
//! reference) or a `*mut GxArr`.
//!
//! Compiled code reads `kind`, `len` and `data` itself (offsets below) for
//! `xs[i]` and `xs[i] = v`; everything that allocates calls in here.
//!
//! Garbage collection. Every array is in one list (`next`). A collection
//! marks what the roots reach and frees the rest. It only ever starts at
//! the beginning of an allocating call (`gx_arr_new`, `gx_arr_lit`,
//! `gx_arr_push`), never in the middle of one. The roots are:
//!
//! * the shadow stack: each compiled function that holds arrays has a frame
//!   on its machine stack, `[prev, count, slot 0, slot 1, ...]`, linked
//!   from `gx_shadow_top`. The translator stores every array a register
//!   gets into that register's slot ("write-through"), so at any call the
//!   slots hold every array the function can still use (and maybe a few it
//!   no longer needs, which just live a little longer). The frame is pushed
//!   on entry and popped on return.
//! * the globals' array slots in `gx_globals` (`gx_arr_globals`).
//!
//! Nothing is moved, so no register has to be updated after a collection.
//! Objects (object.rs) are `GxArr`s too, of kind `ARR_OBJ`: the same list,
//! roots and collections. Marking follows arrays of arrays and objects'
//! reference fields with an explicit work list, and the mark bit stops at
//! anything seen before, so cycles (a list whose last node points back at
//! the first) and very long chains are fine.

use super::object::{null_obj, print_object};
use super::*;

#[repr(C)]
pub struct GxArr {
    /// `ARR_INT` ... `ARR_ARR`, `ARR_OBJ` for an object, `ARR_NULL`.
    pub kind: i64,
    pub len: i64,
    /// Slots allocated in `data`.
    pub cap: i64,
    pub data: *mut u64,
    pub(crate) next: *mut GxArr,
    pub(crate) mark: i64,
    /// An object's class (see `CLASS_KINDS_OFFSET`); null for an array.
    pub class: *const u8,
}

/// Offsets of the fields compiled code reads.
pub const ARR_KIND_OFFSET: i32 = 0;
pub const ARR_LEN_OFFSET: i32 = 8;
pub const ARR_DATA_OFFSET: i32 = 24;
pub const ARR_CLASS_OFFSET: i32 = 48;

/// One compiled function's roots on the shadow stack.
#[repr(C)]
pub struct ShadowFrame {
    prev: *mut ShadowFrame,
    count: i64,
    // followed by `count` slots of `*mut GxArr` (null: no array)
}

#[repr(transparent)]
pub struct ShadowTop(UnsafeCell<*mut ShadowFrame>);
// SAFETY: single-threaded (see the crate docs).
unsafe impl Sync for ShadowTop {}

/// The innermost shadow frame (null: none). Compiled code pushes and pops
/// its frames here.
#[no_mangle]
#[allow(non_upper_case_globals)]
pub static gx_shadow_top: ShadowTop = ShadowTop(UnsafeCell::new(core::ptr::null_mut()));

pub(crate) struct Heap {
    /// Every array, newest first.
    all: *mut GxArr,
    /// Bytes allocated since the last collection, and the amount that
    /// starts the next one.
    since: usize,
    threshold: usize,
    /// Bytes and arrays alive right now (as far as the heap knows).
    bytes: usize,
    arrays: usize,
    collections: u64,
    peak_bytes: usize,
    /// The globals' slots: `count` of them, `stride` bytes apart.
    globals: *const u8,
    globals_count: usize,
    globals_stride: usize,
}

/// A collection starts once this much was allocated since the last one
/// (or as much as was alive after it, if that is more).
const MIN_THRESHOLD: usize = 4 << 20;
const HEADER: usize = core::mem::size_of::<GxArr>();

static HEAP: Global<Heap> = Global(UnsafeCell::new(Heap {
    all: core::ptr::null_mut(),
    since: 0,
    threshold: MIN_THRESHOLD,
    bytes: 0,
    arrays: 0,
    collections: 0,
    peak_bytes: 0,
    globals: core::ptr::null(),
    globals_count: 0,
    globals_stride: 0,
}));

pub(crate) fn heap() -> &'static mut Heap {
    // SAFETY: single-threaded, and no caller keeps two of these alive.
    unsafe { &mut *HEAP.0.get() }
}

fn size_of_array(cap: i64) -> usize {
    HEADER + 8 * cap.max(0) as usize
}

pub(crate) fn grew(bytes: usize) {
    let h = heap();
    h.since += bytes;
    h.bytes += bytes;
    h.peak_bytes = h.peak_bytes.max(h.bytes);
}

/// Called by compiled `<main>` when it has array globals: their slots are
/// roots. `base` is the first global's array slot.
#[no_mangle]
pub unsafe extern "C" fn gx_arr_globals(base: *const u8, count: i64, stride: i64) {
    let h = heap();
    h.globals = base;
    h.globals_count = count.max(0) as usize;
    h.globals_stride = stride.max(0) as usize;
}

/// Arrays marked but whose elements are not looked at yet: an explicit
/// work list, so a very deep chain of arrays cannot overflow the stack.
struct Work {
    items: *mut *mut GxArr,
    len: usize,
    cap: usize,
}

static WORK: Global<Work> = Global(UnsafeCell::new(Work { items: core::ptr::null_mut(), len: 0, cap: 0 }));

fn work() -> &'static mut Work {
    // SAFETY: single-threaded, and no caller keeps two of these alive.
    unsafe { &mut *WORK.0.get() }
}

/// Marks `a` (null is ignored) and puts it on the work list.
unsafe fn mark(a: *mut GxArr) {
    // `gx_null_obj` is always marked, so it is never written.
    if a.is_null() || (*a).mark != 0 {
        return;
    }
    (*a).mark = 1;
    if (*a).kind != ARR_ARR as i64 && (*a).kind != ARR_OBJ as i64 {
        return;
    }
    let w = work();
    if w.len == w.cap {
        let cap = (w.cap * 2).max(64);
        let items = realloc(w.items as *mut c_void, cap * core::mem::size_of::<*mut GxArr>()) as *mut *mut GxArr;
        if items.is_null() {
            out_of_memory();
        }
        w.items = items;
        w.cap = cap;
    }
    *w.items.add(w.len) = a;
    w.len += 1;
}

/// Marks everything reachable from the arrays on the work list.
unsafe fn mark_all() {
    loop {
        let w = work();
        if w.len == 0 {
            return;
        }
        w.len -= 1;
        let a = *w.items.add(w.len);
        let kinds = if (*a).kind == ARR_OBJ as i64 { (*a).class.add(CLASS_KINDS_OFFSET) } else { core::ptr::null() };
        for i in 0..(*a).len as usize {
            // An object: only its reference fields.
            if kinds.is_null() || *kinds.add(i) & !CLASS_CHAR == ARR_ARR {
                mark(*(*a).data.add(i) as *mut GxArr);
            }
        }
    }
}

unsafe fn free_array(a: *mut GxArr) {
    if (*a).kind == ARR_PY as i64 {
        super::pyffi::release(a);
    }
    if (*a).kind == ARR_STR as i64 {
        for i in 0..(*a).len as usize {
            gx_str_decref(*(*a).data.add(i) as *mut GxStr);
        }
    }
    if (*a).kind == ARR_OBJ as i64 {
        let kinds = (*a).class.add(CLASS_KINDS_OFFSET);
        for i in 0..(*a).len as usize {
            if *kinds.add(i) & !CLASS_CHAR == ARR_STR {
                gx_str_decref(*(*a).data.add(i) as *mut GxStr);
            }
        }
    }
    free((*a).data as *mut c_void);
    free(a as *mut c_void);
}

/// Marks everything the roots reach and frees the rest.
unsafe fn collect() {
    let h = heap();
    let mut frame = *gx_shadow_top.0.get();
    while !frame.is_null() {
        let slots = (frame as *mut u8).add(16) as *const *mut GxArr;
        for i in 0..(*frame).count as usize {
            mark(*slots.add(i));
        }
        frame = (*frame).prev;
    }
    for g in 0..h.globals_count {
        mark(*(h.globals.add(g * h.globals_stride) as *const *mut GxArr));
    }
    mark_all();
    // Sweep.
    let mut link: *mut *mut GxArr = &mut h.all;
    while !(*link).is_null() {
        let a = *link;
        if (*a).mark != 0 {
            (*a).mark = 0;
            link = &mut (*a).next;
        } else {
            *link = (*a).next;
            h.bytes -= size_of_array((*a).cap);
            if (*a).kind == ARR_PY as i64 {
                h.bytes -= super::pyffi::PY_OBJECT_BYTES; // see pyffi.rs `box_py`
            }
            h.arrays -= 1;
            free_array(a);
        }
    }
    h.collections += 1;
    h.since = 0;
    h.threshold = MIN_THRESHOLD.max(h.bytes);
}

/// Collects if enough was allocated since the last collection. Only at
/// the start of an allocating call: every array in use is in a root then.
pub(crate) unsafe fn maybe_collect() {
    let h = heap();
    if h.since > h.threshold {
        collect();
    }
}

unsafe fn out_of_memory() -> ! {
    error_at(b"Out of memory", NO_SITE, 0)
}

/// A new array with `len` slots (not filled in) and room for `cap`.
pub(crate) unsafe fn alloc(kind: u8, len: i64, cap: i64) -> *mut GxArr {
    let a = malloc(HEADER) as *mut GxArr;
    let data = malloc(8 * cap.max(1) as usize) as *mut u64;
    if a.is_null() || data.is_null() {
        out_of_memory();
    }
    let h = heap();
    *a = GxArr { kind: kind as i64, len, cap, data, next: h.all, mark: 0, class: core::ptr::null() };
    h.all = a;
    h.arrays += 1;
    grew(size_of_array(cap));
    a
}

fn size_error(n: i64, site: u32, depth: i64) -> ! {
    let mut b = StackBuf::new();
    if n < 0 {
        let _ = write!(b, "negative array size {}", n);
    } else {
        let _ = write!(b, "array size {} is too big (at most {})", n, MAX_ARRAY_LEN);
    }
    error_at(b.bytes(), site, depth)
}

/// `new T[n]`: `n` slots of `kind`'s zero value (0, 0.0, false, "", a new
/// empty array whose kind is `inner`, or null if `inner` is `ARR_NULL`: an
/// array of objects).
#[no_mangle]
pub unsafe extern "C" fn gx_arr_new(kind: i64, inner: i64, n: i64, site: u32, depth: i64) -> *mut GxArr {
    if !(0..=MAX_ARRAY_LEN).contains(&n) {
        size_error(n, site, depth);
    }
    maybe_collect();
    let a = alloc(kind as u8, n, n);
    for i in 0..n as usize {
        let v = match kind as u8 {
            ARR_STR => &EMPTY_STR as *const EmptyStr as u64,
            ARR_ARR if inner as u8 == ARR_NULL => null_obj() as u64,
            ARR_ARR => alloc(inner as u8, 0, 0) as u64,
            _ => 0,
        };
        *(*a).data.add(i) = v;
    }
    a
}

/// An immortal empty string, the zero value of a `string[]` slot.
#[repr(C)]
pub(crate) struct EmptyStr {
    rc: i64,
    len: i64,
    cap: i64,
}
pub(crate) static EMPTY_STR: EmptyStr = EmptyStr { rc: IMMORTAL, len: 0, cap: 0 };

/// `[a, b, c]`: an array of `count` slots copied from `values` (an array
/// takes a reference to each string).
#[no_mangle]
pub unsafe extern "C" fn gx_arr_lit(kind: i64, count: i64, values: *const u64) -> *mut GxArr {
    maybe_collect();
    let a = alloc(kind as u8, count, count);
    for i in 0..count as usize {
        let v = *values.add(i);
        if kind as u8 == ARR_STR {
            gx_str_incref(v as *mut GxStr);
        }
        *(*a).data.add(i) = v;
    }
    a
}

/// A runtime error for an operation on an array of the wrong kind. Only
/// hand-written bytecode can get here; `verify` cannot see element kinds.
#[no_mangle]
pub extern "C" fn gx_arr_kind_error(op: i32, site: u32, depth: i64) -> ! {
    let mut b = StackBuf::new();
    let _ = write!(b, "array element type mismatch in {}", array_op_name(op));
    error_at(b.bytes(), site, depth)
}

/// `xs[i]` with `i` outside `0..len`.
#[no_mangle]
pub extern "C" fn gx_arr_index_error(i: i64, len: i64, site: u32, depth: i64) -> ! {
    let mut b = StackBuf::new();
    let _ = write!(b, "index {} is out of bounds for length {}", i, len);
    error_at(b.bytes(), site, depth)
}

/// `xs.push(v)`. Takes a new reference to a string `v`.
#[no_mangle]
pub unsafe extern "C" fn gx_arr_push(a: *mut GxArr, kind: i64, v: u64, site: u32, depth: i64) {
    if (*a).kind != kind {
        gx_arr_kind_error(6, site, depth);
    }
    let len = (*a).len;
    if len == (*a).cap {
        if len >= MAX_ARRAY_LEN {
            size_error(len + 1, site, depth);
        }
        maybe_collect();
        let cap = (2 * len).clamp(4, MAX_ARRAY_LEN);
        let data = realloc((*a).data as *mut c_void, 8 * cap as usize) as *mut u64;
        if data.is_null() {
            out_of_memory();
        }
        let h = heap();
        h.bytes -= size_of_array((*a).cap);
        grew(size_of_array(cap));
        (*a).data = data;
        (*a).cap = cap;
    }
    if kind as u8 == ARR_STR {
        gx_str_incref(v as *mut GxStr);
    }
    *(*a).data.add(len as usize) = v;
    (*a).len = len + 1;
}

/// `xs.pop()`: removes and returns the last slot (a string's reference
/// goes to the caller).
#[no_mangle]
pub unsafe extern "C" fn gx_arr_pop(a: *mut GxArr, kind: i64, site: u32, depth: i64) -> u64 {
    if (*a).kind != kind {
        gx_arr_kind_error(7 + array_get_op(kind as u8), site, depth);
    }
    if (*a).len == 0 {
        error_at(b"pop() on an empty array", site, depth);
    }
    (*a).len -= 1;
    *(*a).data.add((*a).len as usize)
}

/// One array or object being printed, and the ones it is inside of.
pub(crate) struct Printing {
    pub(crate) array: *const GxArr,
    pub(crate) outer: *const Printing,
    pub(crate) depth: usize,
}

/// True if `a` is being printed already (it is inside itself) or the
/// nesting is very deep: then it prints as `[...]` or `Point{...}`.
pub(crate) unsafe fn print_cut(a: *const GxArr, outer: *const Printing) -> bool {
    let mut p = outer;
    while !p.is_null() {
        if (*p).array == a {
            return true;
        }
        p = (*p).outer;
    }
    !outer.is_null() && (*outer).depth + 1 >= MAX_PRINT_DEPTH
}

/// Prints any reference: an array, an object or `null`. `chars`: an
/// int array's elements are chars (`char[]` fields of objects).
pub(crate) unsafe fn print_ref(a: *const GxArr, outer: *const Printing, chars: bool) {
    match (*a).kind as u8 {
        ARR_NULL => emit(b"null"),
        ARR_OBJ => print_object(a, outer),
        ARR_PY => super::pyffi::print_py(a),
        _ => print_array(a, outer, chars),
    }
}

/// A char (its code) as `'a'`.
pub(crate) fn print_char(c: u64) {
    let mut b = [0u8; 4];
    let text = char::from_u32(c as u32).unwrap_or('\u{FFFD}').encode_utf8(&mut b);
    emit(b"'");
    emit(text.as_bytes());
    emit(b"'");
}

unsafe fn print_array(a: *const GxArr, outer: *const Printing, chars: bool) {
    // An array inside itself or nested very deep prints as `[...]`, like
    // the interpreter (heap.rs).
    if print_cut(a, outer) {
        emit(b"[...]");
        return;
    }
    let depth = if outer.is_null() { 0 } else { (*outer).depth + 1 };
    let here = Printing { array: a, outer, depth };
    emit(b"[");
    for i in 0..(*a).len as usize {
        if i > 0 {
            emit(b", ");
        }
        let v = *(*a).data.add(i);
        match (*a).kind as u8 {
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
    emit(b"]");
}

/// Prints an array like `[1, 2, 3]` (strings in double quotes), an object
/// like `Point{x: 1, y: 2}`, or `null`.
#[no_mangle]
pub unsafe extern "C" fn gx_arr_print(a: *const GxArr, newline: i32) {
    print_ref(a, core::ptr::null(), false);
    if newline != 0 {
        emit(b"\n");
    }
}

/// Frees every array (for the leak tests: afterwards every heap string an
/// array held is freed too).
#[no_mangle]
pub unsafe extern "C" fn gx_arr_free_all() {
    let h = heap();
    let mut a = h.all;
    while !a.is_null() {
        let next = (*a).next;
        free_array(a);
        a = next;
    }
    h.all = core::ptr::null_mut();
    h.bytes = 0;
    h.arrays = 0;
}

/// (collections so far, most bytes of arrays alive at once, arrays alive now).
pub fn gc_stats() -> (u64, usize, usize) {
    let h = heap();
    (h.collections, h.peak_bytes, h.arrays)
}
