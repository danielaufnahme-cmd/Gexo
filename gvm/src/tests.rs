//! Unit tests for the loader, the type checker (`verify`) and both main loops.
//!
//! The fast loop trusts `verify`, so most tests here try to get a badly typed
//! program past it. The fuzz test changes real compiler output at random and
//! checks that the GVM never panics, and that every program `verify`
//! accepts gives exactly the same output and error in both loops.

use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;

use serde_json::{json, Value as Json};

use crate::{fast, load, run, verify, Program, RunError, BYTECODE_VERSION};

// ------------------------------------------------------------ test hooks

thread_local! {
    /// Instructions a test program may still run, so random programs that
    /// loop forever stop.
    static FUEL: Cell<u64> = const { Cell::new(u64::MAX) };
    /// Allocations made by this thread and not freed yet, and their bytes.
    static LIVE: Cell<(isize, isize)> = const { Cell::new((0, 0)) };
    static PEAK: Cell<isize> = const { Cell::new(0) };
}

pub fn burn_fuel() -> Result<(), String> {
    FUEL.with(|f| {
        let left = f.get();
        if left == 0 {
            return Err("out of fuel".into());
        }
        f.set(left - 1);
        Ok(())
    })
}

/// Random programs can double a string in a loop; stop them at 1 MB.
pub fn string_limit(length: usize) -> Result<(), String> {
    if length > 1 << 20 {
        return Err("string too long for a test".into());
    }
    Ok(())
}

/// Random programs can make huge arrays; stop them at 64k elements.
pub fn array_limit(length: i64) -> Result<(), String> {
    if length > 1 << 16 {
        return Err("array too big for a test".into());
    }
    Ok(())
}

/// Counts this thread's allocations, to find leaks.
struct Counting;

fn count(allocations: isize, bytes: isize) {
    // `try_with`: the thread-local may already be gone while a thread ends.
    let _ = LIVE.try_with(|live| {
        let (a, b) = live.get();
        live.set((a + allocations, b + bytes));
        let _ = PEAK.try_with(|peak| peak.set(peak.get().max(b + bytes)));
    });
}

unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        count(1, layout.size() as isize);
        unsafe { System.alloc(layout) }
    }
    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        count(-1, -(layout.size() as isize));
        unsafe { System.dealloc(ptr, layout) }
    }
    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
        count(0, new_size as isize - layout.size() as isize);
        unsafe { System.realloc(ptr, layout, new_size) }
    }
}

#[global_allocator]
static ALLOCATOR: Counting = Counting;

fn live() -> (isize, isize) {
    LIVE.with(|l| l.get())
}

// ------------------------------------------------------------ helpers

fn document(functions: Json) -> String {
    json!({"format": "gxb", "version": BYTECODE_VERSION, "functions": functions}).to_string()
}

/// A program with only <main>.
fn main_only(registers: usize, code: Json) -> String {
    document(json!({"<main>": {"params": [], "locals": [], "registers": registers, "code": code}}))
}

fn program(text: &str) -> Program {
    load(text, "test.gxb").expect("loads")
}

/// Output and result of a run. `mode`: "" (normal), "checked" or "fast".
fn run_mode(program: &Program, mode: &str, fuel: u64) -> (String, Result<(), RunError>) {
    FUEL.with(|f| f.set(fuel));
    let mut out = Vec::new();
    let result = run(program, mode, &mut out);
    FUEL.with(|f| f.set(u64::MAX));
    (String::from_utf8(out).unwrap(), result)
}

fn is_fast(program: &Program) -> bool {
    verify::analyze(program).and_then(|a| fast::lower(program, &a)).is_some()
}

/// Runs in both loops, checks they agree, returns the output and the error
/// (as the GVM prints them).
fn run_both(text: &str) -> String {
    let p = program(text);
    let checked = run_mode(&p, "checked", 1_000_000);
    let normal = run_mode(&p, "", 1_000_000);
    assert_eq!(checked, normal, "the two loops differ for {}", text);
    let (mut out, result) = normal;
    if let Err(e) = result {
        out += &format!("Runtime error: {}\n", e);
    }
    out
}

/// Asserts that a program gets past `verify` and lowering (the fast loop).
fn accepted(text: &str) {
    assert!(is_fast(&program(text)), "should be accepted: {}", text);
}

/// Asserts that the fast loop is refused.
fn refused(text: &str) {
    assert!(!is_fast(&program(text)), "should be refused: {}", text);
}

// ------------------------------------------------------------ verify: accepted

#[test]
fn accepts_typed_code() {
    accepted(&main_only(
        4,
        json!([
            ["LOAD_CONST", [0, 40]], ["ADD_INT_K", [1, 0, 2]], ["PRINTLN", 1],
            ["LOAD_CONST", [2, 1.5]], ["INT_TO_FLOAT", [3, 1]], ["MUL_FLOAT", [3, 3, 2]], ["PRINTLN", 3],
            ["LOAD_CONST", [2, "a"]], ["CONCAT_K", [2, 2, "b"]], ["PRINTLN", 2],
            ["LT_INT", [3, 0, 1]], ["NOT", [3, 3]], ["PRINTLN", 3], ["HALT", null]
        ]),
    ));
}

#[test]
fn chars_are_ints_with_a_checked_conversion() {
    let text = main_only(
        3,
        json!([
            ["LOAD_CONST", [0, 233]], ["INT_TO_CHAR", [0, 0]], ["CHAR_TO_STRING", [1, 0]],
            ["CONCAT_K", [1, 1, "!"]], ["PRINTLN", 1], ["PRINTLN", 0], ["HALT", null]
        ]),
    );
    accepted(&text);
    assert_eq!(run_both(&text), "é!\n233\n");
    // Codes that are not chars stop the program, in both loops.
    for bad in [json!(-1), json!(0xD800), json!(0xDFFF), json!(0x110000), json!(i64::MAX)] {
        for op in ["INT_TO_CHAR", "CHAR_TO_STRING"] {
            let text = main_only(2, json!([["LOAD_CONST", [0, bad]], [op, [1, 0]], ["HALT", null]]));
            for mode in ["checked", "fast"] {
                let program = load(&text, "t.gxb").unwrap();
                let err = run(&program, mode, &mut Vec::new()).unwrap_err();
                assert_eq!(err.message, "invalid character code", "{op} {bad} {mode}");
            }
        }
    }
}

#[test]
fn accepts_loops_and_calls() {
    let text = document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 3, "code": [
            ["LOAD_CONST", [0, 0]],
            ["LOAD_CONST", [1, 0]],
            ["MOVE", [2, 1]], ["CALL", ["f", 2, 1, 2]], ["ADD_INT", [0, 0, 2]],
            ["INC_JUMP_IF_LT_INT_K", [1, 5, 2]],
            ["PRINTLN", 0], ["HALT", null]]},
        "f": {"params": ["x"], "registers": 2, "code": [
            ["GET_GLOBAL", [1, "g"]], ["MUL_INT", [1, 0, 0]], ["RETURN", 1]]}
    }));
    accepted(&text);
    assert_eq!(run_both(&text), "30\n");
}

#[test]
fn accepts_recursion() {
    let text = document(json!({
        "<main>": {"params": [], "registers": 1, "code": [
            ["LOAD_CONST", [0, 20]], ["CALL", ["fib", 0, 1, 0]], ["PRINTLN", 0], ["HALT", null]]},
        "fib": {"params": ["n"], "registers": 3, "code": [
            ["JUMP_IF_GE_INT_K", [0, 2, 2]], ["RETURN", 0],
            ["SUB_INT_K", [1, 0, 1]], ["CALL", ["fib", 1, 1, 1]],
            ["SUB_INT_K", [2, 0, 2]], ["CALL", ["fib", 2, 1, 2]],
            ["ADD_INT", [1, 1, 2]], ["RETURN", 1]]}
    }));
    accepted(&text);
    assert_eq!(run_both(&text), "6765\n");
}

#[test]
fn unreachable_bad_code_is_fine() {
    // Never runs: after HALT, or in a function nobody calls.
    let text = document(json!({
        "<main>": {"params": [], "registers": 1, "code": [
            ["HALT", null], ["LOAD_CONST", [0, "s"]], ["ADD_INT", [0, 0, 0]]]},
        "unused": {"params": [], "registers": 1, "code": [["NEG_INT", [0, 0]], ["RETURN", 0]]}
    }));
    accepted(&text);
    assert_eq!(run_both(&text), "");
}

// ------------------------------------------------------------ verify: refused

/// A program that puts a value of type `value` into r0 and then runs `op`
/// on it (`op` uses r0 as every operand and r1 as its result).
fn typed_use(value: Json, op: Json) -> String {
    main_only(2, json!([["LOAD_CONST", [0, value]], ["LOAD_CONST", [1, 0]], op, ["HALT", null]]))
}

#[test]
fn refuses_wrong_operand_type_for_every_family() {
    // (instruction, a value of the right type, a value of a wrong type)
    let cases: Vec<(Json, Json, Json)> = vec![
        (json!(["ADD_INT", [1, 0, 0]]), json!(1), json!(1.5)),
        (json!(["SUB_INT", [1, 0, 0]]), json!(1), json!("s")),
        (json!(["MUL_INT", [1, 0, 0]]), json!(1), json!(true)),
        (json!(["DIV_INT", [1, 0, 0]]), json!(1), json!(null)),
        (json!(["MOD_INT", [1, 0, 0]]), json!(1), json!(2.0)),
        (json!(["ADD_INT_K", [1, 0, 1]]), json!(1), json!(1.5)),
        (json!(["DIV_INT_K", [1, 0, 3]]), json!(1), json!("s")),
        (json!(["NEG_INT", [1, 0]]), json!(1), json!(1.5)),
        (json!(["INT_TO_FLOAT", [1, 0]]), json!(1), json!(1.5)),
        (json!(["INT_TO_CHAR", [1, 0]]), json!(97), json!("a")),
        (json!(["CHAR_TO_STRING", [1, 0]]), json!(97), json!(1.5)),
        (json!(["ADD_FLOAT", [1, 0, 0]]), json!(1.5), json!(1)),
        (json!(["MOD_FLOAT", [1, 0, 0]]), json!(1.5), json!(false)),
        (json!(["ADD_FLOAT_K", [1, 0, 1.0]]), json!(1.5), json!(1)),
        (json!(["RDIV_FLOAT_K", [1, 0, 1.0]]), json!(1.5), json!("s")),
        (json!(["NEG_FLOAT", [1, 0]]), json!(1.5), json!(1)),
        (json!(["CONCAT", [1, 0, 0]]), json!("s"), json!(1)),
        (json!(["CONCAT_K", [1, 0, "x"]]), json!("s"), json!(1.5)),
        (json!(["LT_INT", [1, 0, 0]]), json!(1), json!(1.5)),
        (json!(["EQ_INT", [1, 0, 0]]), json!(1), json!(true)),
        (json!(["LE_FLOAT", [1, 0, 0]]), json!(1.5), json!(1)),
        (json!(["NE_FLOAT", [1, 0, 0]]), json!(1.5), json!("s")),
        (json!(["JUMP_IF_LT_INT", [0, 0, 3]]), json!(1), json!(1.5)),
        (json!(["JUMP_IF_NE_INT_K", [0, 1, 3]]), json!(1), json!("s")),
        (json!(["INC_JUMP_IF_LT_INT_K", [0, 1, 3]]), json!(1), json!(1.5)),
        (json!(["DEC_JUMP_IF_GE_INT", [0, 0, 3]]), json!(1), json!(true)),
        // Instructions that take any type but need it known exactly in the fast loop.
        (json!(["NOT", [1, 0]]), json!(true), json!(1)),
        (json!(["JUMP_IF_TRUE", [0, 3]]), json!(true), json!(1)),
        (json!(["JUMP_IF_FALSE", [0, 3]]), json!(false), json!("s")),
        (json!(["EQ", [1, 0, 0]]), json!("s"), json!(1)),
        (json!(["NE", [1, 0, 0]]), json!(true), json!(1.5)),
    ];
    for (op, good, bad) in cases {
        accepted(&typed_use(good, op.clone()));
        let text = typed_use(bad.clone(), op.clone());
        refused(&text);
        // The checked loop still runs it, with the old messages.
        let _ = run_both(&text);
    }
}

#[test]
fn refuses_undefined_register() {
    refused(&main_only(2, json!([["ADD_INT_K", [1, 0, 1]], ["HALT", null]])));
    refused(&main_only(2, json!([["PRINTLN", 0], ["HALT", null]])));
    // Set on one path only.
    refused(&main_only(
        2,
        json!([["LOAD_CONST", [1, true]], ["JUMP_IF_FALSE", [1, 3]], ["LOAD_CONST", [0, 1]],
               ["ADD_INT_K", [0, 0, 1]], ["HALT", null]]),
    ));
}

#[test]
fn refuses_type_that_differs_on_one_path() {
    let text = main_only(
        2,
        json!([["LOAD_CONST", [0, 1]], ["LOAD_CONST", [1, true]], ["JUMP_IF_FALSE", [1, 4]],
               ["LOAD_CONST", [0, 2.5]], ["ADD_INT_K", [0, 0, 1]], ["PRINTLN", 0], ["HALT", null]]),
    );
    refused(&text);
    assert_eq!(run_both(&text), "Runtime error: Operator 'ADD_INT_K' cannot be applied to float\n");
    // A loop that changes the type on its second round.
    refused(&main_only(
        2,
        json!([["LOAD_CONST", [0, 1]], ["ADD_INT_K", [1, 0, 1]], ["LOAD_CONST", [0, "s"]], ["JUMP", 1]]),
    ));
}

#[test]
fn refuses_print_of_unknown_type() {
    refused(&main_only(
        2,
        json!([["LOAD_CONST", [1, true]], ["LOAD_CONST", [0, 1]], ["JUMP_IF_FALSE", [1, 4]],
               ["LOAD_CONST", [0, "s"]], ["PRINTLN", 0], ["HALT", null]]),
    ));
}

#[test]
fn refuses_parameter_type_mismatch() {
    let text = document(json!({
        "<main>": {"params": [], "registers": 1, "code": [
            ["LOAD_CONST", [0, 1]], ["CALL", ["f", 0, 1, null]],
            ["LOAD_CONST", [0, "s"]], ["CALL", ["f", 0, 1, null]], ["HALT", null]]},
        "f": {"params": ["x"], "registers": 1, "code": [["NEG_INT", [0, 0]], ["RETURN", null]]}
    }));
    refused(&text);
    assert_eq!(run_both(&text), "Runtime error: Operator 'NEG_INT' cannot be applied to string\n");
}

#[test]
fn refuses_return_type_mismatch() {
    // f returns an int or a string; the caller adds 1 to the result.
    let text = document(json!({
        "<main>": {"params": [], "registers": 2, "code": [
            ["LOAD_CONST", [0, false]], ["CALL", ["f", 0, 1, 1]], ["ADD_INT_K", [1, 1, 1]],
            ["PRINTLN", 1], ["HALT", null]]},
        "f": {"params": ["b"], "registers": 2, "code": [
            ["JUMP_IF_TRUE", [0, 3]], ["LOAD_CONST", [1, "s"]], ["RETURN", 1],
            ["LOAD_CONST", [1, 1]], ["RETURN", 1]]}
    }));
    refused(&text);
    assert_eq!(run_both(&text), "Runtime error: Operator 'ADD_INT_K' cannot be applied to string\n");
    // A void function's "result" is nothing, not an int.
    refused(&document(json!({
        "<main>": {"params": [], "registers": 1, "code": [
            ["CALL", ["v", 0, 0, 0]], ["NEG_INT", [0, 0]], ["HALT", null]]},
        "v": {"params": [], "registers": 0, "code": [["RETURN", null]]}
    })));
}

#[test]
fn refuses_global_changed_by_a_call() {
    // <main> keeps g as an int, but f stores a string in it.
    let text = document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 2, "code": [
            ["LOAD_CONST", [0, 1]], ["CALL", ["f", 1, 0, null]], ["ADD_INT_K", [0, 0, 1]],
            ["HALT", null]]},
        "f": {"params": [], "registers": 1, "code": [
            ["LOAD_CONST", [0, "s"]], ["SET_GLOBAL", ["g", 0]], ["RETURN", null]]}
    }));
    refused(&text);
    assert_eq!(run_both(&text), "Runtime error: Operator 'ADD_INT_K' cannot be applied to string\n");
    // ... and a function that reads it as an int after another function changed it.
    refused(&document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 2, "code": [
            ["LOAD_CONST", [0, 1]], ["CALL", ["set", 1, 0, null]], ["CALL", ["use", 1, 0, null]],
            ["HALT", null]]},
        "set": {"params": [], "registers": 1, "code": [
            ["LOAD_CONST", [0, 1.5]], ["SET_GLOBAL", ["g", 0]], ["RETURN", null]]},
        "use": {"params": [], "registers": 1, "code": [
            ["GET_GLOBAL", [0, "g"]], ["NEG_INT", [0, 0]], ["RETURN", null]]}
    })));
}

#[test]
fn refuses_reading_a_global_that_may_be_unset() {
    // f reads g before <main> sets it: the fast loop has no "unset" value.
    let text = document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 2, "code": [
            ["CALL", ["f", 1, 0, null]], ["LOAD_CONST", [0, 1]], ["HALT", null]]},
        "f": {"params": [], "registers": 1, "code": [["GET_GLOBAL", [0, "g"]], ["RETURN", null]]}
    }));
    refused(&text);
    assert_eq!(run_both(&text), "Runtime error: Undefined global variable 'g'\n");
    // A function that stores an unset register in a global.
    refused(&document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 2, "code": [
            ["LOAD_CONST", [0, 1]], ["CALL", ["f", 1, 0, null]], ["CALL", ["h", 1, 0, null]],
            ["HALT", null]]},
        "f": {"params": [], "registers": 2, "code": [["SET_GLOBAL", ["g", 1]], ["RETURN", null]]},
        "h": {"params": [], "registers": 1, "code": [["GET_GLOBAL", [0, "g"]], ["PRINTLN", 0], ["RETURN", null]]}
    })));
}

#[test]
fn refuses_call_into_main_and_window_over_globals() {
    let into_main = document(json!({
        "<main>": {"params": [], "registers": 1, "code": [
            ["LOAD_CONST", [0, 1]], ["JUMP_IF_GT_INT_K", [0, 5, 4]], ["CALL", ["f", 0, 0, null]],
            ["HALT", null], ["HALT", null]]},
        "f": {"params": [], "registers": 0, "code": [["CALL", ["<main>", 0, 0, null]], ["RETURN", null]]}
    }));
    refused(&into_main);
    let _ = run_both(&into_main);
    let over_globals = document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 2, "code": [
            ["LOAD_CONST", [0, 5]], ["CALL", ["f", 0, 1, 1]], ["ADD_INT_K", [1, 1, 1]],
            ["PRINTLN", 1], ["HALT", null]]},
        "f": {"params": ["a"], "registers": 1, "code": [
            ["SET_GLOBAL", ["g", 0]], ["MUL_INT_K", [0, 0, 2]], ["RETURN", 0]]}
    }));
    refused(&over_globals);
    assert_eq!(run_both(&over_globals), "11\n");
}

#[test]
fn refuses_registers_clobbered_by_a_call() {
    // r1 is inside the called function's window, so it is unknown afterwards.
    refused(&document(json!({
        "<main>": {"params": [], "registers": 2, "code": [
            ["LOAD_CONST", [1, 1]], ["CALL", ["f", 0, 0, null]], ["NEG_INT", [0, 1]], ["HALT", null]]},
        "f": {"params": [], "registers": 2, "code": [
            ["LOAD_CONST", [1, "s"]], ["RETURN", null]]}
    })));
}

#[test]
#[cfg_attr(miri, ignore)] // slow under Miri
fn refuses_huge_programs() {
    // More work than MAX_WORK: runs checked.
    let code: Vec<Json> = (0..2000).map(|_| json!(["LOAD_CONST", [0, 1]])).collect();
    let mut code = code;
    code.push(json!(["HALT", null]));
    let text = main_only(20_000, Json::Array(code));
    refused(&text);
    assert_eq!(run_both(&text), "");
}

// ------------------------------------------------------------ loader: malformed

#[test]
fn malformed_instructions_fail_when_reached() {
    let cases = [
        (json!([["PRINTLN", 5], ["HALT", null]]), "Invalid register 5 in [\"PRINTLN\",5]"),
        (json!([["MOVE", [0, 2]], ["HALT", null]]), "Invalid register 2 in [\"MOVE\",[0,2]]"),
        (json!([["JUMP", 7], ["HALT", null]]), "Invalid jump target: 7"),
        (json!([["JUMP", -1], ["HALT", null]]), "Invalid jump target: -1"),
        (json!([["JUMP_IF_LT_INT_K", [0, 1, 99]], ["HALT", null]]), "Invalid jump target: 99"),
        (json!([["ADD_INT", [0, 0]], ["HALT", null]]), "Invalid instruction: [\"ADD_INT\",[0,0]]"),
        (json!([["PUSH", 1], ["HALT", null]]), "Unknown instruction: PUSH"),
        (json!([["CALL", ["nope", 0, 0, null]], ["HALT", null]]), "Unknown function 'nope'"),
        (json!([["GET_GLOBAL", [0, "nope"]], ["HALT", null]]), "Undefined global variable 'nope'"),
        (json!([["LOAD_CONST", [0, 9223372036854775808u64]], ["HALT", null]]), "integer overflow"),
        (json!([["LOAD_CONST", [0, [1]]], ["HALT", null]]), "Invalid LOAD_CONST value: [1]"),
        (json!([["DIV_INT_K", [0, 0, 0]], ["HALT", null]]), "division by zero"),
        (json!([["DIV_FLOAT_K", [0, 0, 0.0]], ["HALT", null]]), "division by zero"),
        (json!([["ERROR", "boom"], ["HALT", null]]), "boom"),
        (json!([["LOAD_CONST", [0, 1]]]), "Instruction pointer out of range in '<main>': 1"),
        (json!([7, ["HALT", null]]), "Invalid instruction: 7"),
    ];
    for (code, message) in cases {
        let text = main_only(2, code);
        let out = run_both(&text);
        assert!(out.starts_with("Runtime error: ") && out.contains(message), "{} -> {}", text, out);
    }
}

#[test]
fn malformed_calls_fail_when_reached() {
    let text = document(json!({
        "<main>": {"params": [], "registers": 2, "code": [
            ["LOAD_CONST", [0, 1]], ["JUMP_IF_EQ_INT_K", [0, 1, 3]], ["CALL", ["f", 0, 2, null]],
            ["CALL", ["f", 1, 1, null]], ["CALL", ["f", 2, 1, null]], ["HALT", null]]},
        "f": {"params": ["a"], "registers": 1, "code": [["RETURN", null]]}
    }));
    // The first two calls are fine or skipped; the window of the third does not fit.
    assert_eq!(run_both(&text), "Runtime error: Invalid CALL argument: [\"f\",2,1,null]\n");
    let arity = document(json!({
        "<main>": {"params": [], "registers": 2, "code": [["CALL", ["f", 0, 2, null]], ["HALT", null]]},
        "f": {"params": ["a"], "registers": 1, "code": [["RETURN", null]]}
    }));
    assert_eq!(run_both(&arity), "Runtime error: Function 'f' expected 1 argument(s), got 2\n");
}

#[test]
fn malformed_files_are_refused() {
    assert!(load("not json", "x.gxb").err().unwrap().contains("is not a valid .gxb file"));
    let old = json!({"format": "gxb", "version": 3, "functions": {}}).to_string();
    assert_eq!(
        load(&old, "x.gxb").err().unwrap(),
        format!("'x.gxb' has bytecode version 3, but this GVM runs version {}; build it again", BYTECODE_VERSION)
    );
    assert!(load(&document(json!({})), "x").is_err());
    let too_many = document(json!({"<main>": {"params": [], "registers": 70000, "code": []}}));
    assert!(load(&too_many, "x").err().unwrap().contains("too many registers"));
    let params = document(json!({"<main>": {"params": [], "registers": 1, "code": []},
                                 "f": {"params": ["a", "b"], "registers": 1, "code": []}}));
    assert!(load(&params, "x").is_err());
    let globals = document(json!({"<main>": {"params": [], "globals": 3, "locals": ["a"], "registers": 5, "code": []}}));
    assert!(load(&globals, "x").is_err());
}

// ------------------------------------------------------------ interpreter

#[test]
fn runs_arithmetic_and_errors() {
    let run_main = |code: Json| run_both(&main_only(3, code));
    assert_eq!(
        run_main(json!([["LOAD_CONST", [0, 7]], ["LOAD_CONST", [1, -2]], ["DIV_INT", [2, 0, 1]], ["PRINTLN", 2],
                        ["MOD_INT", [2, 0, 1]], ["PRINTLN", 2], ["HALT", null]])),
        "-3\n1\n"
    );
    assert_eq!(
        run_main(json!([["LOAD_CONST", [0, 9223372036854775807i64]], ["ADD_INT_K", [0, 0, 1]], ["HALT", null]])),
        "Runtime error: integer overflow\n"
    );
    assert_eq!(
        run_main(json!([["LOAD_CONST", [0, -9223372036854775807i64]], ["SUB_INT_K", [0, 0, 1]],
                        ["LOAD_CONST", [1, -1]], ["MOD_INT", [2, 0, 1]], ["PRINTLN", 2],
                        ["DIV_INT", [2, 0, 1]], ["HALT", null]])),
        "0\nRuntime error: integer overflow\n"
    );
    assert_eq!(
        run_main(json!([["LOAD_CONST", [0, 1]], ["LOAD_CONST", [1, 0]], ["MOD_INT", [2, 0, 1]], ["HALT", null]])),
        "Runtime error: division by zero\n"
    );
    assert_eq!(
        run_main(json!([["LOAD_CONST", [0, 1.0]], ["LOAD_CONST", [1, 0.0]], ["RDIV_FLOAT_K", [2, 1, 2.0]], ["HALT", null]])),
        "Runtime error: division by zero\n"
    );
    assert_eq!(
        run_main(json!([["LOAD_CONST", [0, -7.5]], ["LOAD_CONST", [1, 2.0]], ["MOD_FLOAT", [2, 0, 1]], ["PRINTLN", 2],
                        ["DIV_FLOAT_K", [2, 0, 2.0]], ["MUL_FLOAT_K", [2, 2, 2.0]], ["PRINTLN", 2],
                        ["LOAD_CONST", [2, 1e300]], ["MUL_FLOAT", [2, 2, 2]], ["PRINTLN", 2],
                        ["SUB_FLOAT", [2, 2, 2]], ["PRINTLN", 2], ["EQ_FLOAT", [2, 2, 2]], ["PRINTLN", 2], ["HALT", null]])),
        "0.5\n-7.5\ninf\nnan\nfalse\n"
    );
    assert_eq!(
        run_main(json!([["LOAD_CONST", [0, null]], ["PRINTLN", 0], ["LOAD_CONST", [1, true]], ["PRINT", 1],
                        ["PRINTLN_EMPTY", null], ["HALT", null]])),
        "None\ntrue\n"
    );
}

#[test]
fn float_constants_are_read_exactly() {
    // serde_json's default float parser can be one step off in the last digit.
    let text = main_only(1, json!([["LOAD_CONST", [0, -0.0025078369905956114]], ["PRINTLN", 0], ["HALT", null]]));
    assert_eq!(run_both(&text), "-0.0025078369905956114\n");
    let text = main_only(1, json!([["LOAD_CONST", [0, 1.0]], ["DIV_FLOAT_K", [0, 0, 3.0]], ["PRINTLN", 0], ["HALT", null]]));
    assert_eq!(run_both(&text), "0.3333333333333333\n");
}

#[test]
fn runs_counting_loops() {
    let text = main_only(
        3,
        json!([["LOAD_CONST", [0, 0]], ["LOAD_CONST", [1, 0]], ["LOAD_CONST", [2, 10]],
               ["ADD_INT", [0, 0, 1]], ["INC_JUMP_IF_LT_INT", [1, 2, 3]],
               ["ADD_INT", [0, 0, 1]], ["DEC_JUMP_IF_GE_INT_K", [1, 5, 5]],
               ["PRINTLN", 0], ["PRINTLN", 1], ["HALT", null]]),
    );
    accepted(&text);
    // Adds 0..9, then 10, then 9, 8, 7, 6, 5; the counter ends at 4.
    assert_eq!(run_both(&text), format!("{}\n4\n", 45 + 10 + 9 + 8 + 7 + 6 + 5));
}

#[test]
fn call_depth_limit() {
    let text = document(json!({
        "<main>": {"params": [], "registers": 1, "code": [
            ["LOAD_CONST", [0, 0]], ["CALL", ["f", 0, 1, null]], ["HALT", null]]},
        "f": {"params": ["n"], "registers": 2, "code": [
            ["JUMP_IF_NE_INT_K", [0, 997, 2]], ["PRINTLN", 0],
            ["ADD_INT_K", [1, 0, 1]], ["CALL", ["f", 1, 1, null]], ["RETURN", null]]}
    }));
    accepted(&text);
    // Frame 999 (n = 998) is the last that fits; the call from there fails.
    assert_eq!(run_both(&text), "997\nRuntime error: maximum call depth exceeded\n");
}

#[test]
fn strings_move_return_and_compare() {
    let text = document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 4, "code": [
            ["LOAD_CONST", [0, ""]],
            ["LOAD_CONST", [1, "ab"]], ["CALL", ["twice", 1, 1, 1]], ["PRINTLN", 1],
            ["MOVE", [2, 1]], ["CONCAT_K", [2, 2, "!"]], ["PRINTLN", 1], ["PRINTLN", 2],
            ["CONCAT", [2, 2, 2]], ["PRINTLN", 2],
            ["CALL", ["keep", 3, 0, null]], ["PRINTLN", 0],
            ["LOAD_CONST", [3, "abab"]], ["EQ", [3, 3, 1]], ["PRINTLN", 3], ["HALT", null]]},
        "twice": {"params": ["s"], "registers": 2, "code": [["CONCAT", [1, 0, 0]], ["RETURN", 1]]},
        "keep": {"params": [], "registers": 1, "code": [
            ["LOAD_CONST", [0, "kept"]], ["SET_GLOBAL", ["g", 0]], ["GET_GLOBAL", [0, "g"]],
            ["CONCAT_K", [0, 0, "?"]], ["PRINTLN", 0], ["RETURN", null]]}
    }));
    accepted(&text);
    assert_eq!(run_both(&text), "abab\nabab\nabab!\nabab!abab!\nkept?\nkept\ntrue\n");
}

#[test]
fn mixed_type_register_is_copied_whole() {
    // r0 is an int or a string; MOVE and RETURN of it must keep both kinds.
    let text = document(json!({
        "<main>": {"params": [], "registers": 3, "code": [
            ["LOAD_CONST", [0, true]], ["CALL", ["pick", 0, 1, 1]], ["MOVE", [2, 1]],
            ["LOAD_CONST", [0, false]], ["CALL", ["pick", 0, 1, 1]], ["HALT", null]]},
        "pick": {"params": ["b"], "registers": 2, "code": [
            ["JUMP_IF_TRUE", [0, 3]], ["LOAD_CONST", [1, 5]], ["RETURN", 1],
            ["LOAD_CONST", [1, "s"]], ["RETURN", 1]]}
    }));
    accepted(&text);
    assert_eq!(run_both(&text), "");
}

#[test]
fn closed_output_stops_quietly() {
    struct Closed;
    impl std::io::Write for Closed {
        fn write(&mut self, _: &[u8]) -> std::io::Result<usize> {
            Err(std::io::ErrorKind::BrokenPipe.into())
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }
    let p = program(&main_only(1, json!([["LOAD_CONST", [0, 1]], ["PRINTLN", 0], ["NEG_INT", [0, 0]], ["HALT", null]])));
    for mode in ["", "checked"] {
        assert_eq!(run(&p, mode, &mut Closed), Ok(()));
    }
}

// ------------------------------------------------------------ memory

/// Runs a program in both loops and checks that every allocation made while
/// loading and running it is freed again, and that the most memory in use
/// stays below `peak_limit` bytes.
fn check_memory(text: &str, peak_limit: isize) {
    for mode in ["", "checked"] {
        let before = live();
        PEAK.with(|p| p.set(before.1));
        {
            let p = program(text);
            let mut out = Vec::new();
            run(&p, mode, &mut out).unwrap();
        }
        assert_eq!(live(), before, "leak in mode {:?}", mode);
        let peak = PEAK.with(|p| p.get()) - before.1;
        assert!(peak < peak_limit, "mode {:?} used {} bytes", mode, peak);
    }
}

#[test]
fn strings_are_freed() {
    // A function builds a 10 kB string 2000 times; each is freed when the
    // next call starts (or when the function returns).
    // (Fewer rounds under Miri, which is slow.)
    let rounds = if cfg!(miri) { 20 } else { 1000 };
    let text = document(json!({
        "<main>": {"params": [], "registers": 3, "code": [
            ["LOAD_CONST", [0, 0]],
            ["CALL", ["build", 1, 0, 1]], ["CALL", ["build", 2, 0, null]],
            ["INC_JUMP_IF_LT_INT_K", [0, rounds, 1]],
            ["PRINTLN", 1], ["HALT", null]]},
        "build": {"params": [], "registers": 2, "code": [
            ["LOAD_CONST", [0, ""]], ["LOAD_CONST", [1, 0]],
            ["CONCAT_K", [0, 0, "0123456789"]], ["INC_JUMP_IF_LT_INT_K", [1, rounds, 2]],
            ["MOVE", [1, 0]], ["RETURN", 0]]}
    }));
    accepted(&text);
    // Much less than the 20 MB that 2000 kept strings would take.
    check_memory(&text, 400_000);
}

#[test]
fn shared_strings_stay_alive_and_are_freed() {
    // The same string in a global, a local, a parameter and a result.
    let text = document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 4, "code": [
            ["LOAD_CONST", [0, "x"]], ["CONCAT_K", [0, 0, "y"]], ["MOVE", [1, 0]],
            ["MOVE", [2, 1]], ["CALL", ["id", 2, 1, 3]], ["CONCAT_K", [0, 0, "z"]],
            ["CALL", ["swap", 4, 0, null]],
            ["PRINTLN", 0], ["PRINTLN", 1], ["PRINTLN", 3], ["HALT", null]]},
        "id": {"params": ["s"], "registers": 2, "code": [["MOVE", [1, 0]], ["RETURN", 0]]},
        "swap": {"params": [], "registers": 2, "code": [
            ["GET_GLOBAL", [0, "g"]], ["MOVE", [1, 0]], ["CONCAT", [1, 1, 0]],
            ["SET_GLOBAL", ["g", 1]], ["RETURN", null]]}
    }));
    accepted(&text);
    assert_eq!(run_both(&text), "xyzxyz\nxy\nxy\n");
    check_memory(&text, 100_000);
}

#[test]
fn errors_free_everything() {
    let text = document(json!({
        "<main>": {"params": [], "registers": 1, "code": [
            ["LOAD_CONST", [0, "s"]], ["CALL", ["f", 0, 1, null]], ["HALT", null]]},
        "f": {"params": ["s"], "registers": 2, "code": [
            ["CONCAT", [1, 0, 0]], ["CALL", ["f", 1, 1, null]], ["RETURN", null]]}
    }));
    for mode in ["", "checked"] {
        let before = live();
        {
            let p = program(&text);
            let (_, result) = run_mode(&p, mode, u64::MAX);
            assert!(result.unwrap_err().message.contains("string too long") || mode.is_empty());
        }
        assert_eq!(live(), before, "leak after an error in mode {:?}", mode);
    }
}

// ------------------------------------------------------------ compiler output

fn seeds() -> Vec<(String, Json)> {
    let all: Json = serde_json::from_str(include_str!("fuzz_seeds.json")).unwrap();
    all.as_array()
        .unwrap()
        .iter()
        .filter(|s| s["program"]["version"] == json!(BYTECODE_VERSION))
        .map(|s| (s["name"].as_str().unwrap().to_string(), s["program"].clone()))
        .collect()
}

#[test]
#[cfg_attr(miri, ignore)] // slow under Miri
fn compiler_output_uses_the_fast_loop() {
    let seeds = seeds();
    assert!(seeds.len() > 20, "gvm/src/fuzz_seeds.json is out of date: run tests/make_gvm_fuzz_seeds.py");
    for (name, doc) in seeds {
        let p = program(&doc.to_string());
        assert!(is_fast(&p), "{} is not proven well typed", name);
        let checked = run_mode(&p, "checked", 50_000_000);
        let fast = run_mode(&p, "fast", 50_000_000);
        assert_eq!(checked, fast, "{}", name);
    }
}

// ------------------------------------------------------------ fuzzing

/// xorshift64*: a small random number generator, so the test needs no crate.
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }
    fn below(&mut self, n: usize) -> usize {
        (self.next() % n.max(1) as u64) as usize
    }
}

const OPS: &[&str] = &[
    "MOVE", "LOAD_CONST", "GET_GLOBAL", "SET_GLOBAL", "ADD_INT", "SUB_INT", "MUL_INT", "DIV_INT", "MOD_INT",
    "ADD_INT_K", "SUB_INT_K", "MUL_INT_K", "DIV_INT_K", "MOD_INT_K", "NEG_INT", "ADD_FLOAT", "SUB_FLOAT",
    "MUL_FLOAT", "DIV_FLOAT", "MOD_FLOAT", "ADD_FLOAT_K", "SUB_FLOAT_K", "MUL_FLOAT_K", "DIV_FLOAT_K",
    "RSUB_FLOAT_K", "RDIV_FLOAT_K", "NEG_FLOAT", "INT_TO_FLOAT", "INT_TO_CHAR", "CHAR_TO_STRING", "CONCAT", "CONCAT_K", "NOT", "LT_INT",
    "LE_INT", "EQ_INT", "NE_INT", "LT_FLOAT", "LE_FLOAT", "EQ_FLOAT", "NE_FLOAT", "EQ", "NE", "JUMP",
    "JUMP_IF_TRUE", "JUMP_IF_FALSE", "JUMP_IF_LT_INT", "JUMP_IF_LE_INT", "JUMP_IF_EQ_INT", "JUMP_IF_NE_INT",
    "JUMP_IF_LT_INT_K", "JUMP_IF_LE_INT_K", "JUMP_IF_GT_INT_K", "JUMP_IF_GE_INT_K", "JUMP_IF_EQ_INT_K",
    "JUMP_IF_NE_INT_K", "INC_JUMP_IF_LT_INT_K", "INC_JUMP_IF_LE_INT_K", "DEC_JUMP_IF_GT_INT_K",
    "DEC_JUMP_IF_GE_INT_K", "INC_JUMP_IF_LT_INT", "INC_JUMP_IF_LE_INT", "DEC_JUMP_IF_GT_INT",
    "DEC_JUMP_IF_GE_INT", "CALL", "RETURN", "PRINT", "PRINTLN", "PRINTLN_EMPTY", "HALT", "ERROR",
    "ARR_NEW", "ARR_LIT", "ARR_GET_INT", "ARR_GET_FLOAT", "ARR_GET_BOOL", "ARR_GET_STR", "ARR_GET_ARR",
    "ARR_SET", "ARR_LEN", "ARR_PUSH", "ARR_POP_INT", "ARR_POP_FLOAT", "ARR_POP_BOOL", "ARR_POP_STR",
    "ARR_POP_ARR", "OBJ_NEW", "OBJ_NULL", "OBJ_GET_INT", "OBJ_GET_FLOAT", "OBJ_GET_BOOL", "OBJ_GET_STR",
    "OBJ_GET_REF", "OBJ_SET", "OBJ_CHECK",
];

/// A random value for an argument slot: mostly small register numbers and
/// jump targets, sometimes edge cases.
fn random_value(rng: &mut Rng, registers: usize, length: usize, names: &[String]) -> Json {
    match rng.below(14) {
        0..=4 => json!(rng.below(registers + 1)),
        5 | 6 => json!(rng.below(length + 2)),
        7 => json!([0i64, -1, 1, 2, i64::MAX, i64::MIN, 65535, 65534][rng.below(8)]),
        8 => json!([0.0, -0.0, 1.5, -2.5, 1e308, 1e-320][rng.below(6)]),
        9 => json!(["", "ab", "x", "int", "string", "int[]", "float[][]"][rng.below(7)]),
        10 => json!([true, false][rng.below(2)]),
        11 => Json::Null,
        12 => json!(names[rng.below(names.len())]),
        _ => json!(u64::MAX),
    }
}

/// Changes one thing in a program.
fn mutate(rng: &mut Rng, doc: &mut Json) {
    let functions = doc["functions"].as_object_mut().unwrap();
    let names: Vec<String> = functions.keys().cloned().chain(["g".to_string(), "nope".into()]).collect();
    let globals: Vec<String> = functions["<main>"]["locals"]
        .as_array()
        .map(|l| l.iter().filter_map(|n| n.as_str().map(String::from)).collect())
        .unwrap_or_default();
    let mut names = names;
    names.extend(globals);
    let keys: Vec<String> = functions.keys().cloned().collect();
    let key = &keys[rng.below(keys.len())];
    let f = functions.get_mut(key).unwrap();
    let registers = f["registers"].as_u64().unwrap_or(1) as usize;
    let code = f["code"].as_array_mut().unwrap();
    let length = code.len();
    match rng.below(12) {
        // Change one argument value.
        0..=4 if length > 0 => {
            let i = rng.below(length);
            let v = random_value(rng, registers, length, &names);
            if let Some(instr) = code[i].as_array_mut().filter(|a| a.len() == 2) {
                match instr[1].as_array_mut() {
                    Some(args) if !args.is_empty() => {
                        let j = rng.below(args.len());
                        args[j] = v;
                    }
                    _ => instr[1] = v,
                }
            }
        }
        // Change an instruction's name, keeping its arguments.
        5 | 6 if length > 0 => {
            let i = rng.below(length);
            if let Some(instr) = code[i].as_array_mut().filter(|a| a.len() == 2) {
                instr[0] = json!(OPS[rng.below(OPS.len())]);
            }
        }
        // Delete, copy or swap instructions.
        7 if length > 1 => {
            code.remove(rng.below(length));
        }
        8 if length > 0 => {
            let i = rng.below(length);
            let copy = code[i].clone();
            code.insert(rng.below(length + 1), copy);
        }
        9 if length > 1 => {
            let (i, j) = (rng.below(length), rng.below(length));
            code.swap(i, j);
        }
        // Change the function's shape.
        10 => {
            f["registers"] = json!([0, 1, 2, registers.saturating_sub(1), registers + 1][rng.below(5)]);
        }
        _ => {
            if key == "<main>" {
                let g = f["globals"].as_u64().unwrap_or(0);
                f["globals"] = json!([0, g.saturating_sub(1), g + 1][rng.below(3)]);
            } else if let Some(params) = f["params"].as_array_mut() {
                if params.is_empty() || rng.below(2) == 0 {
                    params.push(json!("extra"));
                } else {
                    params.pop();
                }
            }
        }
    }
}

#[test]
fn fuzz_mutated_compiler_output() {
    let seeds = seeds();
    let rounds: usize = std::env::var("GVM_FUZZ_ROUNDS").ok().and_then(|n| n.parse().ok()).unwrap_or(if cfg!(miri) { 40 } else { 30_000 });
    let seed: u64 = std::env::var("GVM_FUZZ_SEED").ok().and_then(|n| n.parse().ok()).unwrap_or(1);
    let mut rng = Rng(0x9E37_79B9_7F4A_7C15 ^ seed.wrapping_mul(0x1000_0000_01B3));
    let (mut fast_runs, mut loaded) = (0, 0);
    for round in 0..rounds {
        let (name, seed) = &seeds[round % seeds.len()];
        let mut doc = seed.clone();
        for _ in 0..1 + rng.below(8) {
            mutate(&mut rng, &mut doc);
        }
        let text = doc.to_string();
        let outcome = std::panic::catch_unwind(|| {
            let Ok(p) = load(&text, "fuzz.gxb") else { return (false, false) };
            let fast = is_fast(&p);
            let checked = run_mode(&p, "checked", 20_000);
            if fast {
                let result = run_mode(&p, "fast", 20_000);
                assert_eq!(checked, result, "the loops differ");
            }
            (true, fast)
        });
        match outcome {
            Ok((l, f)) => {
                loaded += l as usize;
                fast_runs += f as usize;
            }
            Err(_) => panic!("round {} (from {}) failed for:\n{}", round, name, text),
        }
    }
    eprintln!("fuzz: {} rounds, {} loaded, {} ran in both loops", rounds, loaded, fast_runs);
    assert!(fast_runs > rounds / 10 || cfg!(miri), "too few mutated programs pass verify to test the fast loop");
}

/// The library API: output so far, then the error with its place, help
/// and calls (from the line tables).
#[test]
fn run_bytecode_reports_the_place() {
    let text = json!({"format": "gxb", "version": BYTECODE_VERSION, "source": "prog.gx", "functions": {
        "<main>": {"params": [], "locals": [], "registers": 3, "code": [
            ["LOAD_CONST", [0, "before"]], ["PRINTLN", 0],
            ["LOAD_CONST", [1, 10]], ["LOAD_CONST", [2, 0]],
            ["CALL", ["avg", 1, 2, 0]], ["PRINTLN", 0], ["HALT", null]],
         "lines": [[4, 7, 9, 18]]},
        "avg": {"params": ["total", "count"], "locals": ["total", "count"], "registers": 3, "code": [
            ["DIV_INT", [2, 0, 1]], ["RETURN", 2]],
         "lines": [[0, 2, 12, 13, {"zero": [2, 20, 5, "count"]}]]}}})
    .to_string();
    let mut out = Vec::new();
    let info = crate::run_bytecode(&text, &mut out).unwrap_err();
    assert_eq!(String::from_utf8(out).unwrap(), "before\n");
    assert_eq!(info.message, "division by zero");
    assert_eq!((info.line, info.col, info.len), (Some(2), Some(20), Some(5)));
    assert_eq!(info.label.as_deref(), Some("this is 0"));
    assert_eq!(info.help.as_deref(), Some("check that `count` is not 0 before dividing"));
    assert_eq!(info.plain(), "division by zero at prog.gx:2:20");
    assert_eq!(info.stack.len(), 1);
    assert_eq!((info.stack[0].function.as_str(), info.stack[0].line, info.stack[0].col), ("main", 7, 9));

    // A file that does not load is an error without a place.
    let info = crate::run_bytecode("not json", &mut Vec::new()).unwrap_err();
    assert_eq!((info.message.as_str(), info.line), ("'<input>' is not a valid .gxb file", None));
    // A program that works.
    let mut out = Vec::new();
    crate::run_bytecode(&main_only(1, json!([["LOAD_CONST", [0, 1.5]], ["PRINTLN", 0], ["HALT", null]])), &mut out)
        .unwrap();
    assert_eq!(out, b"1.5\n");
}

// ------------------------------------------------------------ builtins

#[test]
fn builtins_run_in_both_loops() {
    let text = main_only(
        4,
        json!([
            ["LOAD_CONST", [0, " Héllo "]], ["BUILTIN", ["strings.trim", 0, 1, 1]],
            ["BUILTIN", ["strings.upper", 1, 1, 2]], ["PRINTLN", 2],
            ["BUILTIN", ["strings.len", 1, 1, 2]], ["PRINTLN", 2],
            ["LOAD_CONST", [1, 2.0]], ["BUILTIN", ["math.sqrt", 1, 1, 3]], ["PRINTLN", 3],
            ["LOAD_CONST", [1, 2]], ["LOAD_CONST", [2, 62]], ["BUILTIN", ["math.pow", 1, 2, 3]], ["PRINTLN", 3],
            ["LOAD_CONST", [2, 63]], ["BUILTIN", ["math.pow", 1, 2, null]], ["HALT", null]
        ]),
    );
    assert!(is_fast(&program(&text)));
    assert_eq!(run_both(&text), "HÉLLO\n5\n1.4142135623730951\n4611686018427387904\nRuntime error: integer overflow\n");
}

#[test]
fn builtin_failures_have_their_messages() {
    let cases = [
        (json!([["LOAD_CONST", [0, "x1"]], ["BUILTIN", ["strings.to_int", 0, 1, 1]], ["HALT", null]]),
         "cannot turn \"x1\" into an int"),
        (json!([["LOAD_CONST", [0, "abc"]], ["LOAD_CONST", [1, 2]], ["LOAD_CONST", [2, 9]],
                ["BUILTIN", ["strings.substring", 0, 3, 3]], ["HALT", null]]),
         "substring(2, 9) is out of range for a string of length 3"),
        (json!([["LOAD_CONST", [0, "no/such/file.txt"]], ["BUILTIN", ["files.read", 0, 1, 1]], ["HALT", null]]),
         "cannot read \"no/such/file.txt\": file not found"),
    ];
    for (code, message) in cases {
        let out = run_both(&main_only(4, code));
        assert_eq!(out, format!("Runtime error: {message}\n"));
    }
}

// ------------------------------------------------------------ arrays

#[test]
fn arrays_run_in_both_loops() {
    let text = document(json!({
        "<main>": {"params": [], "locals": ["g"], "globals": 1, "registers": 8, "code": [
            ["ARR_LIT", [0, "int", 0, 0]],
            ["LOAD_CONST", [1, 3]], ["LOAD_CONST", [2, 4]], ["ARR_LIT", [3, "int", 1, 2]],
            ["ARR_PUSH", [3, 1]], ["PRINTLN", 3], ["ARR_LEN", [4, 3]], ["PRINTLN", 4],
            ["LOAD_CONST", [4, 1]], ["ARR_GET_INT", [5, 3, 4]], ["ADD_INT_K", [5, 5, 10]],
            ["ARR_SET", [3, 4, 5]], ["PRINTLN", 3], ["ARR_POP_INT", [5, 3]], ["PRINTLN", 5],
            ["MOVE", [0, 3]], ["CALL", ["grow", 7, 0, null]], ["PRINTLN", 3], ["EQ", [6, 0, 3]], ["PRINTLN", 6],
            ["LOAD_CONST", [1, 2]], ["ARR_NEW", [6, "string[]", 1]], ["PRINTLN", 6],
            ["LOAD_CONST", [2, "a\u{e9}"]], ["ARR_LIT", [7, "string", 2, 1]], ["ARR_PUSH", [7, 2]],
            ["LOAD_CONST", [4, 0]], ["ARR_SET", [6, 4, 7]], ["PRINTLN", 6],
            ["ARR_GET_ARR", [5, 6, 4]], ["ARR_POP_STR", [5, 5]], ["PRINTLN", 5], ["PRINTLN", 6],
            ["LOAD_CONST", [1, 2]], ["ARR_NEW", [5, "float", 1]], ["ARR_NEW", [7, "bool", 1]],
            ["PRINT", 5], ["PRINTLN", 7], ["HALT", null]]},
        "grow": {"params": [], "registers": 2, "code": [
            ["GET_GLOBAL", [0, "g"]], ["LOAD_CONST", [1, 99]], ["ARR_PUSH", [0, 1]], ["RETURN", null]]}
    }));
    accepted(&text);
    assert_eq!(
        run_both(&text),
        "[3, 4, 3]\n3\n[3, 14, 3]\n3\n[3, 14, 99]\ntrue\n[[], []]\n[[\"a\u{e9}\", \"a\u{e9}\"], []]\na\u{e9}\n[[\"a\u{e9}\"], []]\n[0.0, 0.0][false, false]\n"
    );
}

#[test]
fn array_errors_are_the_same_in_both_loops() {
    let cases = [
        (json!([["LOAD_CONST", [0, 2]], ["ARR_NEW", [1, "int", 0]], ["ARR_GET_INT", [2, 1, 0]], ["HALT", null]]),
         "index 2 is out of bounds for length 2"),
        (json!([["LOAD_CONST", [0, -1]], ["ARR_NEW", [1, "int", 0]], ["HALT", null]]), "negative array size -1"),
        (json!([["LOAD_CONST", [0, 268435457]], ["ARR_NEW", [1, "int", 0]], ["HALT", null]]),
         "array size 268435457 is too big (at most 268435456)"),
        (json!([["ARR_LIT", [1, "bool", 0, 0]], ["ARR_POP_BOOL", [2, 1]], ["HALT", null]]), "pop() on an empty array"),
        // Kinds that do not match: only possible in hand-written bytecode.
        (json!([["ARR_LIT", [1, "int", 0, 0]], ["LOAD_CONST", [0, "s"]], ["ARR_PUSH", [1, 0]], ["HALT", null]]),
         "array element type mismatch in ARR_PUSH"),
        (json!([["LOAD_CONST", [0, 0]], ["ARR_NEW", [1, "float", 0]], ["ARR_GET_INT", [2, 1, 0]], ["HALT", null]]),
         "array element type mismatch in ARR_GET_INT"),
        (json!([["LOAD_CONST", [0, 1]], ["ARR_NEW", [1, "int", 0]], ["LOAD_CONST", [0, 0]],
                ["LOAD_CONST", [2, 1.5]], ["ARR_SET", [1, 0, 2]], ["HALT", null]]),
         "array element type mismatch in ARR_SET"),
    ];
    for (code, message) in cases {
        let text = main_only(3, code);
        accepted(&text);
        let out = run_both(&text);
        assert_eq!(out, format!("Runtime error: {}\n", message), "{}", text);
    }
}

#[test]
fn malformed_builtins_fail_when_reached() {
    let cases = [
        (json!([["BUILTIN", ["math.nope", 0, 1, 1]], ["HALT", null]]), "Unknown builtin 'math.nope'"),
        (json!([["BUILTIN", ["math.sqrt", 0, 2, 1]], ["HALT", null]]), "Builtin 'math.sqrt' expected 1 argument(s), got 2"),
        (json!([["BUILTIN", ["math.sqrt", 2, 1, 0]], ["HALT", null]]), "Invalid BUILTIN argument"),
        (json!([["BUILTIN", ["files.write", 0, 2, 1]], ["HALT", null]]), "Builtin 'files.write' returns nothing"),
    ];
    for (code, message) in cases {
        let out = run_both(&main_only(2, code));
        assert!(out.starts_with("Runtime error: ") && out.contains(message), "{}", out);
    }
}

#[test]
fn array_instructions_are_checked() {
    // verify: the array operand must be an array, the index an int.
    refused(&main_only(2, json!([["LOAD_CONST", [0, 1]], ["ARR_LEN", [1, 0]], ["HALT", null]])));
    refused(&main_only(3, json!([["ARR_LIT", [0, "int", 0, 0]], ["LOAD_CONST", [1, 1.0]],
                                 ["ARR_GET_INT", [2, 0, 1]], ["HALT", null]])));
    refused(&main_only(2, json!([["LOAD_CONST", [0, 1.0]], ["ARR_LIT", [1, "int", 0, 1]], ["HALT", null]])));
    // The checked loop says what is wrong.
    let out = run_both(&main_only(2, json!([["LOAD_CONST", [0, 1]], ["ARR_LEN", [1, 0]], ["HALT", null]])));
    assert!(out.starts_with("Runtime error: ") && out.contains("ARR_LEN"), "{}", out);
    // Malformed: unknown element type, elements outside the window, wrong length.
    for code in [
        json!([["ARR_NEW", [0, "nope", 0]], ["HALT", null]]),
        json!([["ARR_NEW", [0, "int[", 0]], ["HALT", null]]),
        json!([["ARR_LIT", [0, "int", 1, 5]], ["HALT", null]]),
        json!([["ARR_LIT", [0, "int", 0]], ["HALT", null]]),
        json!([["ARR_SET", [0, 1]], ["HALT", null]]),
        json!([["ARR_POP_INT", 0], ["HALT", null]]),
    ] {
        let out = run_both(&main_only(2, code.clone()));
        assert!(out.starts_with("Runtime error: Invalid instruction"), "{} -> {}", code, out);
    }
}

#[test]
fn verify_checks_builtin_argument_types() {
    // An int where math.sqrt needs a float: only the checked loop runs it.
    let text = main_only(2, json!([["LOAD_CONST", [0, 2]], ["BUILTIN", ["math.sqrt", 0, 1, 1]], ["PRINTLN", 1], ["HALT", null]]));
    refused(&text);
    assert_eq!(run_both(&text), "Runtime error: Operator 'math.sqrt' cannot be applied to int\n");
    // The result type is known: a float, so ADD_FLOAT on it is fine.
    accepted(&main_only(2, json!([["LOAD_CONST", [0, 2.0]], ["BUILTIN", ["math.sqrt", 0, 1, 1]],
        ["ADD_FLOAT", [1, 1, 1]], ["PRINTLN", 1], ["HALT", null]])));
    refused(&main_only(2, json!([["LOAD_CONST", [0, 2.0]], ["BUILTIN", ["math.sqrt", 0, 1, 1]],
        ["ADD_INT", [1, 1, 1]], ["PRINTLN", 1], ["HALT", null]])));
}

#[test]
fn builtin_table_fits_every_engine() {
    for b in crate::builtins::BUILTINS {
        // The fast loop passes at most 3 arguments.
        assert!(b.params.len() <= 3, "{}", b.name);
        assert!(!b.params.contains(&crate::builtins::Ty::Void), "{}", b.name);
        #[cfg(feature = "native")]
        assert!(
            crate::native::jit::runtime_symbols().iter().any(|(name, _)| *name == b.symbol),
            "{} is missing from jit::runtime_symbols",
            b.symbol
        );
    }
}

#[test]
fn runtime_errors_name_the_module_file() {
    let text = json!({"format": "gxb", "version": BYTECODE_VERSION, "source": "main.gx", "functions": {
        "<main>": {"params": [], "registers": 2, "code": [["LOAD_CONST", [0, 1]], ["CALL", ["m.f", 0, 1, 1]], ["HALT", null]],
                   "lines": [[1, 3, 9, 6]]},
        "m.f": {"params": ["x"], "registers": 2, "code": [["DIV_INT_K", [1, 0, 0]], ["RETURN", 1]],
                "lines": [[0, 2, 12, 5, {"file": "m.gx", "inlined": [["<main>", 7, 1, 4, "other.gx"]]}]]}
    }})
    .to_string();
    let info = crate::run_bytecode(&text, &mut Vec::new()).unwrap_err();
    assert_eq!(info.file.as_deref(), Some("m.gx"));
    assert_eq!(info.plain(), "division by zero at m.gx:2:12");
    let files: Vec<Option<&str>> = info.stack.iter().map(|f| f.file.as_deref()).collect();
    // The inlined call is in other.gx; the real call in main.gx.
    assert_eq!(files, vec![Some("other.gx"), Some("main.gx")]);
}

#[test]
fn array_inside_itself_prints() {
    // Only hand-written bytecode can put an array inside itself.
    let text = main_only(2, json!([
        ["ARR_LIT", [0, "int[]", 0, 0]], ["ARR_PUSH", [0, 0]], ["ARR_LIT", [1, "int", 1, 0]],
        ["ARR_PUSH", [0, 1]], ["PRINTLN", 0], ["HALT", null]]));
    accepted(&text);
    assert_eq!(run_both(&text), "[[...], []]\n");
}

#[test]
fn arrays_are_collected() {
    // 3000 arrays of 1000 ints (24 MB in all), each garbage after one round,
    // and a cycle of two arrays that nothing reaches.
    let rounds = if cfg!(miri) { 20 } else { 3000 };
    let text = document(json!({
        "<main>": {"params": [], "registers": 6, "code": [
            ["LOAD_CONST", [0, 0]], ["LOAD_CONST", [1, 1000]],
            ["ARR_NEW", [2, "int", 1]], ["ARR_PUSH", [2, 0]],
            ["ARR_LIT", [3, "int[]", 0, 0]], ["ARR_LIT", [4, "int[]", 3, 1]], ["ARR_PUSH", [3, 4]],
            ["LOAD_CONST", [5, "s"]], ["CONCAT_K", [5, 5, "t"]], ["ARR_LIT", [5, "string", 5, 1]],
            ["INC_JUMP_IF_LT_INT_K", [0, rounds, 2]],
            ["ARR_LEN", [0, 2]], ["PRINTLN", 0], ["HALT", null]]}
    }));
    accepted(&text);
    assert_eq!(run_both(&text), "1001\n");
    check_memory(&text, 8_000_000);
}

// ------------------------------------------------------------ objects

/// A document with a class table.
fn with_classes(classes: Json, functions: Json) -> String {
    json!({"format": "gxb", "version": BYTECODE_VERSION, "classes": classes, "functions": functions}).to_string()
}

fn point_class() -> Json {
    json!({"P": {"fields": [["x", "int"], ["f", "float"], ["b", "bool"], ["s", "string"], ["c", "char"],
                            ["next", "P"], ["cs", "char[]"]]}})
}

#[test]
fn objects_run_in_both_loops() {
    let text = with_classes(point_class(), json!({
        "<main>": {"params": [], "registers": 6, "code": [
            ["OBJ_NEW", [0, "P"]], ["PRINTLN", 0],
            ["LOAD_CONST", [1, 7]], ["OBJ_SET", [0, "P", 0, 1]],
            ["LOAD_CONST", [1, 2.5]], ["OBJ_SET", [0, "P", 1, 1]],
            ["LOAD_CONST", [1, true]], ["OBJ_SET", [0, "P", 2, 1]],
            ["LOAD_CONST", [1, "hi"]], ["OBJ_SET", [0, "P", 3, 1]],
            ["LOAD_CONST", [1, 120]], ["OBJ_SET", [0, "P", 4, 1]],
            ["OBJ_SET", [0, "P", 5, 0]],
            ["LOAD_CONST", [2, 98]], ["ARR_LIT", [1, "int", 2, 1]], ["OBJ_SET", [0, "P", 6, 1]],
            ["PRINTLN", 0],
            ["OBJ_GET_REF", [2, 0, "P", 5]], ["OBJ_GET_INT", [3, 2, "P", 0]], ["PRINTLN", 3],
            ["OBJ_GET_STR", [3, 0, "P", 3]], ["PRINTLN", 3],
            ["OBJ_GET_FLOAT", [3, 0, "P", 1]], ["PRINTLN", 3],
            ["OBJ_GET_BOOL", [3, 0, "P", 2]], ["PRINTLN", 3],
            ["OBJ_NULL", [4]], ["PRINTLN", 4], ["EQ", [5, 4, 4]], ["PRINTLN", 5], ["EQ", [5, 0, 2]], ["PRINTLN", 5],
            ["OBJ_CHECK", [0, "P"]],
            ["LOAD_CONST", [1, 2]], ["ARR_NEW", [5, "P", 1]], ["PRINTLN", 5],
            ["OBJ_CHECK", [4, "P"]], ["HALT", null]]}
    }));
    accepted(&text);
    assert_eq!(
        run_both(&text),
        "P{x: 0, f: 0.0, b: false, s: \"\", c: '\0', next: null, cs: null}\n\
         P{x: 7, f: 2.5, b: true, s: \"hi\", c: 'x', next: P{...}, cs: ['b']}\n\
         7\nhi\n2.5\ntrue\nnull\ntrue\ntrue\n[null, null]\nRuntime error: null object\n"
    );
}

#[test]
fn object_errors_are_the_same_in_both_loops() {
    let cases = [
        (json!([["OBJ_NULL", [0]], ["OBJ_GET_INT", [1, 0, "P", 0]], ["HALT", null]]), "null object"),
        (json!([["OBJ_NULL", [0]], ["LOAD_CONST", [1, 1]], ["OBJ_SET", [0, "P", 0, 1]], ["HALT", null]]), "null object"),
        (json!([["ARR_LIT", [0, "int", 0, 0]], ["OBJ_GET_INT", [1, 0, "P", 0]], ["HALT", null]]),
         "object type mismatch in OBJ_GET_INT"),
        (json!([["OBJ_NEW", [0, "Q"]], ["OBJ_GET_INT", [1, 0, "P", 0]], ["HALT", null]]),
         "object type mismatch in OBJ_GET_INT"),
        (json!([["OBJ_NEW", [0, "Q"]], ["OBJ_CHECK", [0, "P"]], ["HALT", null]]), "object type mismatch in OBJ_CHECK"),
        (json!([["OBJ_NULL", [0]], ["ARR_LEN", [1, 0]], ["ARR_GET_INT", [1, 0, 1]], ["HALT", null]]), "ARR_GET_INT"),
        // Malformed: unknown class, field out of range, wrong kind for the field.
        (json!([["OBJ_NEW", [0, "R"]], ["HALT", null]]), "Invalid instruction"),
        (json!([["OBJ_NEW", [0, "P"]], ["OBJ_GET_INT", [1, 0, "P", 9]], ["HALT", null]]), "Invalid instruction"),
        (json!([["OBJ_NEW", [0, "P"]], ["OBJ_GET_STR", [1, 0, "P", 0]], ["HALT", null]]), "Invalid instruction"),
    ];
    for (code, message) in cases {
        let classes = json!({"P": {"fields": [["x", "int"]]}, "Q": {"fields": [["x", "int"]]}});
        let text = with_classes(classes, json!({"<main>": {"params": [], "registers": 2, "code": code}}));
        let out = run_both(&text);
        assert!(out.starts_with("Runtime error: ") && out.contains(message), "{} -> {}", text, out);
    }
}

#[test]
fn verify_types_object_fields() {
    let classes = json!({"P": {"fields": [["x", "int"], ["s", "string"]]}});
    let code = |c: Json| with_classes(classes.clone(), json!({"<main>": {"params": [], "registers": 3, "code": c}}));
    accepted(&code(json!([["OBJ_NEW", [0, "P"]], ["OBJ_GET_INT", [1, 0, "P", 0]], ["ADD_INT", [1, 1, 1]],
                          ["OBJ_GET_STR", [2, 0, "P", 1]], ["CONCAT", [2, 2, 2]], ["HALT", null]])));
    // A string into an int field, an int field used as a string, a field of an int.
    refused(&code(json!([["OBJ_NEW", [0, "P"]], ["LOAD_CONST", [1, "a"]], ["OBJ_SET", [0, "P", 0, 1]], ["HALT", null]])));
    refused(&code(json!([["OBJ_NEW", [0, "P"]], ["OBJ_GET_INT", [1, 0, "P", 0]], ["CONCAT", [1, 1, 1]], ["HALT", null]])));
    refused(&code(json!([["LOAD_CONST", [0, 1]], ["OBJ_GET_INT", [1, 0, "P", 0]], ["HALT", null]])));
    // A string into an int field fails in the checked loop too.
    let text = code(json!([["OBJ_NEW", [0, "P"]], ["LOAD_CONST", [1, "a"]], ["OBJ_SET", [0, "P", 0, 1]], ["HALT", null]]));
    let (_, result) = run_mode(&program(&text), "checked", u64::MAX);
    assert!(result.unwrap_err().message.contains("OBJ_SET"));
}

#[test]
fn bad_class_tables_are_refused() {
    for classes in [
        json!([]),
        json!({"P": {}}),
        json!({"P": {"fields": [["x"]]}}),
        json!({"P": {"fields": [["x", "Nope"]]}}),
    ] {
        let text = with_classes(classes, json!({"<main>": {"params": [], "registers": 1, "code": [["HALT", null]]}}));
        assert!(load(&text, "t.gxb").is_err(), "{text}");
    }
}

#[test]
fn object_cycles_are_collected() {
    // Two objects that point at each other, made 3000 times, each pair
    // garbage after one round, each holding a string and an array.
    let rounds = if cfg!(miri) { 20 } else { 3000 };
    let classes = json!({"N": {"fields": [["other", "N"], ["s", "string"], ["a", "int[]"]]}});
    let text = with_classes(classes, json!({
        "<main>": {"params": [], "registers": 6, "code": [
            ["LOAD_CONST", [0, 0]], ["LOAD_CONST", [1, 300]],
            ["OBJ_NEW", [2, "N"]], ["OBJ_NEW", [3, "N"]], ["OBJ_SET", [2, "N", 0, 3]], ["OBJ_SET", [3, "N", 0, 2]],
            ["LOAD_CONST", [4, "s"]], ["CONCAT_K", [4, 4, "t"]], ["OBJ_SET", [2, "N", 1, 4]],
            ["ARR_NEW", [5, "int", 1]], ["OBJ_SET", [3, "N", 2, 5]],
            ["INC_JUMP_IF_LT_INT_K", [0, rounds, 2]],
            ["OBJ_GET_REF", [2, 3, "N", 0]], ["OBJ_GET_STR", [4, 2, "N", 1]], ["PRINTLN", 4], ["HALT", null]]}
    }));
    accepted(&text);
    assert_eq!(run_both(&text), "st\n");
    check_memory(&text, 8_000_000);
}

// ------------------------------------------------------------ Python

/// The bytecode's `"python"` for the Python that runs the compiler
/// (compiler/py_imports.py), or None without Python 3.
fn python_section() -> Option<Json> {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).parent()?;
    let script = "import json, sys; sys.path.insert(0, sys.argv[1]); \
                  from compiler.py_imports import python_section; print(json.dumps(python_section(None)))";
    let pythons = match std::env::var("GEXO_PYTHON") {
        Ok(p) => vec![p],
        Err(_) => vec!["python3".to_string(), "python".to_string()],
    };
    pythons.into_iter().find_map(|python| {
        let out = std::process::Command::new(python).args(["-c", script]).arg(root).output().ok()?;
        if !out.status.success() {
            return None;
        }
        serde_json::from_slice(&out.stdout).ok()
    })
}

/// Python instructions in both loops, from several threads at once (each
/// run takes the GIL at its first Python instruction and gives it back at
/// its end), with Python values freed by the collector.
#[test]
fn python_values_in_both_loops_and_threads() {
    let Some(python) = python_section() else {
        eprintln!("skipped: no Python 3");
        return;
    };
    let code = json!([
        ["PY_IMPORT", [0, "math"]], ["LOAD_CONST", [1, 0]], ["LOAD_CONST", [3, 0.0]],
        ["LOAD_CONST", [5, 2.0]],
        // 3 = sum of sqrt(i) for i < 2000, as floats; 4 = a py value each round
        ["INT_TO_FLOAT", [6, 1]],
        ["PY_CALL_METHOD", [7, 0, "sqrt", [[6, "float"]], "float"]], ["ADD_FLOAT", [3, 3, 7]],
        ["PY_FROM", [4, [1, "int"]]], ["PY_TO", [2, 4, "int"]],
        ["ADD_INT_K", [1, 1, 1]], ["JUMP_IF_LT_INT_K", [1, 2000, 4]],
        ["PRINTLN", 3], ["PRINTLN", 2], ["PY_GETATTR", [4, 0, "pi", "py"]], ["PRINTLN", 4],
        ["PY_CALL_METHOD", [4, 0, "hypot", [[5, "float"], [1, "int"]], "py"]], ["PY_EQ", [8, 4, 4]],
        ["PRINTLN", 8], ["LOAD_CONST", [6, "x"]],
        ["PY_CALL_METHOD", [null, 0, "sqrt", [[6, "string"]], "py"]], ["HALT", null]
    ]);
    let mut document: Json = serde_json::from_str(&main_only(9, code)).unwrap();
    document["python"] = python;
    let text = document.to_string();
    let expected = "59605.9117656894\n1999\n3.141592653589793\ntrue\n";
    let threads: Vec<_> = (0..4)
        .map(|_| {
            let text = text.clone();
            std::thread::spawn(move || {
                let p = program(&text);
                for mode in ["checked", "fast", "checked", "fast"] {
                    let (out, result) = run_mode(&p, mode, u64::MAX);
                    assert_eq!(out, expected, "{mode}");
                    let error = result.expect_err("sqrt of a string fails").to_string();
                    assert!(error.contains("Python error: TypeError"), "{error}");
                }
            })
        })
        .collect();
    for t in threads {
        t.join().unwrap();
    }
}

// C functions (`C_CALL`).
#[path = "tests_c.rs"]
mod c_calls;
