//! The interpreters' heap: arrays, and their garbage collector.
//!
//! An array lives in a slot of [`Heap`] and a register holds its handle,
//! the slot's index (`Value::Arr` in the checked loop, a plain word in the
//! fast loop). Handles never dangle into memory: reading a slot checks
//! that it holds an array, so even a wrong handle can only give an error.
//!
//! Elements are stored by kind (`gexo_rt::ARR_*`, the same kinds compiled
//! code uses): ints, the bits of floats, bools and handles of inner arrays
//! as 8-byte words, strings as `Rc<String>` (an array holds one reference to
//! each). Every element operation names the kind it expects, and the heap
//! checks it, so an instruction can never read a word as a string.
//!
//! Objects (classes) live in the same slots (`Elems::Obj`): one `Field`
//! per field, a string as `Rc<String>`, another object or an array as its
//! handle. Slot 0 is `null` (`NULL`), an empty value of kind `ARR_NULL`
//! that every array and object operation refuses; it is never freed.
//!
//! Garbage collection is mark and sweep. It only runs when an instruction
//! is about to allocate (`ARR_NEW`, `ARR_LIT`, a `push` that needs room),
//! and only after enough was allocated since the last one. The caller hands
//! in the roots: every handle a register may hold. Marking follows arrays
//! of arrays and objects' reference fields (with an explicit stack, so a
//! deep or cyclic structure is fine); sweeping drops every slot that was
//! not reached and puts it on the free list.

use std::rc::Rc;

use gexo_rt::{ARR_ARR, ARR_BOOL, ARR_FLOAT, ARR_INT, ARR_NULL, ARR_OBJ, ARR_STR, MAX_ARRAY_LEN};

use crate::ClassInfo;

/// The handle of `null` (slot 0).
pub const NULL: u64 = 0;

/// The elements of one array, or the fields of an object.
pub enum Elems {
    /// `ARR_INT`, `ARR_FLOAT`, `ARR_BOOL` and `ARR_ARR` (handles).
    Words(Vec<u64>),
    Strs(Vec<Rc<String>>),
    /// An object (kind `ARR_OBJ`) of `class` (`Program::classes`).
    Obj { class: u32, fields: Vec<Field> },
    /// A Python value (kind `ARR_PY`, see ffi_py.rs): one reference,
    /// given back when the slot is freed.
    Py(crate::ffi_py::PyRef),
}

/// One field of an object.
#[derive(Clone)]
pub enum Field {
    /// An int, the bits of a float, or a bool.
    W(u64),
    S(Rc<String>),
    /// A handle: an object, an array or `NULL`.
    R(u64),
}

pub struct Array {
    pub kind: u8,
    pub elems: Elems,
}

impl Array {
    pub fn len(&self) -> usize {
        match &self.elems {
            Elems::Words(w) => w.len(),
            Elems::Strs(s) => s.len(),
            Elems::Obj { fields, .. } => fields.len(),
            Elems::Py(_) => 0,
        }
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    fn bytes(&self) -> usize {
        48 + match &self.elems {
            Elems::Words(w) => 8 * w.capacity(),
            Elems::Strs(s) => s.iter().map(|s| 32 + s.len()).sum::<usize>() + 8 * s.capacity(),
            Elems::Obj { fields, .. } => 16 * fields.len(),
            // Python objects can be big: each counts as 1 KB, so many of
            // them start a collection sooner (like compiled code).
            Elems::Py(_) => 1024,
        }
    }
}

/// A collection starts once this much was allocated since the last one (or
/// as much as was alive after it, if that is more).
const MIN_THRESHOLD: usize = 4 << 20;

pub struct Heap {
    slots: Vec<Option<Array>>,
    free: Vec<u32>,
    marks: Vec<bool>,
    /// Bytes allocated since the last collection (an estimate).
    since: usize,
    threshold: usize,
    /// Bytes alive after the last collection plus `since`.
    bytes: usize,
    pub stats: GcStats,
    /// The program's classes (for printing objects).
    pub classes: Rc<Vec<ClassInfo>>,
}

/// Counters for `GVM_GC_STATS` and the tests.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct GcStats {
    pub collections: u64,
    /// The most bytes of arrays alive at once (an estimate).
    pub peak_bytes: usize,
    /// The most arrays alive at once.
    pub peak_arrays: usize,
}

/// The kind of an array's elements, as a word for the fast loop's type
/// tags: `verify::INT` etc.
pub fn kind_name(kind: u8) -> &'static str {
    match kind {
        ARR_INT => "int",
        ARR_FLOAT => "float",
        ARR_BOOL => "bool",
        ARR_STR => "string",
        _ => "array",
    }
}

/// The message for a kind mismatch in `op` (only hand-written bytecode can
/// cause one).
#[cold]
pub fn kind_error(op: &str) -> String {
    format!("array element type mismatch in {op}")
}

#[cold]
pub fn index_error(i: i64, len: usize) -> String {
    format!("index {i} is out of bounds for length {len}")
}

#[cold]
pub fn size_error(n: i64) -> String {
    if n < 0 {
        format!("negative array size {n}")
    } else {
        format!("array size {n} is too big (at most {MAX_ARRAY_LEN})")
    }
}

pub const POP_EMPTY: &str = "pop() on an empty array";

/// The error for an object operation (`op`: see `gexo_rt::object_op_name`)
/// on something that is not an object of the expected class.
#[cold]
fn object_error(kind: u8, op: i32) -> String {
    if kind == ARR_NULL {
        gexo_rt::NULL_OBJECT.into()
    } else {
        format!("object type mismatch in {}", gexo_rt::object_op_name(op))
    }
}

#[cold]
fn dead() -> String {
    // Only reachable if a root was missed: a bug in the GVM.
    "Internal error: an array was freed while in use".into()
}

impl Default for Heap {
    fn default() -> Self {
        Self::new()
    }
}

impl Heap {
    pub fn new() -> Self {
        Heap {
            // Slot 0 is `null`.
            slots: vec![Some(Array { kind: ARR_NULL, elems: Elems::Words(Vec::new()) })],
            free: Vec::new(),
            marks: Vec::new(),
            since: 0,
            threshold: MIN_THRESHOLD,
            bytes: 0,
            stats: GcStats::default(),
            classes: Rc::new(Vec::new()),
        }
    }

    /// A heap for running `program` (it prints the program's objects).
    pub fn for_program(program: &crate::Program) -> Self {
        let mut heap = Heap::new();
        heap.classes = program.classes.clone();
        heap
    }

    /// `new C`: an object of class `class` with every field at its zero
    /// value (0, 0.0, false, "", null).
    pub fn new_object(&mut self, class: u32) -> u64 {
        let classes = self.classes.clone();
        let fields = classes[class as usize]
            .fields
            .iter()
            .map(|f| match f.kind {
                ARR_STR => Field::S(Rc::new(String::new())),
                ARR_ARR => Field::R(NULL),
                _ => Field::W(0),
            })
            .collect();
        self.alloc(Array { kind: ARR_OBJ, elems: Elems::Obj { class, fields } })
    }

    /// The field `field` of the object `h`, which must be of class `class`
    /// (`op` names the operation for a mismatch: `gexo_rt::object_op_name`).
    #[inline]
    pub fn field(&self, h: u64, class: u32, field: u16, op: i32) -> Result<&Field, String> {
        let a = self.get(h)?;
        match &a.elems {
            Elems::Obj { class: c, fields } if *c == class => fields.get(field as usize).ok_or_else(|| object_error(0, op)),
            _ => Err(object_error(a.kind, op)),
        }
    }

    /// Sets a field (see `field`).
    #[inline]
    pub fn set_field(&mut self, h: u64, class: u32, field: u16, v: Field) -> Result<(), String> {
        let a = self.get_mut(h)?;
        let kind = a.kind;
        match &mut a.elems {
            Elems::Obj { class: c, fields } if *c == class => match fields.get_mut(field as usize) {
                Some(slot) => {
                    *slot = v;
                    Ok(())
                }
                None => Err(object_error(0, 5)),
            },
            _ => Err(object_error(kind, 5)),
        }
    }

    /// An error unless `h` is an object of class `class` (`OBJ_CHECK`).
    #[inline]
    pub fn check_object(&self, h: u64, class: u32) -> Result<(), String> {
        let a = self.get(h)?;
        match &a.elems {
            Elems::Obj { class: c, .. } if *c == class => Ok(()),
            _ => Err(object_error(a.kind, 6)),
        }
    }

    /// A new `py` value holding the reference `o`.
    pub fn alloc_py(&mut self, o: crate::ffi_py::PyRef) -> u64 {
        self.alloc(Array { kind: crate::ffi_py::KIND, elems: Elems::Py(o) })
    }

    /// True when the next allocation should collect first.
    #[inline]
    pub fn wants_collection(&self) -> bool {
        self.since > self.threshold
    }

    fn grew(&mut self, bytes: usize) {
        self.since += bytes;
        self.bytes += bytes;
        self.stats.peak_bytes = self.stats.peak_bytes.max(self.bytes);
    }

    /// Stores a new array and returns its handle.
    pub fn alloc(&mut self, array: Array) -> u64 {
        self.grew(array.bytes());
        let h = match self.free.pop() {
            Some(h) => {
                self.slots[h as usize] = Some(array);
                h
            }
            None => {
                self.slots.push(Some(array));
                (self.slots.len() - 1) as u32
            }
        };
        let alive = self.slots.len() - self.free.len();
        self.stats.peak_arrays = self.stats.peak_arrays.max(alive);
        h as u64
    }

    /// `new T[n]`: `n` zero values of `kind` (for `ARR_ARR`, new empty
    /// arrays of kind `inner`).
    pub fn new_array(&mut self, kind: u8, inner: u8, n: i64) -> Result<u64, String> {
        if !(0..=MAX_ARRAY_LEN).contains(&n) {
            return Err(size_error(n));
        }
        #[cfg(test)]
        crate::tests::array_limit(n)?;
        let n = n as usize;
        let elems = match kind {
            ARR_STR => {
                let empty = Rc::new(String::new());
                Elems::Strs(vec![empty; n])
            }
            // An array of objects starts with every element null.
            ARR_ARR if inner == ARR_NULL => Elems::Words(vec![NULL; n]),
            ARR_ARR => {
                let mut words = Vec::with_capacity(n);
                for _ in 0..n {
                    words.push(self.alloc(Array { kind: inner, elems: empty_elems(inner) }));
                }
                Elems::Words(words)
            }
            _ => Elems::Words(vec![0; n]),
        };
        Ok(self.alloc(Array { kind, elems }))
    }

    #[inline]
    pub fn get(&self, h: u64) -> Result<&Array, String> {
        match self.slots.get(h as usize) {
            Some(Some(a)) => Ok(a),
            _ => Err(dead()),
        }
    }

    #[inline]
    fn get_mut(&mut self, h: u64) -> Result<&mut Array, String> {
        match self.slots.get_mut(h as usize) {
            Some(Some(a)) => Ok(a),
            _ => Err(dead()),
        }
    }

    pub fn len(&self, h: u64) -> Result<usize, String> {
        Ok(self.get(h)?.len())
    }

    /// The word at `i` of an array of `kind` (not `ARR_STR`).
    #[inline]
    pub fn get_word(&self, h: u64, i: i64, kind: u8, op: &str) -> Result<u64, String> {
        let a = self.get(h)?;
        match &a.elems {
            Elems::Words(w) if a.kind == kind => match w.get(i as usize) {
                Some(v) if i >= 0 => Ok(*v),
                _ => Err(index_error(i, w.len())),
            },
            _ => Err(kind_error(op)),
        }
    }

    #[inline]
    pub fn get_str(&self, h: u64, i: i64, op: &str) -> Result<&Rc<String>, String> {
        let a = self.get(h)?;
        match &a.elems {
            Elems::Strs(s) => match s.get(i as usize) {
                Some(v) if i >= 0 => Ok(v),
                _ => Err(index_error(i, s.len())),
            },
            _ => Err(kind_error(op)),
        }
    }

    #[inline]
    pub fn set_word(&mut self, h: u64, i: i64, kind: u8, v: u64) -> Result<(), String> {
        let a = self.get_mut(h)?;
        match &mut a.elems {
            Elems::Words(w) if a.kind == kind => {
                let len = w.len();
                match w.get_mut(i as usize) {
                    Some(slot) if i >= 0 => {
                        *slot = v;
                        Ok(())
                    }
                    _ => Err(index_error(i, len)),
                }
            }
            _ => Err(kind_error("ARR_SET")),
        }
    }

    pub fn set_str(&mut self, h: u64, i: i64, v: Rc<String>) -> Result<(), String> {
        let a = self.get_mut(h)?;
        let Elems::Strs(s) = &mut a.elems else {
            return Err(kind_error("ARR_SET"));
        };
        let len = s.len();
        match s.get_mut(i as usize) {
            Some(slot) if i >= 0 => {
                *slot = v;
                Ok(())
            }
            _ => Err(index_error(i, len)),
        }
    }

    /// Room for one more element: the caller collects first if
    /// `wants_collection` says so.
    fn check_push(&self, h: u64, kind: u8) -> Result<(), String> {
        let a = self.get(h)?;
        if a.kind != kind {
            return Err(kind_error("ARR_PUSH"));
        }
        let len = a.len() as i64;
        if len >= MAX_ARRAY_LEN {
            return Err(size_error(len + 1));
        }
        #[cfg(test)]
        crate::tests::array_limit(len + 1)?;
        Ok(())
    }

    pub fn push_word(&mut self, h: u64, kind: u8, v: u64) -> Result<(), String> {
        self.check_push(h, kind)?;
        let a = self.get_mut(h)?;
        let Elems::Words(w) = &mut a.elems else { return Err(kind_error("ARR_PUSH")) };
        let before = w.capacity();
        w.push(v);
        let after = w.capacity();
        self.grew(8 * (after - before));
        Ok(())
    }

    pub fn push_str(&mut self, h: u64, v: Rc<String>) -> Result<(), String> {
        self.check_push(h, ARR_STR)?;
        let a = self.get_mut(h)?;
        let Elems::Strs(s) = &mut a.elems else { return Err(kind_error("ARR_PUSH")) };
        let before = s.capacity();
        let len = v.len();
        s.push(v);
        let after = s.capacity();
        self.grew(8 * (after - before) + 32 + len);
        Ok(())
    }

    pub fn pop_word(&mut self, h: u64, kind: u8, op: &str) -> Result<u64, String> {
        let a = self.get_mut(h)?;
        match &mut a.elems {
            Elems::Words(w) if a.kind == kind => w.pop().ok_or_else(|| POP_EMPTY.to_string()),
            _ => Err(kind_error(op)),
        }
    }

    pub fn pop_str(&mut self, h: u64, op: &str) -> Result<Rc<String>, String> {
        let a = self.get_mut(h)?;
        match &mut a.elems {
            Elems::Strs(s) => s.pop().ok_or_else(|| POP_EMPTY.to_string()),
            _ => Err(kind_error(op)),
        }
    }

    /// Frees every array the roots do not reach. `roots` may contain any
    /// words (a register that once held a handle and now holds an int): a
    /// word that is not a live handle is ignored, one that is keeps that
    /// array (harmless).
    pub fn collect(&mut self, roots: impl IntoIterator<Item = u64>) {
        self.marks.clear();
        self.marks.resize(self.slots.len(), false);
        let mut stack: Vec<u64> = roots.into_iter().collect();
        stack.push(NULL);
        while let Some(h) = stack.pop() {
            let i = h as usize;
            if i >= self.slots.len() || self.marks[i] {
                continue;
            }
            let Some(a) = &self.slots[i] else { continue };
            self.marks[i] = true;
            match (a.kind, &a.elems) {
                (ARR_ARR, Elems::Words(w)) => stack.extend_from_slice(w),
                (_, Elems::Obj { fields, .. }) => {
                    stack.extend(fields.iter().filter_map(|f| if let Field::R(r) = f { Some(*r) } else { None }))
                }
                _ => {}
            }
        }
        let mut bytes = 0;
        for (i, slot) in self.slots.iter_mut().enumerate() {
            match slot {
                Some(a) if self.marks[i] => bytes += a.bytes(),
                Some(_) => {
                    *slot = None;
                    self.free.push(i as u32);
                }
                None => {}
            }
        }
        self.bytes = bytes;
        self.since = 0;
        self.threshold = MIN_THRESHOLD.max(bytes);
        self.stats.collections += 1;
    }

    /// `[1, 2, 3]`, `[1.5]`, `[true]`, `["a", "b"]`, `[[1], []]`, an
    /// object `Point{x: 1, y: 2}`, or `null`.
    pub fn format(&self, h: u64, out: &mut String) -> Result<(), String> {
        self.format_inside(h, out, &mut Vec::new(), false)
    }

    /// `outer`: the arrays and objects `h` is inside of. One inside itself
    /// or nested very deep prints as `[...]` (`Point{...}`), like compiled
    /// code (runtime `array.rs`). `chars`: the ints of an int array are
    /// chars (a `char[]` field).
    fn format_inside(&self, h: u64, out: &mut String, outer: &mut Vec<u64>, chars: bool) -> Result<(), String> {
        let a = self.get(h)?;
        let cut = outer.contains(&h) || outer.len() >= gexo_rt::MAX_PRINT_DEPTH;
        match &a.elems {
            _ if a.kind == ARR_NULL => {
                out.push_str("null");
                return Ok(());
            }
            Elems::Py(o) => {
                crate::ffi_py::format(o, out)?;
                return Ok(());
            }
            Elems::Obj { class, fields } => {
                let info = &self.classes[*class as usize];
                out.push_str(info.name.rsplit('.').next().unwrap_or(""));
                if cut {
                    out.push_str("{...}");
                    return Ok(());
                }
                outer.push(h);
                out.push('{');
                for (i, (field, f)) in fields.iter().zip(&info.fields).enumerate() {
                    if i > 0 {
                        out.push_str(", ");
                    }
                    out.push_str(&f.name);
                    out.push_str(": ");
                    let chars = f.chars;
                    match field {
                        Field::S(s) => {
                            out.push('"');
                            out.push_str(s);
                            out.push('"');
                        }
                        Field::R(r) => self.format_inside(*r, out, outer, chars)?,
                        Field::W(v) => format_word(f.kind, *v, chars, out),
                    }
                }
                out.push('}');
                outer.pop();
                return Ok(());
            }
            _ => {}
        }
        if cut {
            out.push_str("[...]");
            return Ok(());
        }
        outer.push(h);
        out.push('[');
        match &a.elems {
            Elems::Strs(s) => {
                for (i, v) in s.iter().enumerate() {
                    if i > 0 {
                        out.push_str(", ");
                    }
                    out.push('"');
                    out.push_str(v);
                    out.push('"');
                }
            }
            Elems::Words(w) => {
                for (i, &v) in w.iter().enumerate() {
                    if i > 0 {
                        out.push_str(", ");
                    }
                    match a.kind {
                        ARR_INT | ARR_FLOAT | ARR_BOOL => format_word(a.kind, v, chars, out),
                        _ => self.format_inside(v, out, outer, chars)?,
                    }
                }
            }
            Elems::Obj { .. } | Elems::Py(_) => {}
        }
        out.push(']');
        outer.pop();
        Ok(())
    }
}

/// An int (a char if `chars`), a float or a bool, as it prints.
fn format_word(kind: u8, v: u64, chars: bool, out: &mut String) {
    match kind {
        ARR_INT if chars => {
            out.push('\'');
            out.push(char::from_u32(v as u32).unwrap_or('\u{FFFD}'));
            out.push('\'');
        }
        ARR_INT => out.push_str(&(v as i64).to_string()),
        ARR_FLOAT => out.push_str(&crate::format_float(f64::from_bits(v))),
        _ => out.push_str(if v != 0 { "true" } else { "false" }),
    }
}

/// The elements of a new empty array of `kind`.
pub fn empty_elems(kind: u8) -> Elems {
    if kind == ARR_STR {
        Elems::Strs(Vec::new())
    } else {
        Elems::Words(Vec::new())
    }
}

thread_local! {
    /// The counters of the last run on this thread (for `GVM_GC_STATS`).
    static LAST_STATS: std::cell::Cell<GcStats> = const {
        std::cell::Cell::new(GcStats { collections: 0, peak_bytes: 0, peak_arrays: 0 })
    };
}

pub fn set_last_stats(stats: GcStats) {
    LAST_STATS.with(|s| s.set(stats));
}

/// The garbage collector's counters of the last interpreter run.
pub fn last_stats() -> GcStats {
    LAST_STATS.with(|s| s.get())
}
