#!/bin/sh
# Builds the GVM as WebAssembly for the website playground:
# target/wasm32-unknown-unknown/release/gexo_playground.wasm
# website/build.py then copies it into the site as playground/gvm.wasm.
set -eu
cd "$(dirname "$0")"
rustup target add wasm32-unknown-unknown >/dev/null 2>&1 || true
cargo build --release --target wasm32-unknown-unknown
wasm=target/wasm32-unknown-unknown/release/gexo_playground.wasm
# Optional: wasm-opt (from binaryen) makes it a little smaller.
if command -v wasm-opt >/dev/null 2>&1; then
    wasm-opt -Os --enable-bulk-memory --enable-nontrapping-float-to-int --enable-sign-ext "$wasm" -o "$wasm"
    echo "wasm-opt: done"
fi
echo "Built $wasm ($(wc -c < "$wasm") bytes)"
