"""Bounded scalar function grammar for plotting. Never evaluates source code."""
import ast
import math
import operator
import re

_NUMBER = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_FUNCTIONS = {"sin": math.sin, "cos": math.cos, "tan": math.tan, "exp": math.exp,
              "log": math.log, "ln": math.log, "sqrt": math.sqrt, "abs": abs, "Abs": abs}
_CONSTANTS = {"pi": math.pi, "e": math.e}
_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Pow: math.pow}


def plot_function(expression):
    """Return a numeric evaluator and polynomial degree (None for non-polynomials)."""
    raw = str(expression or "").strip().strip("$").removeprefix("y=").strip()
    if not raw or len(raw) > 120:
        raise ValueError("函数表达式为空或过长。")
    tokens = re.findall(_NUMBER + r"|[a-zA-Z]+|\*\*|\S", raw)
    pieces = []
    previous = ""
    if any(token not in {"x", "pi", "e", "(", ")", "+", "-", "*", "/", "**", "^"}
           and token not in _FUNCTIONS and not re.fullmatch(_NUMBER, token)
           for token in tokens):
        raise ValueError("函数包含不支持的符号。")
    for token in tokens:
        if (previous in ("x", "pi", "e", ")") or previous and previous[0] in "0123456789.") and (
            token == "(" or token.isalpha()):
            pieces.append("*")
        pieces.append("**" if token == "^" else token)
        previous = token
    try:
        tree = ast.parse(" ".join(pieces), mode="eval")
    except (SyntaxError, ValueError) as exc:
        raise ValueError("函数表达式格式有误。") from exc
    if sum(1 for _ in ast.walk(tree)) > 80:
        raise ValueError("函数表达式过于复杂。")

    def build(node, depth=0):
        if depth > 14:
            raise ValueError("函数嵌套过深。")
        if isinstance(node, ast.Constant) and type(node.value) in (int, float) and abs(node.value) <= 1e6:
            value = float(node.value)
            return lambda x: value, 0
        if isinstance(node, ast.Name):
            if node.id == "x":
                return lambda x: x, 1
            if node.id in _CONSTANTS:
                return lambda x: _CONSTANTS[node.id], 0
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            child, degree = build(node.operand, depth + 1)
            return (child if isinstance(node.op, ast.UAdd) else lambda x: -child(x)), degree
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in _FUNCTIONS and len(node.args) == 1 and not node.keywords):
            fn = _FUNCTIONS[node.func.id]
            arg, _ = build(node.args[0], depth + 1)
            return lambda x: fn(arg(x)), None
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            left, a = build(node.left, depth + 1)
            right, b = build(node.right, depth + 1)
            op = _BINARY[type(node.op)]
            degree = None
            if isinstance(node.op, ast.Pow):
                if b == 0:
                    try:
                        exponent = right(0.)
                    except (ValueError, ArithmeticError) as exc:
                        raise ValueError("函数指数无效。") from exc
                    if not math.isfinite(exponent) or abs(exponent) > 12:
                        raise ValueError("函数指数超出范围。")
                    if a is not None and exponent >= 0 and exponent.is_integer():
                        degree = a * int(exponent)
            elif a is not None and b is not None:
                if isinstance(node.op, ast.Div):
                    degree = a if b == 0 else None
                else:
                    degree = a + b if isinstance(node.op, ast.Mult) else max(a, b)
            if degree is not None and degree > 8:
                raise ValueError("支持至多八次多项式。")
            return lambda x: op(left(x), right(x)), degree
        raise ValueError("函数图仅支持变量 x、常用数学函数及算术运算。")

    return build(tree.body)
