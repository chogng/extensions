"""Bounded numeric formula evaluation for a newly serialized openpyxl workbook."""

import io
import operator
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext
from xml.etree import ElementTree as ET
from zipfile import ZipFile


class BookError(Exception):
    pass


TOKEN = re.compile(
    r"(?:SUM|MIN|MAX|COUNT|AVERAGE|ROUND)(?=\()|[A-Z]{1,3}[0-9]+|[0-9]+(?:\.[0-9]+)?|[()+*/^,:%-]"
)
BINARY = {
    "+": (1, operator.add),
    "-": (1, operator.sub),
    "*": (2, operator.mul),
    "/": (2, operator.truediv),
    "^": (3, operator.pow),
}


def formula(value, point, lookup=None):
    """Parse the same closed grammar for write validation and explicit recalculation."""
    if (
        not isinstance(value, str)
        or not value.startswith("=")
        or not 2 <= len(value) <= 512
    ):
        raise BookError("Use a formula beginning with = and up to 512 characters.")
    tokens = TOKEN.findall(value[1:])
    if "".join(tokens) != value[1:]:
        raise BookError(
            "Use local A1 references, arithmetic, SUM, MIN, MAX, COUNT, AVERAGE or ROUND."
        )
    stream = iter(tokens)
    current = next(stream, None)
    invalid = BookError("Check the formula syntax and function arguments.")

    def take():
        nonlocal current
        old, current = current, next(stream, None)
        if old is None:
            raise invalid
        return old

    def scalar(v):
        if v is None:
            return Decimal(0)
        if isinstance(v, Decimal):
            return v
        raise BookError("Arithmetic requires a number or one numeric cell.")

    def function(name, args):
        if name == "ROUND":
            number, digits = map(scalar, args)
            if abs(digits) > 100:
                raise BookError("ROUND precision exceeds 100 digits.")
            return number.quantize(
                Decimal(1).scaleb(-int(digits)), rounding=ROUND_HALF_UP
            )
        values = [
            n
            for arg in args
            for n in (arg if isinstance(arg, list) else [arg])
            if isinstance(n, Decimal)
        ]
        if name == "COUNT":
            return Decimal(len(values))
        if name == "AVERAGE":
            return sum(values, Decimal(0)) / len(values)
        if name == "SUM":
            return sum(values, Decimal(0))
        return (min if name == "MIN" else max)(values, default=Decimal(0))

    def expression(level=0):
        sign = take() if current in ("+", "-") else None
        token = take()
        if token == "(":
            result = expression()
            if take() != ")":
                raise invalid
        elif token.isalpha():
            if take() != "(":
                raise invalid
            args = [expression()]
            while current == ",":
                take()
                args.append(expression())
            if take() != ")" or (token == "ROUND" and len(args) != 2):
                raise invalid
            result = function(token, args) if lookup else None
        elif token[0].isalpha():
            first = point(token)
            last = None
            if current == ":":
                take()
                last = point(take())
            result = lookup(first, last) if lookup else None
        elif token[0].isdigit():
            result = Decimal(token)
        else:
            raise invalid
        if sign and lookup:
            result = scalar(result) * (-1 if sign == "-" else 1)
        if current == "%":
            take()
            if lookup:
                result = scalar(result) / 100
        # Excel applies unary minus before powers and equal priorities left to right.
        while current in BINARY and BINARY[current][0] >= level:
            op = take()
            priority, apply = BINARY[op]
            rhs = expression(priority + 1)
            if lookup:
                left, right = scalar(result), scalar(rhs)
                if op == "^" and abs(right) > 10000:
                    raise BookError("Exponent exceeds calculation limits.")
                result = apply(left, right)
        return result

    result = expression()
    if current is not None:
        raise invalid
    return scalar(result) if lookup else None


def recalculate(book, data, point):
    """Preserve formula expressions and populate only their numeric cached values."""
    budget = 200000
    sheets = {}
    for sheet in book.worksheets:
        memo = {}
        active = set()

        def cell(key):
            nonlocal budget
            budget -= 1
            if budget < 0 or len(active) >= 64:
                raise BookError("Calculation exceeds the reference or depth limit.")
            if key in active:
                raise BookError("Circular formula reference.")
            if key in memo:
                return memo[key]
            c = sheet._cells.get(key)
            if c is None or c.value is None:
                return None
            if c.data_type == "e":
                raise BookError("Referenced cell contains an Excel error.")
            if c.data_type != "f":
                if c.data_type == "d":
                    raise BookError("Date expressions require Excel.")
                return (
                    Decimal(str(c.value)) if type(c.value) in (int, float) else c.value
                )
            active.add(key)
            try:
                result = formula(c.value, point, lookup)
                if not result.is_finite() or abs(result) > Decimal("1e307"):
                    raise BookError("Result outside numeric limits.")
                memo[key] = result
                return result
            except (ArithmeticError, RecursionError, ValueError) as exc:
                raise BookError(
                    f"Cannot calculate {c.coordinate}. Check divisors and numeric limits."
                ) from exc
            finally:
                active.remove(key)

        def lookup(first, last):
            if last is None:
                return cell(first)
            top, left = first
            bottom, right = last
            if (
                top > bottom
                or left > right
                or (bottom - top + 1) * (right - left + 1) > 10000
            ):
                raise BookError("Use a forward range of up to 10000 cells.")
            return [
                cell((r, c))
                for r in range(top, bottom + 1)
                for c in range(left, right + 1)
            ]

        with localcontext() as ctx:
            ctx.prec = 34
            ctx.Emax = 307
            values = {}
            for key, c in sheet._cells.items():
                if c.data_type == "f":
                    try:
                        values[c.coordinate] = format(cell(key), ".15g")
                    except BookError as exc:
                        raise BookError(f"{sheet.title}!{c.coordinate}: {exc}") from exc
            if values:
                sheets[sheet.path.lstrip("/")] = values

    output = io.BytesIO()
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with ZipFile(io.BytesIO(data)) as src, ZipFile(output, "w") as dst:
        for part in src.infolist():
            content = src.read(part)
            values = sheets.pop(part.filename, None)
            if values:
                root = ET.fromstring(content)
                for item in root.iter(ns + "c"):
                    address = item.get("r")
                    if address in values and item.find(ns + "f") is not None:
                        cached = item.find(ns + "v")
                        if cached is None:
                            cached = ET.SubElement(item, ns + "v")
                        cached.text = values.pop(address)
                if values:
                    raise BookError("Formula cache did not match the saved worksheet.")
                content = ET.tostring(root, encoding="utf-8")
            dst.writestr(part, content)
    if sheets:
        raise BookError("Formula worksheet not found.")
    return output.getvalue()
