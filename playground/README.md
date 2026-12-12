# Playground

The online playground at <https://getgexo.dev/playground/>: write Gexo in the browser and run it, with nothing to install.

It runs the real toolchain on the page:

- **Compiler**: the Python compiler from this repository (`gexo.py`, `compiler/*.py`), run by [Pyodide](https://pyodide.org) (Python built for WebAssembly, loaded from the jsDelivr CDN). `playground_compiler.py` is the small wrapper the page calls.
- **GVM**: the Rust interpreter (`gvm/`, built without the JIT), compiled to WebAssembly by this crate.

Each runs in its own Web Worker, so a program that never ends cannot freeze the page. Stop (or the 10-second limit) ends the GVM's worker and starts a new one. Output is limited to 1 MB.

## Files

| Path | What it is |
|---|---|
| `src/lib.rs` | the WebAssembly module: a small C-style API around `gvm::run_bytecode` |
| `Cargo.toml` | its own crate and `target/`, with `gvm = { path = "../gvm", default-features = false }` |
| `build.sh` | builds the `.wasm` (and runs `wasm-opt` if it is installed) |
| `playground_compiler.py` | compile a program, render compile and runtime errors (runs in Pyodide) |
| `presets/*.gx` | the programs in the Presets menu (labels and order are in `website/build.py`) |

The page itself (HTML, scripts, styles) lives in the website: `website/src/playground/` and `website/src/style.css`.

## Build

You need Rust with the `wasm32-unknown-unknown` target (`build.sh` adds it with `rustup` if it can):

```sh
playground/build.sh
```

This makes `playground/target/wasm32-unknown-unknown/release/gexo_playground.wasm` (about 230 KB, 92 KB gzipped). Then rebuild the website, which copies it in as `playground/gvm.wasm`, together with the compiler sources and the presets:

```sh
uv run -q --with markdown python website/build.py
```

Rebuild both after a change to `gvm/`. After a change to the compiler, only the website build is needed: it always copies the current `gexo.py` and `compiler/*.py`.

## The WebAssembly API

No wasm-bindgen; one import and five exports:

| Name | What it does |
|---|---|
| import `env.gexo_write(ptr, len)` | the host receives program output (UTF-8, about a line at a time) |
| `gexo_alloc(len) -> ptr` | a buffer for the bytecode JSON |
| `gexo_run(ptr, len, limit) -> status` | runs it and frees the buffer; 0 finished, 1 runtime error, 2 stopped at `limit` bytes of output |
| `gexo_error_ptr()`, `gexo_error_len()` | after status 1: the error as JSON, the same as `gvm --json-errors` |
| `gexo_free(ptr, len)` | frees a buffer that was not run |

## Presets

Each preset's output in the playground must match `gexo run` on the same file. To add one, put the `.gx` file in `presets/` and add it to `PRESETS` in `website/build.py`. The first preset must stay the Hello World program the page opens with.
