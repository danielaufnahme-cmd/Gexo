"""Readable compile-time error messages.

A Diagnostic describes one error: what went wrong, where (line, column and
length of the mistake), a short label shown under the caret, an optional help
line with a suggested fix and optional notes that point at other places (for
example where a variable was first declared).

The lexer and parser raise SyntaxError and the semantic pass raises
SemanticError, as before. Each error carries its Diagnostic in
`error.diagnostic`; str(error) stays a one-line message ending in
"at line L, column C".
"""

import os
import sys

# The standard library (std/*.gx next to the compiler). Messages name its
# files `<std>/math.gx`.
STD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "std")
STD_PREFIX = "<std>/"


def source_file(path):
    """The file to open for a path as messages show it."""
    if path and path.startswith(STD_PREFIX):
        return os.path.join(STD_DIR, *path[len(STD_PREFIX):].split("/"))
    return path


class Note:
    """A secondary message, optionally pointing at a place in the source."""

    def __init__(self, message, line=None, column=None, length=1, label=None, file=None):
        self.message = message
        self.line = line
        self.column = column
        self.length = length
        self.label = label
        # The file the place is in when it is not the error's file:
        # a module's display path, or MAIN_FILE for the main program.
        self.file = file


# Note.file for a place in the main program (whose path only the caller knows).
MAIN_FILE = object()


class Diagnostic:
    def __init__(
        self,
        kind,
        message,
        line,
        column,
        length=1,
        label=None,
        help=None,
        notes=None,
    ):
        self.kind = kind  # "syntax" or "semantic"
        self.message = message
        self.line = line
        self.column = column
        self.length = max(1, length or 1)
        self.label = label
        self.help = help
        self.notes = notes or []

    def one_line(self):
        if self.line is None:
            return self.message
        return f"{self.message} at line {self.line}, column {self.column}"


def make_error(error_class, diagnostic):
    error = error_class(diagnostic.one_line())
    error.diagnostic = diagnostic
    return error


# ---------------------------------------------------------------- suggestions


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (char_a != char_b),
                )
            )
        previous = current
    return previous[-1]


def closest_name(name, candidates):
    """The most similar candidate, or None if nothing is close enough."""
    best = None
    best_distance = None
    limit = max(1, len(name) // 3)
    for candidate in sorted(set(candidates)):
        if candidate == name:
            continue
        distance = edit_distance(name.lower(), candidate.lower())
        if name.lower() == candidate.lower():
            distance = 0
        if distance <= limit and (best_distance is None or distance < best_distance):
            best = candidate
            best_distance = distance
    return best


# ------------------------------------------------------------------ rendering

COLORS = {
    "error": "\033[1;31m",
    "gutter": "\033[1;34m",
    "help": "\033[1;36m",
    "note": "\033[1;32m",
    "bold": "\033[1m",
    "reset": "\033[0m",
}


def use_color(stream=None):
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    return hasattr(stream, "isatty") and stream.isatty()


class _Painter:
    def __init__(self, color):
        self.color = color

    def __call__(self, style, text):
        if not self.color or not text:
            return text
        return f"{COLORS[style]}{text}{COLORS['reset']}"


def _visual(text):
    return text.replace("\t", "    ")


def _snippet(lines, line, column, length, label, marker, style, paint, width, path):
    """Source line with an underline: returns a list of output lines."""
    out = []
    pad = " " * width
    out.append(f"{pad}{paint('gutter', '-->')} {path}:{line}:{column}")
    out.append(f"{pad} {paint('gutter', '|')}")
    if 1 <= line <= len(lines):
        text = lines[line - 1]
    else:
        text = ""
    start = max(0, column - 1)
    if start > len(text):
        start = len(text)
    end = min(len(text), start + length)
    if end <= start:
        end = start + 1  # point just after the end of the line
    before = _visual(text[:start])
    marked = _visual(text[start:end]) if end <= len(text) else " "
    number = str(line).rjust(width)
    out.append(f"{paint('gutter', number + ' |')} {_visual(text)}".rstrip())
    underline = " " * len(before) + marker * max(1, len(marked))
    if label:
        underline += " " + label
    out.append(f"{pad} {paint('gutter', '|')} {paint(style, underline)}")
    return out


def _note_source(note, filename, lines, main_path):
    """The file name and source lines a note points into."""
    file = note.file
    if file is MAIN_FILE:
        file = main_path
    if file is None or file == filename:
        return filename, lines
    try:
        with open(source_file(file), "r", errors="replace") as f:
            return file, f.read().splitlines()
    except (OSError, TypeError):
        return file, []


def render(diagnostic, source, filename, color=False, main_path=None):
    """Render a diagnostic like Rust/Elm: header, location, source, caret, help."""
    paint = _Painter(color)
    lines = source.splitlines()
    shown = [diagnostic.line or 1] + [n.line for n in diagnostic.notes if n.line]
    width = len(str(max(shown)))
    pad = " " * width

    out = [
        f"{paint('error', 'error')}{paint('bold', ': ' + diagnostic.message)}"
    ]
    if diagnostic.line is not None:
        out += _snippet(
            lines,
            diagnostic.line,
            diagnostic.column,
            diagnostic.length,
            diagnostic.label,
            "^",
            "error",
            paint,
            width,
            filename,
        )

    for note in diagnostic.notes:
        if note.line is None:
            out.append(f"{pad} {paint('gutter', '=')} {paint('bold', 'note')}: {note.message}")
            continue
        out.append(f"{pad} {paint('gutter', '|')}")
        out.append(f"{paint('note', 'note')}: {note.message}")
        note_file, note_lines = _note_source(note, filename, lines, main_path)
        out += _snippet(
            note_lines,
            note.line,
            note.column,
            note.length,
            note.label,
            "-",
            "note",
            paint,
            width,
            note_file,
        )

    if diagnostic.help:
        out.append(f"{pad} {paint('gutter', '|')}")
        help_lines = diagnostic.help.split("\n")
        out.append(f"{paint('help', 'help')}: {help_lines[0]}")
        for extra in help_lines[1:]:
            out.append(f"      {extra}")
    return "\n".join(out)


def format_error(error, path, color=None):
    """Text the CLI prints for a SyntaxError/SemanticError from compiling `path`."""
    if color is None:
        color = use_color()
    diagnostic = getattr(error, "diagnostic", None)
    if diagnostic is None:
        kind = "Syntax error" if isinstance(error, SyntaxError) else "Semantic error"
        return f"{kind}: {error}"
    # An error in an imported module names its file in `error.path`.
    main_path = path
    path = getattr(error, "path", None) or path
    try:
        with open(source_file(path), "r", errors="replace") as f:
            source = f.read()
    except (OSError, TypeError):
        source = ""
    return render(diagnostic, source, path, color=color, main_path=main_path)


def format_runtime_error(info, source_path=None, color=None):
    """Text the CLI prints for a runtime error the GVM reported as JSON
    (`gvm --json-errors`): the source line with the mistake underlined, a
    help line and the calls that led there. Without a place, or when the
    source cannot be read, one plain line: `Runtime error: ... at f.gx:7:17`."""
    if color is None:
        color = use_color()
    message = info.get("error", "unknown error")
    line, column = info.get("line"), info.get("col")
    filename = info.get("file")

    def place(line, column, file=None):
        file = file or filename
        if file:
            return f"{file}:{line}:{column}"
        return f"line {line}, column {column}"

    if line is None or column is None:
        return f"Runtime error: {message}"
    source = None
    for path in (source_path, filename):
        if not path:
            continue
        try:
            with open(source_file(path), "r", errors="replace") as f:
                source = f.read()
            break
        except OSError:
            continue
    if source is None:
        return f"Runtime error: {message} at {place(line, column)}"

    diagnostic = Diagnostic(
        "runtime", message, line, column, info.get("len") or 1, info.get("label"), info.get("help")
    )
    out = [render(diagnostic, source, filename or source_path, color=color)]
    paint = _Painter(color)
    for frame in info.get("stack", []):
        times = f" ({frame['repeat']} times)" if frame.get("repeat", 1) > 1 else ""
        out.append(
            f"{paint('note', 'note')}: called from `{frame['function']}` at "
            f"{place(frame['line'], frame['col'], frame.get('file'))}{times}"
        )
    if info.get("more"):
        out.append(f"{paint('note', 'note')}: ... and {info['more']} more calls")
    return "\n".join(out)
