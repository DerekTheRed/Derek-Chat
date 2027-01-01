"""Colors code for the text viewer. Run as "highlight.py <file name>" with the text as its input. It prints
a list for each line, with (start, length, color) for each part, or null for plain text. It uses Pygments if
that's installed, which knows more languages and details, and its own simpler rules if not."""
import json
import re
import sys
from functools import lru_cache

# The most specific name that's listed is used, so "Name.Function" comes before "Name"
CODE_COLORS = {
    "Comment": "#7d7d7d", "Comment.Preproc": "#c4a1ff", "Keyword": "#c4a1ff", "Keyword.Constant": "#f5b97f",
    "Keyword.Type": "#6fd3e0", "Literal": "#f5b97f", "Literal.String": "#9ad79a", "Literal.String.Escape": "#f5b97f",
    "Name.Function": "#7fb0ff", "Name.Class": "#7fb0ff", "Name.Namespace": "#7fb0ff", "Name.Builtin": "#6fd3e0",
    "Name.Exception": "#6fd3e0", "Name.Decorator": "#6fd3e0", "Name.Constant": "#f5b97f", "Name.Variable": "#f5b97f", "Name.Tag": "#7fb0ff",
    "Name.Attribute": "#6fd3e0", "Operator.Word": "#c4a1ff", "Generic.Heading": "#7fb0ff",
    "Generic.Subheading": "#7fb0ff", "Generic.Inserted": "#9ad79a", "Generic.Deleted": "#f87171",
}


@lru_cache(maxsize=None)
def color_of(kind):
    while kind:
        found = CODE_COLORS.get(".".join(kind))
        if found:
            return found
        kind = kind[:-1]
    return None


# ---------- without Pygments ----------

KEYWORDS = set("""abstract alignas alignof and as asm assert async await base begin bool boolean break byte case catch char
    checked class co_await co_return co_yield concept const const_cast constexpr continue crate decimal declare decltype
    def default defer del delegate delete do double dyn dynamic_cast elif else elseif elsif end endif enum event except
    explicit export extends extern fallthrough fi final finally fixed float fn for foreach friend from fun func function
    global go goto guard if impl implements implicit import in include inline instanceof int interface internal is lambda
    let local lock long loop match mod module move mut mutable namespace native new noexcept nonlocal not object of
    operator or out override package params pass private protected protocol pub public raise range readonly ref
    register reinterpret_cast repeat require requires rescue return sealed select self short signed sizeof static
    static_assert static_cast string struct super switch synchronized template then this throw throws trait transient
    try type typedef typeid typename typeof union unless unsafe unsigned until use using val var virtual void volatile
    wchar_t when where while with xor yield auto size_t echo done esac exit extends_from signal extends uint8_t uint16_t
    uint32_t uint64_t int8_t int16_t int32_t int64_t i8 i16 i32 i64 u8 u16 u32 u64 f32 f64 usize isize""".split())
SQL = set("""add all alter and as asc begin between by case check column commit constraint create cross database default
    delete desc distinct drop else end exists foreign from full group having if in index inner insert into is join key
    left like limit not null offset on or order outer primary references replace right rollback select set table then
    transaction trigger union unique update values view when where with integer text blob real varchar int""".split())
CONSTANTS = {"true", "false", "null", "none", "nil", "undefined", "nullptr", "nan"}

C_LIKE = set("""c h cc cpp cxx hh hpp hxx ino cs java js mjs cjs jsx ts tsx vue svelte kt kts scala groovy gradle go rs swift
    m mm dart zig v sv php proto glsl hlsl frag vert shader wgsl cu cuh json5 json jsonl ipynb d sol scss less qml
    css qss tf hcl""".split())
HASH = set("""py pyw pyi rb pl pm r jl sh bash zsh fish ps1 psm1 yaml yml toml cfg conf properties env ini cmake mk make
    dockerfile makefile gemfile rakefile vagrantfile nim ex exs awk graphql gql gd nix tf hcl php gitignore dockerignore
    editorconfig desktop service""".split())
DASHES = set("sql lua luau hs ada vhd vhdl elm".split())
SEMICOLON = set("asm s lisp el clj cljs scm ini".split())
PERCENT = set("tex bib erl hrl".split())
MARKUP = set("xml svg html htm xhtml vue svelte".split())

COMMENT, STRING, NUMBER = CODE_COLORS["Comment"], CODE_COLORS["Literal.String"], CODE_COLORS["Literal"]
KEYWORD, NAME, SPECIAL = CODE_COLORS["Keyword"], CODE_COLORS["Name.Function"], CODE_COLORS["Name.Builtin"]


def simple_parts(text, name):
    """Good enough for most languages: comments, text, numbers, keywords and the names of functions.
    Returns (color or None, text) pairs, or None if it doesn't know the kind of file."""
    ending = name.rpartition(".")[2].lower()  # the whole name if there's no dot, like Makefile
    if ending in ("diff", "patch"):
        colors = {"+": STRING, "-": CODE_COLORS["Generic.Deleted"], "@": SPECIAL}
        return [(colors.get(line[:1]), line) for line in text.splitlines(keepends=True)]
    if ending in MARKUP:
        rules = [(COMMENT, r"<!--.*?(?:-->|\Z)"), (NAME, r"</?[A-Za-z][\w:.-]*|/?>"),
                 (SPECIAL, r"[A-Za-z_:@][\w:.-]*(?==[\"'])"), (STRING, r"(?<==)\"[^\"]*\"|(?<==)'[^']*'"),
                 (NUMBER, r"&#?\w+;")]
    else:
        comments = []
        if ending in C_LIKE:
            comments += [r"/\*.*?(?:\*/|\Z)", r"//[^\n]*"]
        if ending in HASH:
            comments.append(r"(?<![\w$&{])\#[^\n]*")
        if ending in DASHES:
            comments += [r"--\[\[.*?(?:\]\]|\Z)", r"--[^\n]*"] if ending.startswith("lua") else [r"--[^\n]*"]
        if ending in SEMICOLON:
            comments.append(r";[^\n]*")
        if ending in PERCENT:
            comments.append(r"(?<!\\)%[^\n]*")
        if ending in ("vb", "vbs"):
            comments.append(r"'[^\n]*")
        if ending in ("bat", "cmd"):
            comments.append(r"(?im:^[ \t]*(?:rem\b|::)[^\n]*)")
        if not comments:
            return None
        rules = [(COMMENT, "|".join(comments)),
                 (STRING, r'"""(?:\\.|[^\\])*?(?:"""|\Z)|\'\'\'(?:\\.|[^\\])*?(?:\'\'\'|\Z)|"(?:\\.|[^"\\\n])*"?')]
        if ending not in ("rs", "asm", "s", "tex", "lisp", "el", "clj", "cljs", "scm", "vb", "vbs"):  # it means other things there
            rules.append((STRING, r"'(?:\\.|[^'\\\n])*'?"))
        else:
            rules.append((STRING, r"'(?:\\.[^'\n]{0,8}|[^'\\\n])'"))
        if ending in ("js", "mjs", "cjs", "jsx", "ts", "tsx", "go", "vue", "svelte"):
            rules.append((STRING, r"`(?:\\.|[^`\\])*`?"))
        if ending in ("c", "h", "cc", "cpp", "cxx", "hh", "hpp", "hxx", "ino", "cs", "m", "mm", "cu", "cuh"):
            rules.append((KEYWORD, r"(?m:^[ \t]*\#[ \t]*\w+)"))
        rules += [(SPECIAL, r"@[A-Za-z_][\w.]*"), (NUMBER, r"\$\{?\w+\}?|\\[A-Za-z]+" if ending in HASH | PERCENT else r"\\[A-Za-z]+"),
                  (NUMBER, r"(?<![\w.])(?:0[xXbBoO][\da-fA-F_']+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)[a-zA-Z%]{0,4}")]
    rules.append(("word", r"[A-Za-z_]\w*"))
    pattern = re.compile("|".join(f"(?P<r{i}>{rule})" for i, (_, rule) in enumerate(rules)), re.DOTALL)
    words, parts, last, before = SQL if ending == "sql" else KEYWORDS, [], 0, ""
    for found in pattern.finditer(text):
        color, value = rules[int(found.lastgroup[1:])][0], found.group()
        if color == "word":
            word = value.lower() if ending == "sql" else value
            following = text[found.end():found.end() + 20].lstrip(" \t")[:1]
            if ending in MARKUP:
                color = None
            elif word.lower() in CONSTANTS:
                color = NUMBER
            elif word in words and following != ":" or word in words and ending in ("py", "pyi", "pyw"):
                color = KEYWORD
            elif following == "(" or before in ("def", "class", "function", "fn", "func", "fun", "struct", "enum",
                                                "interface", "trait", "namespace", "module", "import", "impl"):
                color = NAME
            elif following in (":", "=") and ending in ("yaml", "yml", "toml", "ini", "cfg", "conf", "css", "scss",
                                                        "less", "qss", "properties", "env", "desktop", "service"):
                color = SPECIAL
            else:
                color = None
            before = value
        elif color != COMMENT:
            before = ""
        parts += [(None, text[last:found.start()]), (color, value)]
        last = found.end()
    return [*parts, (None, text[last:])]


# ---------- with it ----------

def parts_of(text, name):
    try:
        from pygments.lexers import get_lexer_for_filename
        from pygments.util import ClassNotFound
    except ImportError:  # "pip install pygments" adds it
        return simple_parts(text, name)
    try:
        lexer = get_lexer_for_filename(name, text[:5000], stripnl=False, ensurenl=False)
    except ClassNotFound:
        return simple_parts(text, name)
    return ((color_of(tuple(kind)), value) for kind, value in lexer.get_tokens(text))


def color_lines(text, name):
    parts = parts_of(text, name)
    if parts is None:
        return None
    lines, column = [[]], 0
    for color, value in parts:
        for number, part in enumerate(value.split("\n")):
            if number:
                lines.append([])
                column = 0
            # Counted like Qt does, where most emojis take two
            length = len(part) if part.isascii() else len(part.encode("utf-16-le")) // 2
            if color and length:
                lines[-1].append((column, length, color))
            column += length
    return lines


if __name__ == "__main__":
    print(json.dumps(color_lines(sys.stdin.buffer.read().decode("utf-8", "replace"), sys.argv[1])))