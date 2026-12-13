"""C libraries: `import c.sqlite3;`, `import c.m;`, `import c.libc;` and
`extern "sqlite3" int sqlite3_libversion_number();`.

How `import c.NAME;` finds the functions:

1. The library: `c.libc` is the C library and `c.m` the maths library (they
   are always there). Any other NAME is found with Python's
   `ctypes.util.find_library` (`libsqlite3.so.0`, `libsqlite3.dylib`,
   `sqlite3.dll`). Not there: a compile error with the command that
   installs it on this system (`sudo pacman -S sqlite`, ...).
2. The declarations: the library's header (`sqlite3.h`, or `math.h` and
   `stdlib.h`, `string.h`, ... for `m` and `libc`) is run through the C
   preprocessor (`cc -E`) and the declarations are read by the small C
   declaration parser below (functions, typedefs, structs and enums; not
   full C). Simple `#define NAME 123` constants of the header become Gexo
   constants (`sqlite3.SQLITE_ROW`).
3. No C compiler or no header (Windows, macOS without the Xcode tools, a
   library without its -dev package): the bindings shipped in
   `std/c/NAME.gx` (`extern` declarations), if Gexo has them.

The result is a module like any other: `extern` functions (FunctionDef
nodes with an `extern` dict) and constants. A program calls them as
`sqlite3.sqlite3_open(...)`; the code generator turns a call into the
instruction `C_CALL` and lists the called functions in the bytecode's
`"c_functions"` table (see docs/language/bytecode.md). The GVM opens the
library when the program first calls one of its functions.

C types and Gexo types (each C type has a short name in the bytecode):

| C | bytecode | Gexo |
|---|---|---|
| `char`, `short`, `int`, `long`, `long long`, `size_t`, `int32_t`, ... (signed and unsigned), `enum` | `i8` ... `u64`, `long`, `ulong` | `int` (checked to fit) |
| `float`, `double` | `f32`, `f64` | `float` |
| `bool`, `_Bool` | `bool` | `bool` |
| `char *`, `const char *`, `unsigned char *` | `str` | `string` (a copy is passed / returned) |
| any other pointer (`sqlite3 *`, `char **`, `void *`, function pointers) | `ptr` | `c.ptr` |
| `void` (results only) | `void` | `void` |

Not supported (a clear compile error when such a function is called):
structs and unions passed or returned by value, `long double`, variadic
functions (`printf`), more than 8 parameters.
"""

import os
import re
import shutil
import subprocess
import sys

try:
    from compiler.ast_nodes import FunctionDef, Literal, Program, UnaryOp, VariableDeclaration
    from compiler.diagnostics import STD_DIR, Note
except ImportError:
    from ast_nodes import FunctionDef, Literal, Program, UnaryOp, VariableDeclaration
    from diagnostics import STD_DIR, Note

MAX_PARAMS = 8

# The Gexo type of each C type (see the table above).
GEXO_TYPES = {
    "i8": "INT_TYPE", "u8": "INT_TYPE", "i16": "INT_TYPE", "u16": "INT_TYPE",
    "i32": "INT_TYPE", "u32": "INT_TYPE", "i64": "INT_TYPE", "u64": "INT_TYPE",
    "long": "INT_TYPE", "ulong": "INT_TYPE",
    "f32": "FLOAT_TYPE", "f64": "FLOAT_TYPE", "bool": "BOOL_TYPE", "str": "STRING_TYPE",
    "ptr": "C_PTR_TYPE", "void": "VOID_TYPE",
}

# Libraries Gexo knows by name: the library file's name and the headers.
KNOWN = {
    "libc": {"library": "c", "headers": ["stdlib.h", "string.h", "stdio.h", "ctype.h", "time.h"]},
    "m": {"library": "m", "headers": ["math.h"]},
    "sqlite3": {"library": "sqlite3", "headers": ["sqlite3.h"]},
    "zlib": {"library": "z", "headers": ["zlib.h"]},
}

# The development package of a library, per system (`linux` is any other
# Linux: no command is known there).
PACKAGES = {
    "sqlite3": {"arch": "sqlite", "debian": "libsqlite3-dev", "fedora": "sqlite-devel",
                "suse": "sqlite3-devel", "alpine": "sqlite-dev", "macos": "sqlite"},
    "z": {"arch": "zlib", "debian": "zlib1g-dev", "fedora": "zlib-devel", "suse": "zlib-devel",
          "alpine": "zlib-dev", "macos": "zlib"},
}

INSTALL = {
    "arch": ("Arch", "sudo pacman -S {}"),
    "debian": ("Debian/Ubuntu", "sudo apt install {}"),
    "fedora": ("Fedora", "sudo dnf install {}"),
    "suse": ("openSUSE", "sudo zypper install {}"),
    "alpine": ("Alpine", "sudo apk add {}"),
    "macos": ("macOS", "brew install {}"),
}

PLAYGROUND = "C libraries are not available in the playground"


class CError(Exception):
    """A problem with a C library or declaration. `help` and `notes` go
    into the compile error; the caller adds the place."""

    def __init__(self, message, label=None, help=None, notes=None):
        super().__init__(message)
        self.message = message
        self.label = label
        self.help = help
        self.notes = notes or []


# ------------------------------------------------------------------ types

# Type names that mean the same on every 64-bit system (checked before a
# typedef is followed, so `size_t` stays 64 bits even where the header
# says `unsigned long`).
PORTABLE = {
    "size_t": "u64", "ssize_t": "i64", "ptrdiff_t": "i64", "intptr_t": "i64",
    "uintptr_t": "u64", "int8_t": "i8", "uint8_t": "u8", "int16_t": "i16",
    "uint16_t": "u16", "int32_t": "i32", "uint32_t": "u32", "int64_t": "i64",
    "uint64_t": "u64", "off_t": "i64", "time_t": "i64", "bool": "bool", "_Bool": "bool",
}

TYPE_WORDS = {
    "void", "char", "short", "int", "long", "float", "double", "signed", "unsigned",
    "_Bool", "bool", "__int128", "_Complex", "__complex__", "_Float128", "__float128",
    "_Float16", "_Float32", "_Float64", "_Float32x", "_Float64x", "_Float128x", "__int64",
    "__signed__", "__signed", "_Decimal32", "_Decimal64", "_Decimal128",
}
QUALIFIERS = {"const", "volatile", "__const", "__volatile__", "restrict", "__restrict",
              "__restrict__", "_Atomic", "__unaligned", "__ptr64", "__ptr32", "_Nullable",
              "_Nonnull", "_Null_unspecified", "__nullable", "__nonnull", "__w64",
              "_Nullable_result"}
STORAGE = {"typedef", "extern", "static", "inline", "__inline", "__inline__", "_Noreturn",
           "register", "auto", "__thread", "_Thread_local", "__extension__", "__forceinline",
           "__cdecl", "__stdcall", "__fastcall", "__wur", "noreturn"}
# Followed by `( ... )`, all left out.
SKIPPED_CALLS = {"__attribute__", "__attribute", "__asm__", "__asm", "asm", "__declspec",
                 "_Alignas", "__alignof__", "_Static_assert", "__THROW"}


class Unsupported(Exception):
    pass


def _prim_kind(words):
    """The kind of a basic C type written with these words, or Unsupported."""
    words = [w for w in words if w not in QUALIFIERS]
    count = {w: words.count(w) for w in set(words)}
    text = " ".join(words)
    if count.get("void"):
        return "void"
    if count.get("_Bool") or count.get("bool"):
        return "bool"
    if any(w in count for w in ("_Complex", "__complex__", "__int128", "_Float128", "__float128",
                                "_Float16", "_Float64x", "_Float32x", "_Float128x", "_Decimal32",
                                "_Decimal64", "_Decimal128")):
        raise Unsupported(f"`{text}`")
    unsigned = bool(count.get("unsigned"))
    if count.get("float") or count.get("_Float32"):
        return "f32"
    if count.get("double") or count.get("_Float64"):
        if count.get("long"):
            raise Unsupported("`long double`")
        return "f64"
    if count.get("char"):
        return "u8" if unsigned else "i8"
    if count.get("short"):
        return "u16" if unsigned else "i16"
    if count.get("long", 0) >= 2 or count.get("__int64"):
        return "u64" if unsigned else "i64"
    if count.get("long"):
        return "ulong" if unsigned else "long"
    if words and set(words) <= {"int", "signed", "unsigned", "__signed__", "__signed"}:
        return "u32" if unsigned else "i32"
    raise Unsupported(f"`{text}`")


def type_text(t):
    """A C type as C writes it (roughly), for messages."""
    kind = t[0]
    if kind == "prim":
        return " ".join(t[1])
    if kind == "tag":
        return f"{t[1]} {t[2]}".strip()
    if kind == "named":
        return t[1]
    if kind == "ptr":
        inner = type_text(t[1])
        return inner + ("*" if inner.endswith("*") else " *")
    if kind == "array":
        return type_text(t[1]) + "[]"
    if kind == "func":
        return "a function"
    return "?"


class Types:
    """Typedefs seen so far, and the classification of C types."""

    def __init__(self):
        self.typedefs = {}

    def resolve(self, t, seen=None):
        """Follows typedef names (not PORTABLE ones)."""
        seen = seen or set()
        while t[0] == "named" and t[1] not in PORTABLE and t[1] in self.typedefs and t[1] not in seen:
            seen.add(t[1])
            t = self.typedefs[t[1]]
        return t

    def kind(self, t, param):
        """The bytecode kind of C type `t` (a parameter if `param`), or
        Unsupported with the reason."""
        if t[0] == "named":
            if t[1] in PORTABLE:
                return PORTABLE[t[1]]
            resolved = self.resolve(t)
            if resolved[0] == "tag" and resolved[1] != "enum":
                raise Unsupported(f"a {resolved[1]} by value (`{t[1]}`)")
            if resolved[0] == "named":
                if resolved[1] in PORTABLE:
                    return PORTABLE[resolved[1]]
                raise Unsupported(f"the unknown C type `{t[1]}`")
            return self.kind(resolved, param)
        if t[0] == "prim":
            return _prim_kind(t[1])
        if t[0] == "tag":
            if t[1] == "enum":
                return "i32"
            raise Unsupported(f"a {t[1]} by value (`{type_text(t)}`)")
        if t[0] == "array":
            if param:
                return self.kind(("ptr", t[1]), param)
            raise Unsupported(f"an array (`{type_text(t)}`)")
        if t[0] == "func":
            if param:
                return "ptr"
            raise Unsupported("a function")
        if t[0] == "ptr":
            target = self.resolve(t[1])
            if target[0] == "prim":
                try:
                    # `const char *`: a string. A parameter `char *` (no
                    # const) is a pointer: C may write into it.
                    const = {"const", "__const"} & set(target[1]) or t[1][-1] == "const"
                    writable = param and not const
                    if _prim_kind(target[1]) in ("i8", "u8") and not writable:
                        return "str"
                except Unsupported:
                    pass
            return "ptr"
        raise Unsupported(f"`{type_text(t)}`")


# --------------------------------------------------- reading C declarations

_TOKEN = re.compile(
    r"""\s*(?:
        (?P<id>[A-Za-z_$][A-Za-z_0-9$]*)
      | (?P<num>(?:0[xX][0-9a-fA-F.]+(?:[pP][+-]?\d+)?|\d[\d.]*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)[uUlLfF]*)
      | (?P<str>"(?:\\.|[^"\\])*")
      | (?P<chr>'(?:\\.|[^'\\])*')
      | (?P<ell>\.\.\.)
      | (?P<op><<|>>|->|&&|\|\||[=!<>]=|.)
    )""",
    re.VERBOSE,
)


def tokenize(text):
    tokens = []
    for line in text.splitlines():
        position = 0
        while position < len(line):
            match = _TOKEN.match(line, position)
            if not match or match.end() == position:
                break
            position = match.end()
            token = match.group(match.lastgroup)
            if token.strip():
                tokens.append(token)
    return tokens


def _matching(tokens, i):
    """The index of the bracket that closes the one at `i`."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    opening, closing = tokens[i], pairs[tokens[i]]
    depth = 0
    for j in range(i, len(tokens)):
        if tokens[j] == opening:
            depth += 1
        elif tokens[j] == closing:
            depth -= 1
            if depth == 0:
                return j
    return len(tokens) - 1


def _clean(tokens):
    """Leaves out attributes, `asm` labels and other words that do not
    change a declaration's types."""
    out = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in SKIPPED_CALLS and i + 1 < len(tokens) and tokens[i + 1] == "(":
            i = _matching(tokens, i + 1) + 1
            continue
        if t in ("__extension__", "__THROW", "__wur"):
            i += 1
            continue
        out.append(t)
        i += 1
    return out


def split_declarations(tokens):
    """Top-level declarations (token lists, without the `;`). A struct,
    union or enum body becomes one `{}` token; function bodies (static
    inline functions) are left out with their declaration."""
    declarations = []
    current = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t == ";":
            if current:
                declarations.append(current)
            current = []
        elif t == "{":
            end = _matching(tokens, i)
            if current and current[-1] == ")":
                current = []  # a function definition
            else:
                current.append("{}")
            i = end
        elif t in ("(", "["):
            end = _matching(tokens, i)
            current.extend(tokens[i:end + 1])
            i = end
        else:
            current.append(t)
        i += 1
    return declarations


class DeclarationReader:
    """Reads the functions and typedefs of preprocessed C declarations."""

    def __init__(self):
        self.types = Types()
        # name -> (result type, [(param name, type)], variadic, text)
        self.functions = {}

    def specifiers(self, tokens, i):
        """The base type at `tokens[i]` (`unsigned long`, `struct tm`,
        `sqlite3`), as (type, storage words, next index)."""
        words, storage, base, const = [], set(), None, False
        while i < len(tokens):
            t = tokens[i]
            if t in STORAGE:
                storage.add(t)
            elif t in QUALIFIERS:
                const = const or t in ("const", "__const")
            elif t in TYPE_WORDS:
                words.append(t)
            elif t in ("struct", "union", "enum"):
                name = ""
                if i + 1 < len(tokens) and re.match(r"[A-Za-z_]", tokens[i + 1]) and tokens[i + 1] != "{}":
                    i += 1
                    name = tokens[i]
                if i + 1 < len(tokens) and tokens[i + 1] == "{}":
                    i += 1
                base = ("tag", t, name)
            elif (base is None and not words and re.match(r"[A-Za-z_$]", t)
                  and t not in ("*", "(")):
                base = ("named", t)
            else:
                break
            i += 1
        if base is None:
            if not words:
                raise Unsupported("no type")
            base = ("prim", ("const",) * const + tuple(words))
        elif const and base[0] == "named":
            base = ("named", base[1], "const")  # `const gchar *`: a string too
        return base, storage, i

    def declarator(self, tokens, i, t):
        """A declarator at `tokens[i]` for base type `t`: (name or None,
        its type, next index)."""
        while i < len(tokens) and tokens[i] in ("*", "^") or (i < len(tokens) and tokens[i] in QUALIFIERS):
            if tokens[i] in ("*", "^"):
                t = ("ptr", t)
            i += 1
        if i < len(tokens) and tokens[i] == "(" and i + 1 < len(tokens) and (
                tokens[i + 1] in ("*", "^", "(") or (
                    re.match(r"[A-Za-z_]", tokens[i + 1]) and tokens[i + 1] not in TYPE_WORDS
                    and tokens[i + 1] not in QUALIFIERS and tokens[i + 1] not in STORAGE
                    and tokens[i + 1] not in self.types.typedefs and tokens[i + 1] not in PORTABLE
                    and tokens[i + 1] not in ("struct", "union", "enum"))):
            end = _matching(tokens, i)
            after, outer = self.suffixes(tokens, end + 1, t)
            name, inner, _ = self.declarator(tokens[i + 1:end], 0, outer)
            return name, inner, after
        name = None
        if i < len(tokens) and re.match(r"[A-Za-z_$]", tokens[i]) and tokens[i] not in ("{}",):
            name = tokens[i]
            i += 1
        i, t = self.suffixes(tokens, i, t)
        return name, t, i

    def suffixes(self, tokens, i, t):
        """`(params)` and `[n]` after a declarator, applied to `t`."""
        found = []
        while i < len(tokens) and tokens[i] in ("(", "["):
            end = _matching(tokens, i)
            if tokens[i] == "(":
                found.append(("func",) + self.parameters(tokens[i + 1:end]))
            else:
                found.append(("array",))
            i = end + 1
        for suffix in reversed(found):
            if suffix[0] == "func":
                t = ("func", t, suffix[1], suffix[2])
            else:
                t = ("array", t)
        return i, t

    def parameters(self, tokens):
        """([(name, type)], variadic) of a parameter list."""
        params, variadic = [], False
        if not tokens or tokens == ["void"]:
            return params, variadic
        parts, depth, current = [], 0, []
        for t in tokens:
            if t in ("(", "["):
                depth += 1
            elif t in (")", "]"):
                depth -= 1
            if t == "," and depth == 0:
                parts.append(current)
                current = []
            else:
                current.append(t)
        parts.append(current)
        for part in parts:
            if part == ["..."]:
                variadic = True
                continue
            base, _, i = self.specifiers(part, 0)
            name, t, _ = self.declarator(part, i, base)
            params.append((name, t))
        return params, variadic

    def read(self, declaration):
        tokens = _clean(declaration)
        if not tokens or tokens[0] in ("_Static_assert",):
            return
        base, storage, i = self.specifiers(tokens, 0)
        while i < len(tokens):
            name, t, i = self.declarator(tokens, i, base)
            if name:
                if "typedef" in storage:
                    self.types.typedefs.setdefault(name, t)
                elif t[0] == "func" and "static" not in storage and name not in self.functions:
                    self.functions[name] = (t[1], t[2], t[3], tokens)
            # `= value` (a variable's initializer) up to the next `,`
            while i < len(tokens) and tokens[i] != ",":
                i += 1
            i += 1

    def read_all(self, tokens):
        for declaration in split_declarations(tokens):
            try:
                self.read(declaration)
            except (Unsupported, IndexError, RecursionError):
                continue


def prototype_text(tokens):
    """`int sqlite3_open(const char *filename, sqlite3 **ppDb)` from tokens."""
    words = [t for t in tokens if t not in STORAGE and (t not in QUALIFIERS or t == "const")]
    text = " ".join(words)
    text = re.sub(r"(?<=[\w)])\s+\(", "(", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\s+,", ",", text)
    text = re.sub(r"\*\s+(?=[\w*(])", "*", text)
    return text


# ------------------------------------------------------------- the system


def system_name():
    """`arch`, `debian`, `fedora`, `suse`, `alpine`, `linux`, `macos` or
    `windows` (GEXO_OS overrides it, for tests)."""
    forced = os.environ.get("GEXO_OS")
    if forced:
        return forced
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("win") or sys.platform == "cygwin":
        return "windows"
    ids = []
    try:
        with open("/etc/os-release") as f:
            for line in f:
                key, _, value = line.strip().partition("=")
                if key in ("ID", "ID_LIKE"):
                    ids += value.strip('"').lower().split()
    except OSError:
        pass
    families = [
        ("arch", ("arch", "manjaro", "endeavouros", "cachyos", "garuda", "artix")),
        ("debian", ("debian", "ubuntu", "linuxmint", "pop", "elementary", "raspbian", "kali")),
        ("fedora", ("fedora", "rhel", "centos", "rocky", "almalinux", "nobara")),
        ("suse", ("opensuse", "suse", "sles", "opensuse-tumbleweed", "opensuse-leap")),
        ("alpine", ("alpine",)),
    ]
    for family, names in families:
        if any(i in names or i.startswith(names) for i in ids):
            return family
    return "linux"


def package_name(library, system):
    known = PACKAGES.get(library, {})
    if system in known:
        return known[system]
    return {
        "arch": library, "debian": f"lib{library}-dev", "fedora": f"{library}-devel",
        "suse": f"{library}-devel", "alpine": f"{library}-dev", "macos": library,
    }.get(system)


def install_help(library):
    """(help, notes) for a missing library: the command for this system,
    and the others as notes."""
    system = system_name()
    if system == "windows":
        where = ("the \"Precompiled Binaries for Windows\" at https://sqlite.org/download.html"
                 if library == "sqlite3" else f"the website of `{library}`")
        help = (f"get `{library}.dll` (for example from {where}) and put it next to your "
                "program or in a folder on PATH")
        return help, []
    notes = []
    if system in INSTALL:
        help = f"install it with `{INSTALL[system][1].format(package_name(library, system))}`"
    else:
        help = (f"install the development package of `{library}` with your package manager "
                f"(often called `lib{library}-dev` or `{library}-devel`)")
    others = [f"{INSTALL[s][0]}: `{INSTALL[s][1].format(package_name(library, s))}`"
              for s in ("arch", "debian", "fedora", "macos") if s != system]
    notes.append(Note("on other systems: " + ", ".join(others)))
    return help, notes


_found_libraries = {}


def find_library(library):
    """The library files to try for `library` (the GVM also tries the
    usual names), or raises CError if it is not installed."""
    if sys.platform == "emscripten":
        raise CError(PLAYGROUND, "not in the playground",
                     "run the program on your computer with `gexo run`")
    if library in ("c", "m"):
        return []
    if library in _found_libraries:
        return _found_libraries[library]
    found = None
    try:
        import ctypes.util

        found = ctypes.util.find_library(library)
    except Exception:  # noqa: BLE001 - any failure means "not found"
        found = None
    if found is None and sys.platform == "darwin":
        for folder in ("/opt/homebrew/lib", "/usr/local/lib", f"/opt/homebrew/opt/{library}/lib",
                       f"/usr/local/opt/{library}/lib"):
            path = os.path.join(folder, f"lib{library}.dylib")
            if os.path.exists(path):
                found = path
                break
    if found is None:
        help, notes = install_help(library)
        raise CError(f"cannot find the C library `{library}`", "not installed", help, notes)
    files = [found]
    _found_libraries[library] = files
    return files


_loaded = {}


def has_symbol(library, files, symbol):
    """False if the library is loaded here and surely lacks `symbol`
    (None: cannot tell)."""
    try:
        import ctypes
    except ImportError:
        return None
    key = (library, tuple(files))
    if key not in _loaded:
        handle = None
        names = list(files)
        if library in ("c", "m"):
            names = [None] if os.name != "nt" else ["ucrtbase", "msvcrt"]
        for name in names:
            try:
                handle = ctypes.CDLL(name)
                break
            except OSError:
                continue
        _loaded[key] = handle
    handle = _loaded[key]
    if handle is None:
        return None
    try:
        getattr(handle, symbol)
        return True
    except AttributeError:
        return False


def find_compiler():
    for name in [os.environ.get("CC"), "cc", "gcc", "clang"]:
        if name and shutil.which(name):
            return shutil.which(name)
    return None


def _include_flags():
    return [f"-I{d}" for d in ("/opt/homebrew/include", "/usr/local/include") if os.path.isdir(d)]


def preprocess(headers, macros=False):
    """The headers run through `cc -E` (with `-dM`: their #defines).
    None if there is no C compiler or a header is missing."""
    compiler = find_compiler()
    if compiler is None or os.environ.get("GEXO_C_NO_HEADERS"):
        return None
    source = "".join(f"#include <{h}>\n" for h in headers)
    command = [compiler, "-E"] + (["-dM"] if macros else []) + _include_flags() + ["-x", "c", "-"]
    try:
        result = subprocess.run(command, input=source, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def _source_files(text):
    """Splits preprocessed text into (file, code) parts, by its line markers."""
    parts, current, lines = [], None, []
    for line in text.splitlines():
        if line.startswith("#"):
            match = re.match(r'#\s*(?:line\s+)?\d+\s+"([^"]*)"', line)
            if match:
                if lines:
                    parts.append((current, "\n".join(lines)))
                current, lines = match.group(1), []
            continue
        lines.append(line)
    if lines:
        parts.append((current, "\n".join(lines)))
    return parts


_INT = re.compile(r"^(0[xX][0-9a-fA-F]+|0[0-7]*|[1-9]\d*)[uUlL]*$")
_FLOAT = re.compile(r"^(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?[fFlL]?$")


def _evaluate(name, macros, depth=0):
    """The int or float value of a #define, or None."""
    body = macros.get(name)
    if body is None or depth > 20:
        return None
    tokens = tokenize(body)
    python = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if _INT.match(t):
            digits = t.rstrip("uUlL")
            value = int(digits, 16) if digits[:2] in ("0x", "0X") else int(digits, 8 if digits.startswith("0") and len(digits) > 1 else 10)
            python.append(str(value))
        elif _FLOAT.match(t) and ("." in t or "e" in t.lower()):
            python.append(repr(float(t.rstrip("fFlL"))))
        elif t in ("(", ")", "+", "-", "~", "|", "&", "^", "<<", ">>", "*", "%"):
            # `(int)` and other casts to plain types are left out.
            if t == "(" and i + 2 < len(tokens) and tokens[i + 2] == ")" and (
                    tokens[i + 1] in TYPE_WORDS or tokens[i + 1] in PORTABLE):
                i += 3
                continue
            python.append(t)
        elif t == "/":
            python.append("//")
        elif re.match(r"[A-Za-z_]\w*$", t) and t in macros:
            value = _evaluate(t, macros, depth + 1)
            if value is None:
                return None
            python.append(f"({value!r})")
        else:
            return None
        i += 1
    if not python:
        return None
    try:
        value = eval(" ".join(python), {"__builtins__": {}}, {})  # only numbers and operators
    except Exception:  # noqa: BLE001 - not a simple constant
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, int) and not -(2 ** 63) <= value < 2 ** 63:
        return None
    return value


def _constants(headers, header_paths):
    """NAME -> value of the simple numeric #defines written in the headers."""
    text = preprocess(headers, macros=True)
    if not text:
        return {}
    macros = {}
    for line in text.splitlines():
        match = re.match(r"#define\s+([A-Za-z_]\w*)(\s+(.*))?$", line)
        if match:
            macros[match.group(1)] = (match.group(3) or "").strip()
    names = []
    for path in header_paths:
        try:
            with open(path, errors="replace") as f:
                names += re.findall(r"^\s*#\s*define\s+([A-Za-z]\w*)[ \t]", f.read(), re.M)
        except OSError:
            continue
    constants = {}
    for name in names:
        if name in constants or name not in macros:
            continue
        value = _evaluate(name, macros)
        if value is not None:
            constants[name] = value
    return constants


_header_cache = {}


def read_headers(headers, library):
    """(functions, constants) from the headers, or None if they cannot be
    read here. functions: name -> (result kind or None, [(name, kind)],
    unsupported reason or None, C text)."""
    key = tuple(headers)
    if key in _header_cache:
        return _header_cache[key]
    text = preprocess(headers)
    if text is None:
        _header_cache[key] = None
        return None
    parts = _source_files(text)
    wanted = [h.replace("\\", "/") for h in headers]
    header_paths = []
    for file, _ in parts:
        if file and any(file.replace("\\", "/").endswith("/" + h) for h in wanted) and file not in header_paths:
            header_paths.append(file)
    folders = {os.path.dirname(p) for p in header_paths}
    everything = library in ("c", "m")
    reader = DeclarationReader()
    tokens = []
    for file, code in parts:
        tokens += tokenize(code)
    # Typedefs from every file, functions only from the library's own
    # headers (not from the system headers they include).
    reader.read_all(tokens)
    own = set()
    for file, code in parts:
        if file and (everything or any(os.path.dirname(file).startswith(f) for f in folders)):
            for declaration in split_declarations(tokenize(code)):
                cleaned = _clean(declaration)
                for i, t in enumerate(cleaned):
                    if t == "(" and i > 0:
                        own.add(cleaned[i - 1])
    functions = {}
    for name, (result, params, variadic, tokens_) in reader.functions.items():
        if name.startswith("__") or (name not in own and not everything):
            continue
        functions[name] = _signature(reader.types, name, result, params, variadic, tokens_)
    constants = _constants(headers, header_paths)
    _header_cache[key] = (functions, constants)
    return functions, constants


def _signature(types, name, result, params, variadic, tokens):
    text = prototype_text(tokens)
    reason = None
    kinds = []
    result_kind = None
    try:
        result_kind = types.kind(result, False)
    except Unsupported as why:
        reason = f"it returns {why}"
    for i, (pname, ptype) in enumerate(params):
        try:
            kind = types.kind(ptype, True)
            if kind == "void":
                raise Unsupported("`void`")
            kinds.append((pname, kind))
        except Unsupported as why:
            shown = f"`{pname.lstrip('_')}`" if pname else str(i + 1)
            reason = reason or f"its parameter {shown} is {why}"
    if variadic and reason is None:
        reason = "it takes a variable number of arguments (`...`)"
    if len(params) > MAX_PARAMS and reason is None:
        reason = f"it has {len(params)} parameters (at most {MAX_PARAMS} are supported)"
    return result_kind, kinds, reason, text


# ------------------------------------------------------------- the module


def _param_names(names):
    out = []
    for i, name in enumerate(names):
        name = (name or "").lstrip("_") or f"arg{i + 1}"
        while name in out:
            name += "_"
        out.append(name)
    return out


def extern_function(name, library, files, result, params, line=1, column=1,
                    unsupported=None, prototype=None):
    """The FunctionDef of a C function. `params`: [(name, kind)]."""
    names = _param_names([p for p, _ in params])
    parameters = [{"name": n, "type": GEXO_TYPES[k]} for n, (_, k) in zip(names, params)]
    node = FunctionDef(GEXO_TYPES.get(result, "VOID_TYPE"), name, parameters, [], line=line, column=column)
    node.extern = {"symbol": name, "library": library, "files": list(files),
                   "params": [k for _, k in params], "result": result or "void"}
    node.c_unsupported = unsupported
    node.c_prototype = prototype
    return node


def _constant(name, value):
    if isinstance(value, float):
        literal = Literal(repr(abs(value)) if value == value and abs(value) != float("inf") else "0.0",
                          "FLOAT", line=1, column=1)
        type_ = "FLOAT_TYPE"
        if value != value or abs(value) == float("inf"):
            return None
    else:
        literal = Literal(str(abs(value)), "INTEGER", line=1, column=1)
        type_ = "INT_TYPE"
        if value == -(2 ** 63):
            return None
    expression = literal if value >= 0 else UnaryOp("MINUS", literal, line=1, column=1)
    return VariableDeclaration(type_, name, expression, line=1, column=1, is_const=True)


def curated_file(name):
    path = os.path.join(STD_DIR, "c", name + ".gx")
    return path if os.path.isfile(path) else None


def module_program(name):
    """For `import c.NAME;`: (Program, display name, library files,
    constants) from the headers, or (None, curated .gx path, files, {})
    when the shipped bindings must be used. Raises CError. The constants
    (NAME -> value) are added later, only those the program uses
    (`add_constants`)."""
    info = KNOWN.get(name, {"library": name, "headers": [name + ".h"]})
    library = info["library"]
    files = find_library(library)
    read = read_headers(info["headers"], library)
    if read is None:
        curated = curated_file(name)
        if curated is not None:
            return None, curated, files, {}
        compiler = find_compiler()
        headers = ", ".join(f"`{h}`" for h in info["headers"])
        if compiler is None or os.environ.get("GEXO_C_NO_HEADERS"):
            raise CError(
                f"cannot read the C library `{name}`: there is no C compiler to read {headers}",
                "no C compiler",
                f"install a C compiler (`cc`, `gcc` or `clang`), or declare the functions you need "
                f"yourself, for example `extern \"{library}\" int function_name(int x);`",
            )
        help, notes = install_help(library)
        raise CError(
            f"found the C library `{library}`, but not its header {headers}",
            "header not found",
            help.replace("install it", "install its development files"),
            notes + [Note(f"or declare the functions you need yourself: "
                          f"`extern \"{library}\" int function_name(int x);`")],
        )
    functions, constants = read
    statements = []
    for fname, (result, params, reason, text) in sorted(functions.items()):
        node = extern_function(fname, library, files, result, params, unsupported=reason, prototype=text)
        node.c_header = info["headers"][0]
        statements.append(node)
    constants = {k: v for k, v in constants.items() if k not in functions}
    display = "<c>/" + info["headers"][0]
    return Program(statements, line=1, column=1), display, files, constants


# ------------------------------------------------- `extern` declarations

C_WORDS = TYPE_WORDS | QUALIFIERS | {"struct", "union", "enum"}


def manual_kind(words, stars, param):
    """The kind of a C type written in an `extern` declaration: `words`
    (`const`, `unsigned`, `long`, a type name) and `stars` (`*`s).
    Raises Unsupported."""
    qualifiers = tuple(w for w in words if w in QUALIFIERS)
    words = [w for w in words if w not in QUALIFIERS]
    types = Types()
    if not words:
        raise Unsupported("no type")
    if words[0] in ("struct", "union", "enum"):
        base = ("tag", words[0], " ".join(words[1:]))
    elif len(words) == 1 and words[0] not in TYPE_WORDS:
        base = ("named", words[0])
    else:
        unknown = [w for w in words if w not in TYPE_WORDS]
        if unknown:
            raise Unsupported(f"the unknown C type `{' '.join(words)}`")
        base = ("prim", qualifiers + tuple(words))
    t = base
    for _ in range(stars):
        t = ("ptr", t)
    if t[0] == "named" and t[1] not in PORTABLE:
        raise Unsupported(f"the unknown C type `{t[1]}`")
    return types.kind(t, param)


def symbol_check(node):
    """A CError if the called C function is surely not in its library."""
    extern = node.extern
    if extern["library"] in ("c", "m") and os.name == "nt":
        return None
    found = has_symbol(extern["library"], extern["files"], extern["symbol"])
    if found is False:
        header = getattr(node, "c_header", None)
        where = f"`{header}` declares it, but " if header else ""
        return CError(
            f"the C library `{extern['library']}` has no function `{extern['symbol']}`",
            "not in the library",
            f"{where}the installed library does not have it; check the name and the "
            "library's version",
        )
    return None


# ------------------------------------------------------------ loading


def load_module(loader, node, importer, error):
    """`import c.NAME;` (compiler/modules.py): the Module of the library,
    made once, and the module `c` (std/c.gx) as `c` in the importer.
    `error(message, where, label, help, notes, path)` makes a compile error."""
    try:
        from compiler.modules import Module
    except ImportError:
        from modules import Module
    where = getattr(node, "module_position", (node.line, node.column, len(node.module)))
    parts = node.module.split(".")
    if len(parts) != 2:
        raise error(f"`{node.module}` is not a C library name", where, "not a C library",
                    "C libraries are imported as `c.NAME`, for example `import c.sqlite3;`",
                    None, importer.display)
    name = parts[1]
    key = "<c>:" + name
    module = loader.by_file.get(key)
    if module is None:
        try:
            program, display, files, constants = module_program(name)
        except CError as problem:
            raise error(problem.message, where, problem.label, problem.help, problem.notes,
                        importer.display)
        if program is None:
            module = loader.load(display, node, importer, node.module, True)
        else:
            module = Module(node.module, None, display, True, program)
        module.c_constants = constants
        module.c_added = set()
        module.c_library = name
        loader.by_file[key] = module
        helper_file = os.path.join(STD_DIR, "c.gx")
        module.c_helper = loader.load(helper_file, node, importer, "c", True)
    if "c" not in importer.imports:
        importer.imports["c"] = module.c_helper
    return module


def _used_names(node, found):
    """Every dotted name (`sqlite3.SQLITE_ROW`) used in `node`."""
    if isinstance(node, list):
        for item in node:
            _used_names(item, found)
        return
    if isinstance(node, str):
        if "." in node:
            found.add(node)
        return
    values = getattr(node, "__dict__", None)
    if values is None:
        return
    for key, value in values.items():
        if key in ("origin", "target", "main_module") or key.startswith("c_"):
            continue
        if isinstance(value, (list, str)) or hasattr(value, "__dict__"):
            _used_names(value, found)


def add_constants(modules):
    """Gives each C module the constants (`#define`s) the program uses."""
    modules = list(modules)
    for module in modules:
        names = set()
        for alias, target in getattr(module, "imports", {}).items():
            constants = getattr(target, "c_constants", None)
            if not constants:
                continue
            if not names:
                _used_names(module.program.statements, names)
            prefix = alias + "."
            for used in names:
                member = used[len(prefix):] if used.startswith(prefix) else None
                if member in constants and member not in target.c_added:
                    node = _constant(member, constants[member])
                    target.c_added.add(member)
                    if node is not None:
                        target.program.statements.append(node)
