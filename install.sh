#!/bin/sh
# Gexo setup for macOS and Linux.
#
# Run it from the cloned Gexo folder:   ./install.sh
#
# What it does:
#   1. finds Python 3.9 or newer
#   2. gets the GVM (the virtual machine, written in Rust): downloads the ready-made
#      one for this version, or builds it with Rust (cargo) if there is none
#   3. makes a private Python environment in ~/.gexo/venv for the compiler
#   4. installs Gexo into it (editable: `git pull` updates Gexo)
#   5. puts a `gexo` command in ~/.local/bin and makes sure that folder is on your PATH
#
# To remove Gexo again:   rm -rf ~/.gexo ~/.local/bin/gexo

set -e

GEXO_SRC="$(cd "$(dirname "$0")" && pwd)"
GEXO_HOME="${GEXO_HOME:-$HOME/.gexo}"
BIN_DIR="$HOME/.local/bin"

say() { printf '%s\n' "gexo setup: $*"; }
fail() { printf '%s\n' "gexo setup: $*" >&2; exit 1; }

# 1. Python 3.9+
PYTHON=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 &&
        "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done
[ -n "$PYTHON" ] || fail "Python 3.9 or newer is needed. Install it from https://www.python.org/downloads/ and run ./install.sh again."
say "using $("$PYTHON" --version 2>&1)"

# 2. the GVM: a ready-made one from the GitHub Release of this version,
#    otherwise build it with Rust (cargo)
if "$PYTHON" -c 'import sys; sys.path.insert(0, sys.argv[1]); import gexo_tools; sys.exit(0 if gexo_tools.download_gvm(sys.argv[1]) else 1)' "$GEXO_SRC"; then
    say "using the prebuilt GVM"
else
    CARGO="$(command -v cargo || true)"
    [ -n "$CARGO" ] || { [ -x "$HOME/.cargo/bin/cargo" ] && CARGO="$HOME/.cargo/bin/cargo"; }
    [ -n "$CARGO" ] || fail "Rust is needed to build the GVM. Install it from https://rustup.rs and run ./install.sh again."
    "$CARGO" --version >/dev/null 2>&1 || fail "Rust is installed but has no toolchain yet. Run: rustup default stable"
    say "building the GVM with $("$CARGO" --version)"
    "$CARGO" build --release --quiet --manifest-path "$GEXO_SRC/gvm/Cargo.toml" ||
        fail "building the GVM failed (cargo needs an internet connection the first time)."
fi

# 3. private environment
if ! "$PYTHON" -m venv "$GEXO_HOME/venv" >/dev/null 2>&1; then
    fail "could not create a Python environment. On Debian/Ubuntu run: sudo apt install python3-venv"
fi

# 4. install Gexo
say "installing Gexo from $GEXO_SRC"
"$GEXO_HOME/venv/bin/python" -m pip install --quiet --disable-pip-version-check --editable "$GEXO_SRC" ||
    fail "installing failed (pip needs an internet connection the first time)."

# 5. the gexo command
mkdir -p "$BIN_DIR"
ln -sf "$GEXO_HOME/venv/bin/gexo" "$BIN_DIR/gexo"

case ":$PATH:" in
    *":$BIN_DIR:"*)
        on_path=yes ;;
    *)
        on_path=no
        shell_name="$(basename "${SHELL:-sh}")"
        case "$shell_name" in
            zsh)  rc="$HOME/.zshrc";  line='export PATH="$HOME/.local/bin:$PATH"' ;;
            bash) if [ "$(uname)" = "Darwin" ]; then rc="$HOME/.bash_profile"; else rc="$HOME/.bashrc"; fi
                  line='export PATH="$HOME/.local/bin:$PATH"' ;;
            fish) rc="$HOME/.config/fish/conf.d/gexo.fish"; line='fish_add_path -g $HOME/.local/bin' ;;
            *)    rc="$HOME/.profile"; line='export PATH="$HOME/.local/bin:$PATH"' ;;
        esac
        mkdir -p "$(dirname "$rc")"
        if ! grep -qsF "$line" "$rc"; then
            printf '\n# added by the Gexo setup\n%s\n' "$line" >> "$rc"
            say "added $BIN_DIR to your PATH in $rc"
        fi
        ;;
esac

# check
"$BIN_DIR/gexo" >/dev/null 2>&1 || [ $? -eq 1 ] || fail "the gexo command does not start."
say "done. Try:  gexo run examples/hello.gx"
if [ "$on_path" = "no" ]; then
    say "open a new terminal first, so it finds the gexo command."
fi
