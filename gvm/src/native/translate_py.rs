//! Python instructions (`PY_*`) in compiled code: each one is a call of
//! the runtime's `gx_py_op` (runtime `pyffi.rs`), which does all the
//! work. The translator writes every instruction as a small descriptor
//! into the program's writable data (its op, argument types, result type,
//! name, and a slot where the runtime keeps the interned name), stores the
//! arguments' words in a stack slot, and turns the result word back into a
//! register of the result's class. Programs without Python instructions
//! declare none of this.

use super::*;

/// What the Python instructions of a program need.
pub(super) struct PyRt {
    op: FuncId,
    config: FuncId,
    /// The recorded Python (`Program::python`), if any.
    blob: Option<DataId>,
    /// Each instruction's descriptor, by `Program::py` index.
    descs: HashMap<u32, DataId>,
}

/// Declares the runtime functions and the descriptors, if the program
/// runs any Python instruction.
pub(super) fn declare<M: Module>(m: &mut M, program: &Program, fast: &fast::FastProgram) -> Result<Option<PyRt>, String> {
    let used: Vec<u32> = fast
        .functions
        .iter()
        .flat_map(|f| f.code.iter())
        .filter_map(|op| if let Op::Py { info, .. } = *op { Some(info) } else { None })
        .collect();
    if used.is_empty() {
        return Ok(None);
    }
    let ptr = m.target_config().pointer_type();
    let op = import(m, "gx_py_op", &[ptr, ptr, types::I32, types::I64], Some(types::I64))?;
    let config = import(m, "gx_py_config", &[ptr], None)?;
    let blob = match &program.python {
        Some(bytes) => {
            let id = m.declare_anonymous_data(false, false).map_err(|e| e.to_string())?;
            let mut desc = DataDescription::new();
            desc.define(bytes.clone().into_boxed_slice());
            m.define_data(id, &desc).map_err(|e| e.to_string())?;
            Some(id)
        }
        None => None,
    };
    let mut descs = HashMap::new();
    for info in used {
        if descs.contains_key(&info) {
            continue;
        }
        let py = &program.py[info as usize];
        let mut bytes = vec![0u8; 8]; // the runtime's cache slot
        bytes.extend_from_slice(&[py.op, py.args.len() as u8, py.ret, 0]);
        let name = py.name.strip_suffix(b"\0").unwrap_or(&py.name);
        bytes.extend_from_slice(&(name.len() as u32).to_ne_bytes());
        bytes.extend(py.args.iter().map(|&(_, code)| code));
        bytes.extend_from_slice(name);
        bytes.push(0);
        // Writable: the runtime stores the interned name in the first slot.
        let id = m.declare_anonymous_data(true, false).map_err(|e| e.to_string())?;
        let mut desc = DataDescription::new();
        desc.define(bytes.into_boxed_slice());
        desc.set_align(8);
        m.define_data(id, &desc).map_err(|e| e.to_string())?;
        descs.insert(info, id);
    }
    Ok(Some(PyRt { op, config, blob, descs }))
}

/// The array kind (for `as_word` / `word_as`) of a value of Gexo type `code`.
fn kind_of(code: u8) -> u8 {
    match code {
        gexo_rt::PY_T_INT | gexo_rt::PY_T_CHAR => ARR_INT,
        gexo_rt::PY_T_FLOAT => ARR_FLOAT,
        gexo_rt::PY_T_BOOL => ARR_BOOL,
        gexo_rt::PY_T_STR => ARR_STR,
        _ => gexo_rt::ARR_ARR,
    }
}

impl<M: Module> FnTranslator<'_, M> {
    /// At the start of `<main>`: tells the runtime which Python to load.
    pub(super) fn py_start(&mut self) {
        let Some(py) = &self.s.py else { return };
        let (config, blob) = (py.config, py.blob);
        let blob = match blob {
            Some(id) => self.data(id),
            None => self.b.ins().iconst(self.s.ptr, 0),
        };
        self.call(config, &[blob]);
    }

    /// One Python instruction: `d` is the instruction's result register
    /// (NO_REGISTER: thrown away).
    pub(super) fn py_op(&mut self, info: u32, d: Reg) {
        let shared = self.s;
        let py = shared.py.as_ref().expect("a program with Python instructions has PyRt");
        let program_info = &shared.program.py[info as usize];
        let count = program_info.args.len();
        let slot = self.b.create_sized_stack_slot(StackSlotData::new(StackSlotKind::ExplicitSlot, 8 * count.max(1) as u32, 3));
        let words = self.b.ins().stack_addr(shared.ptr, slot, 0);
        for (k, &(r, code)) in program_info.args.iter().enumerate() {
            let kind = kind_of(code);
            let v = self.get(r, kind_class(kind));
            let w = self.as_word(v, kind);
            self.b.ins().store(MemFlagsData::trusted(), w, words, 8 * k as i32);
        }
        let desc = self.data(py.descs[&info]);
        let site = self.b.ins().iconst(types::I32, self.site as i64);
        let w = self.call1(py.op, &[desc, words, site, self.depth]);
        let kind = kind_of(program_info.ret);
        if d != NO_REGISTER {
            let v = self.word_as(w, kind);
            self.set(d, kind_class(kind), v);
        } else if kind == ARR_STR {
            let v = self.word_as(w, kind);
            self.call(shared.rt.decref, &[v]);
        }
    }
}
