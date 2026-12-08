"""LaTeX-subset math for the handbook.

inline_html(tex)  -> ReportLab paragraph markup (Unicode symbols, italic variables, <sub>/<super>)
display(tex)      -> an Image flowable rendered with matplotlib mathtext (STIX fonts)
"""
from __future__ import annotations

import hashlib
import os
import re

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["mathtext.fontset"] = "stix"
from matplotlib.font_manager import FontProperties  # noqa: E402
from matplotlib.mathtext import math_to_image  # noqa: E402

SYM = {
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "cdot": "·", "times": "×", "lceil": "⌈", "rceil": "⌉",
    "lfloor": "⌊", "rfloor": "⌋", "sum": "Σ", "in": "∈", "notin": "∉", "alpha": "α", "beta": "β", "tau": "τ",
    "rho": "ρ", "sigma": "σ", "phi": "φ", "eta": "η", "mu": "μ", "lambda": "λ", "epsilon": "ε", "theta": "θ",
    "Delta": "Δ", "delta": "δ", "infty": "∞", "neq": "≠", "approx": "≈", "to": "→", "rightarrow": "→",
    "Rightarrow": "⇒", "Leftrightarrow": "⇔", "Longleftrightarrow": "⇔", "ldots": "…", "dots": "…",
    "quad": " ", "qquad": "  ", ",": " ", ";": " ", " ": " ", "{": "{", "}": "}",
    "pm": "±", "mid": "|", "forall": "∀", "exists": "∃", "subseteq": "⊆", "cup": "∪", "cap": "∩",
    "lvert": "|", "rvert": "|", "%": "%", "#": "#", "_": "_", "prod": "Π", "partial": "∂", "nabla": "∇",
    "bowtie": "⋈", "Pi": "Π", "pi": "π", "omega": "ω", "Omega": "Ω", "gamma": "γ", "Gamma": "Γ", "kappa": "κ",
}
FUNCS = {"max", "min", "log", "exp", "round", "argmin", "argmax", "mean", "Poisson", "seq"}


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class _P:
    def __init__(self, s):
        self.s, self.i = s, 0

    def group(self):
        """Parse one argument: {...} or a single token."""
        s = self.s
        while self.i < len(s) and s[self.i] == " ":
            self.i += 1
        if self.i < len(s) and s[self.i] == "{":
            depth, j = 0, self.i
            while j < len(s):
                if s[j] == "{":
                    depth += 1
                elif s[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            inner = s[self.i + 1:j]
            self.i = j + 1
            return conv(inner)
        if self.i < len(s) and s[self.i] == "\\":
            return self.token()
        if self.i < len(s):
            c = s[self.i]
            self.i += 1
            return f"<i>{_esc(c)}</i>" if c.isalpha() else _esc(c)
        return ""

    def raw_group(self):
        s = self.s
        while self.i < len(s) and s[self.i] == " ":
            self.i += 1
        if s[self.i] == "{":
            j = s.index("}", self.i)
            out = s[self.i + 1:j]
            self.i = j + 1
            return out
        c = s[self.i]
        self.i += 1
        return c

    def token(self):
        s = self.s
        m = re.match(r"\\([A-Za-z]+|.)", s[self.i:])
        name = m.group(1)
        self.i += len(m.group(0))
        if name in ("left", "right", "big", "Big", "bigl", "bigr", "displaystyle", "limits"):
            return ""
        if name in ("text", "mathrm", "operatorname", "textrm"):
            return _esc(self.raw_group().replace("\\_", "_"))
        if name in ("mathbf", "boldsymbol"):
            return f"<b>{self.group()}</b>"
        if name == "mathbb":
            g = self.raw_group()
            return {"Z": "ℤ", "R": "ℝ", "N": "ℕ"}.get(g, g)
        if name == "frac":
            a, b = self.group(), self.group()
            return f"{a}/{b}" if len(re.sub('<[^>]+>', '', a)) <= 1 and len(re.sub('<[^>]+>', '', b)) <= 2 else f"({a})/({b})"
        if name == "sqrt":
            return f"√({self.group()})"
        if name in ("hat", "widehat"):
            return self.group() + "̂"
        if name in ("bar", "overline"):
            return self.group() + "̄"
        if name == "tilde":
            return self.group() + "̃"
        if name in FUNCS:
            return name
        if name in SYM:
            return SYM[name]
        if name == "_":
            return "_"
        return _esc(name)


def conv(tex: str) -> str:
    p = _P(tex)
    out = []
    s = tex
    while p.i < len(s):
        c = s[p.i]
        if c == "\\":
            out.append(p.token())
        elif c == "_":
            p.i += 1
            out.append(f"<sub>{p.group()}</sub>")
        elif c == "^":
            p.i += 1
            out.append(f"<super>{p.group()}</super>")
        elif c in "{}":
            p.i += 1
        elif c.isalpha():
            m = re.match(r"[A-Za-z]+", s[p.i:])
            w = m.group(0)
            p.i += len(w)
            out.append(w if w in FUNCS else f"<i>{w}</i>")
        else:
            out.append(_esc(c))
            p.i += 1
    return "".join(out)


def inline_html(tex: str) -> str:
    return conv(tex.strip())


MATHDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figs", "math")


def _mt(tex: str) -> str:
    """Map LaTeX that matplotlib's mathtext lacks onto equivalents it understands."""
    for a, b in ((r"\texttt", r"\mathtt"),
                 (r"\displaystyle", ""), (r"\,", r"\ "), (r"\!", ""), (r"\quad", r"\ \ \ "),
                 (r"\qquad", r"\ \ \ \ \ \ "), (r"\operatorname", r"\mathrm"), (r"\tfrac", r"\frac"),
                 (r"\dfrac", r"\frac")):
        tex = tex.replace(a, b)
    tex = re.sub(r"\\[Bb]ig[lr]?(?![a-zA-Z])", "", tex)
    tex = re.sub(r"\\le(?![a-zA-Z])", r"\\leq", tex)
    tex = re.sub(r"\\ge(?![a-zA-Z])", r"\\geq", tex)
    tex = re.sub(r"\\ne(?![a-zA-Z])", r"\\neq", tex)
    return tex


def display(tex: str, frame_w: float, size: float = 11.5):
    from reportlab.platypus import Image, Table, TableStyle
    os.makedirs(MATHDIR, exist_ok=True)
    key = hashlib.sha1(f"{tex}|{size}".encode()).hexdigest()[:16]
    path = os.path.join(MATHDIR, key + ".png")
    if not os.path.exists(path):
        math_to_image(f"${_mt(tex.strip())}$", path, prop=FontProperties(size=size), dpi=400, format="png")
    from reportlab.lib.utils import ImageReader
    iw, ih = ImageReader(path).getSize()
    w, h = iw * 72 / 400, ih * 72 / 400
    if w > frame_w * 0.96:
        w, h = frame_w * 0.96, h * frame_w * 0.96 / w
    img = Image(path, width=w, height=h)
    t = Table([[img]], colWidths=[frame_w])
    t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 3),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t
