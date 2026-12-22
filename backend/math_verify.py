"""Standalone deterministic equation solvability verification (optional sympy)."""
from __future__ import annotations

import ast
import math
import re
import unicodedata


def normalize_math(value):
    if type(value) in (int, float):
        return str(value)
    if not isinstance(value, str):
        return value
    value = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "^" + unicodedata.normalize("NFKC", m[0]), value)
    value = unicodedata.normalize("NFKC", value.strip()).strip("$").strip()
    value = re.sub(r"\^(?:\{\\circ\}|\\circ)", "°", value)
    for old, new in (
        (r"\left", ""),
        (r"\right", ""),
        (r"\cdot", "*"),
        (r"\times", "*"),
        (r"\div", "/"),
        ("−", "-"),
        ("×", "*"),
        ("÷", "/"),
        (r"\leq", "<="),
        (r"\geq", ">="),
        (r"\le", "<="),
        (r"\ge", ">="),
        ("≤", "<="),
        ("≥", ">="),
        (r"\,", ""),
    ):
        value = value.replace(old, new)
    while True:
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", value)
        updated = re.sub(r"\\sqrt\{([^{}]+)\}", r"sqrt(\1)", updated)
        if updated == value:
            break
        value = updated
    value = re.sub(r"\\(?:frac|dfrac|tfrac)([A-Za-z0-9])([A-Za-z0-9])", r"(\1)/(\2)", value)
    value = re.sub(r"\|([^|]+)\|", r"abs(\1)", value)
    return re.sub(r"\s+", "", value.replace("{", "(").replace("}", ")"))


def expression(source: str, variable, *, symbols=None):
    import sympy as sp

    source = normalize_math(source)
    if not isinstance(source, str) or not 1 <= len(source) <= 160:
        raise ValueError("表达式长度须在 1–160 字符之间。")
    source = source.replace("^", "**")
    source = re.sub(r"(?<=\d)(?=[a-zA-Z(])|(?<=\))(?=[a-zA-Z0-9(])", "*", source)
    source = re.sub(r"(?<![A-Za-z])" + re.escape(str(variable)) + r"(?=\()", str(variable) + "*", source)
    tree = ast.parse(source, mode="eval")
    if len(list(ast.walk(tree))) > 55:
        raise ValueError("表达式超出本机验算范围。")
    denominators = []

    def read(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if math.isfinite(node.value) and abs(node.value) <= 10**9:
                return sp.Rational(str(node.value))
        if isinstance(node, ast.Name):
            if node.id == str(variable):
                return variable
            if symbols and node.id in symbols:
                return symbols[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = read(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp):
            left, right = read(node.left), read(node.right)
            if isinstance(node.op, ast.Add):
                return sp.Add(left, right, evaluate=False)
            if isinstance(node.op, ast.Sub):
                return sp.Add(left, -right, evaluate=False)
            if isinstance(node.op, ast.Mult):
                return sp.Mul(left, right, evaluate=False)
            if isinstance(node.op, ast.Div):
                denominators.append(right)
                return sp.Mul(left, sp.Pow(right, -1, evaluate=False), evaluate=False)
            if isinstance(node.op, ast.Pow) and right.is_Integer and abs(right) <= 8:
                if right < 0:
                    denominators.append(left)
                return sp.Pow(left, right, evaluate=False)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1 and not node.keywords:
            if node.func.id == "sqrt":
                return sp.Pow(read(node.args[0]), sp.S.Half, evaluate=False)
            if node.func.id == "abs":
                return sp.Abs(read(node.args[0]), evaluate=False)
        raise ValueError("仅支持数、指定变量、四则、整数幂、sqrt 和 abs。")

    return read(tree.body), denominators


def check_equation_solvability(left_expr, right_expr, var_name="x", expected_values=None):
    """Verify an equation has finite real solutions and matches expected_values."""
    import sympy as sp

    try:
        x = sp.Symbol(var_name, real=True)
        left, _ = expression(str(left_expr), x)
        right, _ = expression(str(right_expr), x)
        if not (left - right).is_polynomial(x) or sp.degree(left - right, x) > 4:
            return True, "undetermined"
        actual = sp.solveset(left - right, x, domain=sp.S.Reals)
        if actual == sp.S.EmptySet:
            return False, "方程在实数范围内无解"
        if not isinstance(actual, sp.FiniteSet):
            return False, "方程解集非有限实数解"
        if expected_values is not None:
            exp_set = sp.FiniteSet(*(expression(str(v), x)[0].doit() for v in expected_values))
            if actual != exp_set:
                return False, f"方程解集 {actual} 与给定答案 {exp_set} 不一致"
        return True, "ok"
    except Exception:
        return True, "undetermined"


def equation_answer_error(stem: str, values: list[str]) -> str | None:
    """Only compare explicit solve-for prompts with complete, parseable answers."""
    if stem.count("=") != 1 or not re.search(r"解(?:一元[一二]次)?方程|方程.*的解|求\s*[a-z]\s*的值", stem):
        return None
    text = normalize_math(stem)
    if re.search(r"[<>]|[a-z]\([a-z]\)=", text):
        return None
    match = re.search(r"([a-zA-Z0-9.+*/^()-]+)=([a-zA-Z0-9.+*/^()-]+)", text)
    if not match or len(names := set(re.findall("[a-zA-Z]", match[0]))) != 1:
        return None
    var = names.pop()
    expected = []
    for value in values:
        for part in re.split(r"或|[,，、;；]", normalize_math(value).strip("。")):
            part = re.sub(rf"^{var}(?:_?[12])?=", "", part)
            if part == "无解" or not re.fullmatch(r"[0-9.+*/^()±-]+", part):
                return None
            expected.extend([part.replace("±", sign) for sign in ("+", "-")] if "±" in part else [part])
    if expected:
        ok, reason = check_equation_solvability(*match.groups(), var, expected)
        if not ok:
            return reason
    return None
