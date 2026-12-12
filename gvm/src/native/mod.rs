//! Native code for Gexo programs, with Cranelift (feature `native`).
//!
//! * `translate`: GVM program -> Cranelift IR, one native function per Gexo
//!   function.
//! * `jit`: compiles into memory and runs it in this process (`gvm`
//!   uses it by default; see `run_jit` in main.rs).
//! * `aot`: writes an object file and links it with the embedded runtime
//!   into a standalone executable (`gvm --native-out`, `gexo build --native`).
//!
//! Compiled code calls the runtime in `runtime/` (crate `gexo-rt`) for
//! printing, strings and runtime errors.

pub mod aot;
pub mod jit;
pub mod translate;

#[cfg(test)]
mod tests {
    #[test]
    fn jit_is_available_here() {
        super::jit::available().unwrap();
    }

    /// Objects can be made without linking.
    #[test]
    fn object_file_is_native_format() {
        let text = r#"{"format": "gxb", "version": 5, "functions": {"<main>": {"params": [], "locals": [],
            "registers": 1, "code": [["LOAD_CONST", [0, "hi"]], ["PRINTLN", 0], ["HALT", null]]}}}"#;
        let program = crate::load(text, "test").unwrap();
        let analysis = crate::verify::analyze(&program).unwrap();
        let obj = super::aot::object_bytes(&program, &analysis).unwrap();
        let magic: &[u8] = if cfg!(target_os = "macos") {
            &[0xcf, 0xfa, 0xed, 0xfe]
        } else if cfg!(windows) {
            &obj[..0]
        } else {
            b"\x7fELF"
        };
        assert!(obj.starts_with(magic));
    }
}
