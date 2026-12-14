"""Array types, as the compiler writes them.

A type is a string: `INT_TYPE`, `FLOAT_TYPE`, `STRING_TYPE`, `BOOL_TYPE`, `CHAR_TYPE`,
and an array of any type `T` is `T + "[]"`, so `int[]` is `INT_TYPE[]` and
`int[][]` is `INT_TYPE[][]`. (A later class type `Point` will be `Point[]`
the same way.)
"""

BASE_NAMES = {
    "INT_TYPE": "int",
    "FLOAT_TYPE": "float",
    "STRING_TYPE": "string",
    "BOOL_TYPE": "bool",
    "CHAR_TYPE": "char",
    "VOID_TYPE": "void",
    "PY_TYPE": "py",  # a Python value (compiler/py_imports.py)
    "C_PTR_TYPE": "c.ptr",  # a C pointer (compiler/c_semantic.py)
}


def is_array(type_):
    return isinstance(type_, str) and type_.endswith("[]")


def element_type(type_):
    """The type of the elements of an array type."""
    return type_[:-2]


def array_of(type_):
    return type_ + "[]"


def type_text(type_):
    """How a type is written in Gexo: `int`, `string[]`, `float[][]`."""
    if type_ is None:
        return "?"
    depth = 0
    while is_array(type_):
        type_ = element_type(type_)
        depth += 1
    return BASE_NAMES.get(type_, type_) + "[]" * depth


def base_type(type_):
    """The type inside all the `[]`: `CHAR_TYPE` for `char[][]`."""
    while is_array(type_):
        type_ = element_type(type_)
    return type_
