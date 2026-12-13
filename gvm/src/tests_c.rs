//! Tests of C functions (`C_CALL`, `ffi_c.rs`) in the interpreters: a
//! submodule of tests.rs. libc and libm are always there, so these need no
//! extra library; the compiled engines are tested in tests/native.rs.

use super::*;

fn c_program(table: Json, registers: usize, code: Json) -> String {
    json!({"format": "gxb", "version": BYTECODE_VERSION, "c_functions": table,
           "functions": {"<main>": {"params": [], "locals": [], "registers": registers, "code": code}}})
    .to_string()
}

fn libc_table() -> Json {
    json!({
        "m.cos": {"symbol": "cos", "library": "m", "params": ["f64"], "result": "f64"},
        "m.sqrtf": {"symbol": "sqrtf", "library": "m", "params": ["f32"], "result": "f32"},
        "c.strlen": {"symbol": "strlen", "library": "c", "params": ["str"], "result": "u64"},
        "c.abs": {"symbol": "abs", "library": "c", "params": ["i32"], "result": "i32"},
        "c.toupper": {"symbol": "toupper", "library": "c", "params": ["i32"], "result": "i32"},
        "c.getenv": {"symbol": "getenv", "library": "c", "params": ["str"], "result": "str"},
        "c.strerror_ptr": {"symbol": "strerror", "library": "c", "params": ["i32"], "result": "ptr"},
        "c.strerror": {"symbol": "strerror", "library": "c", "params": ["i32"], "result": "str"},
        "c.strtoull": {"symbol": "strtoull", "library": "c", "params": ["str", "ptr", "i32"], "result": "u64"},
        "c.llabs": {"symbol": "llabs", "library": "c", "params": ["i64"], "result": "i64"},
        "c.putchar": {"symbol": "putchar", "library": "c", "params": ["u8"], "result": "void"},
        "x.nothing": {"symbol": "nothing_here", "library": "gexo_no_such_library", "files": ["libgexo_no_such_library.so.7"],
                      "params": [], "result": "i32"},
        "c.no_function": {"symbol": "gexo_no_such_function", "library": "c", "params": [], "result": "i32"}
    })
}

#[cfg(not(target_arch = "wasm32"))]
#[test]
fn c_functions_run_in_both_loops() {
    let text = c_program(
        libc_table(),
        4,
        json!([
            ["LOAD_CONST", [0, 0.0]], ["C_CALL", ["m.cos", 0, 1, 1]], ["PRINTLN", 1],
            ["LOAD_CONST", [0, 2.25]], ["C_CALL", ["m.sqrtf", 0, 1, 1]], ["PRINTLN", 1],
            ["LOAD_CONST", [0, "h\u{e9}llo"]], ["C_CALL", ["c.strlen", 0, 1, 1]], ["PRINTLN", 1],
            ["LOAD_CONST", [0, -7]], ["C_CALL", ["c.abs", 0, 1, 1]], ["PRINTLN", 1],
            ["LOAD_CONST", [0, -9_000_000_000_i64]], ["C_CALL", ["c.llabs", 0, 1, 1]], ["PRINTLN", 1],
            ["LOAD_CONST", [0, 97]], ["C_CALL", ["c.toupper", 0, 1, 1]], ["PRINTLN", 1],
            ["LOAD_CONST", [0, "GEXO_SURELY_NOT_SET_42"]], ["C_CALL", ["c.getenv", 0, 1, 1]], ["PRINTLN", 1],
            // A `char *` result read as a string, or as a pointer and then
            // with c.string_at: the same text.
            ["LOAD_CONST", [0, 2]], ["C_CALL", ["c.strerror", 0, 1, 1]], ["C_CALL", ["c.strerror_ptr", 0, 1, 2]],
            ["BUILTIN", ["c.string_at", 2, 1, 3]], ["EQ", [3, 1, 3]], ["PRINTLN", 3],
            // A box holds NULL until a C function fills it.
            ["BUILTIN", ["c.box", 0, 0, 0]], ["BUILTIN", ["c.unbox", 0, 1, 1]], ["PRINTLN", 1],
            ["BUILTIN", ["c.free", 0, 1, null]],
            ["HALT", null]
        ]),
    );
    accepted(&text);
    assert_eq!(run_both(&text), "1.0\n1.5\n6\n7\n9000000000\n65\n\ntrue\n0\n");
}

#[cfg(not(target_arch = "wasm32"))]
#[test]
fn c_function_errors_have_their_messages() {
    let cases = [
        (json!([["LOAD_CONST", [0, 5_000_000_000_i64]], ["C_CALL", ["c.abs", 0, 1, 1]], ["HALT", null]]),
         "5000000000 does not fit in the C type `int`".to_string()),
        (json!([["LOAD_CONST", [0, -1]], ["C_CALL", ["c.putchar", 0, 1, null]], ["HALT", null]]),
         "-1 does not fit in the C type `unsigned char`".to_string()),
        (json!([["LOAD_CONST", [0, "18446744073709551615"]], ["LOAD_CONST", [1, 0]], ["LOAD_CONST", [2, 10]],
                ["C_CALL", ["c.strtoull", 0, 3, 3]], ["HALT", null]]),
         "the C function returned the `unsigned long long` 18446744073709551615, which is too big for an int".to_string()),
        (json!([["LOAD_CONST", [0, "a\u{0}b"]], ["C_CALL", ["c.strlen", 0, 1, 1]], ["HALT", null]]),
         gexo_rt::cffi::NUL_IN_STRING.to_string()),
        (json!([["C_CALL", ["x.nothing", 0, 0, 1]], ["HALT", null]]),
         "cannot load the C library `gexo_no_such_library` (tried libgexo_no_such_library.so.7, ".to_string()),
        (json!([["C_CALL", ["c.no_function", 0, 0, 1]], ["HALT", null]]),
         "the C library `c` has no function `gexo_no_such_function`".to_string()),
        (json!([["LOAD_CONST", [0, 0]], ["BUILTIN", ["c.unbox", 0, 1, 1]], ["HALT", null]]),
         gexo_rt::cffi::NULL_BOX.to_string()),
        (json!([["LOAD_CONST", [0, 0]], ["BUILTIN", ["c.string_at", 0, 1, 1]], ["HALT", null]]),
         gexo_rt::cffi::NULL_STRING.to_string()),
    ];
    for (code, message) in cases {
        let out = run_both(&c_program(libc_table(), 4, code));
        assert!(out.starts_with(&format!("Runtime error: {message}")), "{out}");
    }
}

#[test]
fn malformed_c_calls_fail_when_reached() {
    let cases = [
        (json!([["C_CALL", ["c.nope", 0, 1, 1]], ["HALT", null]]), "Unknown C function 'c.nope'"),
        (json!([["C_CALL", ["c.abs", 0, 2, 1]], ["HALT", null]]), "C function 'c.abs' expected 1 argument(s), got 2"),
        (json!([["C_CALL", ["c.abs", 3, 1, 1]], ["HALT", null]]), "Invalid C_CALL argument"),
        (json!([["C_CALL", ["c.putchar", 0, 1, 1]], ["HALT", null]]), "C function 'c.putchar' returns nothing"),
    ];
    for (code, message) in cases {
        let out = run_both(&c_program(libc_table(), 2, code));
        assert!(out.starts_with("Runtime error: ") && out.contains(message), "{}", out);
    }
    // A broken table stops the program from loading.
    for table in [
        json!({"f": {"symbol": "f", "library": "c", "params": ["i33"], "result": "i32"}}),
        json!({"f": {"symbol": "f", "library": "c", "params": ["void"], "result": "i32"}}),
        json!({"f": {"symbol": "", "library": "c", "params": [], "result": "i32"}}),
        json!({"f": {"library": "c", "params": [], "result": "i32"}}),
        json!({"f": {"symbol": "f", "library": "c", "params": ["i32", "i32", "i32", "i32", "i32", "i32", "i32", "i32", "i32"],
                     "result": "i32"}}),
        json!([]),
    ] {
        let text = c_program(table.clone(), 1, json!([["HALT", null]]));
        assert!(load(&text, "t.gxb").is_err(), "{table}");
    }
}

#[test]
fn verify_checks_c_argument_types() {
    // An int where cos needs a float: only the checked loop runs it.
    let text = c_program(libc_table(), 2, json!([["LOAD_CONST", [0, 2]], ["C_CALL", ["m.cos", 0, 1, 1]], ["HALT", null]]));
    refused(&text);
    assert_eq!(run_both(&text), "Runtime error: Operator 'm.cos' cannot be applied to int\n");
    // The result is a float.
    refused(&c_program(libc_table(), 2, json!([["LOAD_CONST", [0, 2.0]], ["C_CALL", ["m.cos", 0, 1, 1]],
        ["ADD_INT", [1, 1, 1]], ["HALT", null]])));
    accepted(&c_program(libc_table(), 2, json!([["LOAD_CONST", [0, 2.0]], ["C_CALL", ["m.cos", 0, 1, 1]],
        ["ADD_FLOAT", [1, 1, 1]], ["PRINTLN", 1], ["HALT", null]])));
}

#[test]
fn c_types_convert_like_c() {
    use gexo_rt::cffi::{int_fits, int_from_raw, CType};
    assert!(int_fits(CType::I8, -128) && !int_fits(CType::I8, 128) && !int_fits(CType::I8, -129));
    assert!(int_fits(CType::U8, 255) && !int_fits(CType::U8, -1) && !int_fits(CType::U8, 256));
    assert!(int_fits(CType::I32, i32::MIN as i64) && !int_fits(CType::I32, i32::MAX as i64 + 1));
    assert!(int_fits(CType::U64, i64::MAX) && !int_fits(CType::U64, -1) && int_fits(CType::I64, i64::MIN));
    // Only the low bits of a narrow result count.
    assert_eq!(int_from_raw(CType::I32, 0xdead_beef_ffff_ffff), Some(-1));
    assert_eq!(int_from_raw(CType::U32, 0xdead_beef_ffff_ffff), Some(0xffff_ffff));
    assert_eq!(int_from_raw(CType::I8, 0x80), Some(-128));
    assert_eq!(int_from_raw(CType::U16, 0x1_0001), Some(1));
    assert_eq!(int_from_raw(CType::U64, u64::MAX), None);
    assert_eq!(int_from_raw(CType::I64, u64::MAX), Some(-1));
    for t in CType::ALL {
        assert_eq!(CType::parse(t.name()), Some(t));
    }
}

#[test]
fn c_builtins_are_in_the_jit_table() {
    #[cfg(feature = "native")]
    for symbol in ["gx_c_sym", "gx_c_cstr", "gx_c_free", "gx_c_str", "gx_c_arg_error", "gx_c_ret_error"] {
        assert!(crate::native::jit::runtime_symbols().iter().any(|(name, _)| *name == symbol), "{symbol}");
    }
}
