import re

TYPES = ("int", "float")
OPERATORS = ("+", "-", "*", "/")

# A NUMBER must end cleanly; anything else starting with a digit (3abc, 1.2.3) is BAD.
TOKEN_PATTERN = re.compile(r"""
    (?P<SKIP>\s+)
  | (?P<NUMBER>[0-9]+(?:\.[0-9]+)?(?![A-Za-z0-9_.]))
  | (?P<BAD>[0-9][A-Za-z0-9_.]*)
  | (?P<WORD>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<OPERATOR>[+\-*/])
  | (?P<ASSIGN>=)
  | (?P<SEMICOLON>;)
  | (?P<ILLEGAL>.)
""", re.VERBOSE)


# ---------- Phase 1: Lexical analysis ----------
def tokenize(source):
    """Return (tokens, error). error is None when the input is clean."""
    tokens = []
    for match in TOKEN_PATTERN.finditer(source):
        kind, value, column = match.lastgroup, match.group(), match.start() + 1
        if kind == "SKIP":
            continue
        if kind == "ILLEGAL":
            return tokens, f"Lexical error: illegal character '{value}' at column {column}."
        if kind == "BAD":
            return tokens, f"Lexical error: malformed word '{value}' at column {column}."
        if kind == "WORD":
            kind = "KEYWORD" if value in TYPES else "IDENTIFIER"
        tokens.append({"type": kind, "value": value, "column": column})
    return tokens, None


# ---------- Phase 2: Symbol table ----------
def build_symbol_table(tokens):
    """One row per declared name; the first declaration wins."""
    table, seen = [], set()
    for current, following in zip(tokens, tokens[1:]):
        if current["type"] == "KEYWORD" and following["type"] == "IDENTIFIER":
            name = following["value"]
            if name not in seen:
                seen.add(name)
                table.append({"id": len(table) + 1, "name": name,
                              "type": current["value"]})
    return table


# ---------- Phase 3: Recursive-descent parser ----------
class ParseError(Exception):
    pass


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def error(self, expected):
        token = self.peek()
        if token:
            found, column = f"'{token['value']}'", token["column"]
        else:
            last = self.tokens[-1]
            found, column = "end of input", last["column"] + len(last["value"])
        raise ParseError(f"Syntax error at token {self.pos + 1} (column {column}): "
                         f"expected {expected}, but found {found}.")

    def match(self, condition, expected):
        token = self.peek()
        if token is None or not condition(token):
            self.error(expected)
        self.pos += 1
        return token

    def program(self):
        self.decl()
        while self.peek() is not None:
            self.decl()

    def decl(self):
        self.match(lambda t: t["type"] == "KEYWORD", "a type (int or float)")
        self.match(lambda t: t["type"] == "IDENTIFIER", "an identifier")
        self.match(lambda t: t["type"] == "ASSIGN", "'='")
        self.expr()
        self.match(lambda t: t["type"] == "SEMICOLON", "an operator or ';'")

    def expr(self):
        self.term()
        self.rest()

    def rest(self):
        # The loop plays the part of LL(1) row "rest": on an operator it
        # continues (rest -> op term rest); otherwise it stops (rest -> ε).
        while self.peek() and self.peek()["value"] in OPERATORS:
            self.pos += 1
            self.term()

    def term(self):
        self.match(lambda t: t["type"] in ("IDENTIFIER", "NUMBER"),
                   "an identifier or a number")


def parse(tokens):
    """Return (success, message)."""
    if not tokens:
        return False, "Syntax error at token 1 (column 1): expected a type (int or float), but the input is empty."
    try:
        Parser(tokens).program()
    except ParseError as error:
        return False, str(error)
    return True, "Syntax is correct. The input was parsed successfully."


# ---------- Phase 4: FIRST and FOLLOW (computed by hand) ----------
def first_follow():
    # decl is the start symbol, so FOLLOW(decl) holds $.
    # expr and rest end just before ';'.
    # term is followed by FIRST(rest) without ε, plus FOLLOW(rest).
    return [
        {"nt": "decl", "first": "{ type }", "follow": "{ $ }"},
        {"nt": "expr", "first": "{ id, num }", "follow": "{ ; }"},
        {"nt": "rest", "first": "{ +, -, *, /, ε }", "follow": "{ ; }"},
        {"nt": "term", "first": "{ id, num }", "follow": "{ +, -, *, /, ; }"},
    ]


# ---------- Phase 5: LL(1) table and table-driven parse ----------
NON_TERMINALS = ("decl", "expr", "rest", "term")
TERMINALS = ("type", "id", "=", "num", "+", "-", "*", "/", ";", "$")


def ll1_table():
    """Hand-built table: (non-terminal, lookahead) -> right-hand side."""
    table = {
        ("decl", "type"): ["type", "id", "=", "expr", ";"],
        ("expr", "id"): ["term", "rest"],
        ("expr", "num"): ["term", "rest"],
        ("rest", ";"): [],  # ε
        ("term", "id"): ["id"],
        ("term", "num"): ["num"],
    }
    for op in OPERATORS:
        table[("rest", op)] = [op, "term", "rest"]
    return table


def ll1_grid():
    table = ll1_table()

    def cell(nt, terminal):
        rhs = table.get((nt, terminal))
        return "" if rhs is None else f"{nt} → {' '.join(rhs) or 'ε'}"

    return [(nt, [cell(nt, t) for t in TERMINALS]) for nt in NON_TERMINALS]


def _terminal(token):
    """Map a token to the grammar terminal it stands for."""
    names = {"KEYWORD": "type", "IDENTIFIER": "id", "NUMBER": "num"}
    return names.get(token["type"], token["value"])


def split_statements(tokens):
    """Cut the token list after each ';' (input is already syntax-checked)."""
    statements, current = [], []
    for token in tokens:
        current.append(token)
        if token["type"] == "SEMICOLON":
            statements.append(current)
            current = []
    return statements


def ll1_trace(tokens):
    """Table-driven parse of one statement. Returns the trace rows."""
    table = ll1_table()
    stack = ["$", "decl"]
    symbols = [_terminal(t) for t in tokens] + ["$"]
    words = [t["value"] for t in tokens] + ["$"]
    rows, i = [], 0
    while stack:
        top, look = stack[-1], symbols[i]
        row = {"step": len(rows) + 1, "stack": " ".join(stack),
               "input": " ".join(words[i:])}
        rows.append(row)
        if top == "$" and look == "$":
            row["action"] = "ACCEPT"
            break
        if top == look:
            row["action"] = f"match {words[i]}"
            stack.pop()
            i += 1
        elif (top, look) in table:
            rhs = table[(top, look)]
            row["action"] = f"{top} → {' '.join(rhs) or 'ε'}"
            stack.pop()
            stack.extend(reversed(rhs))
        else:
            row["action"] = "ERROR"
            break
    return rows


# ---------- Phase 6: Shift-reduce parse of the expression ----------
def expression_of(statement):
    """Tokens between '=' and ';' in 'type id = expr ;'."""
    return statement[3:-1]


def shift_reduce_trace(tokens):
    """Bottom-up parse using E -> E op E | id | num, reducing left first."""
    stack = ["$"]
    words = [t["value"] for t in tokens] + ["$"]
    kinds = [_terminal(t) for t in tokens] + ["$"]
    shifted = []  # terminal kind of each stack item, to tell id/num from E
    rows, i = [], 0

    def record(action):
        rows.append({"stack": " ".join(stack), "input": " ".join(words[i:]),
                     "action": action})

    while True:
        if shifted and shifted[-1] in ("id", "num"):
            record(f"reduce E → {shifted[-1]}")
            stack[-1], shifted[-1] = "E", "E"
        elif (len(shifted) >= 3 and shifted[-1] == "E"
              and shifted[-2] in OPERATORS and shifted[-3] == "E"):
            op = shifted[-2]
            record(f"reduce E → E {op} E")
            del stack[-3:], shifted[-3:]
            stack.append("E")
            shifted.append("E")
        elif words[i] != "$":
            record(f"shift {words[i]}")
            stack.append(words[i])
            shifted.append(kinds[i])
            i += 1
        else:
            record("ACCEPT" if shifted == ["E"] else "ERROR")
            return rows


# ---------- Phase 7: Three-address code ----------
def generate_tac(tokens):
    """Return instructions as tuples (result, left, op, right)."""
    code, count = [], 0
    for statement in split_statements(tokens):
        target = statement[1]["value"]
        expr = [t["value"] for t in expression_of(statement)]
        current = expr[0]
        for op, operand in zip(expr[1::2], expr[2::2]):
            count += 1
            temp = f"t{count}"
            code.append((temp, current, op, operand))
            current = temp
        code.append((target, current, None, None))
    return code


def format_tac(code):
    return [f"{r} = {a}" if op is None else f"{r} = {a} {op} {b}"
            for r, a, op, b in code]


# ---------- Bonus: constant folding ----------
def _number(text):
    """Return the int or float value of a constant, or None for a name."""
    if re.fullmatch(r"-?[0-9]+", text):
        return int(text)
    if re.fullmatch(r"-?[0-9]+\.[0-9]+(e[+-]?[0-9]+)?|-?[0-9]+e[+-]?[0-9]+", text):
        return float(text)
    return None


def _fold(x, op, y):
    if op == "+":
        return x + y
    if op == "-":
        return x - y
    if op == "*":
        return x * y
    if y == 0:
        return None  # leave division by zero in the code
    if isinstance(x, int) and isinstance(y, int):
        quotient = abs(x) // abs(y)  # C-style: truncate toward zero
        return quotient if (x < 0) == (y < 0) else -quotient
    return x / y


def optimize_tac(code):
    """Fold constant operations and carry the results into later lines."""
    constants, result = {}, []
    for target, left, op, right in code:
        left = constants.get(left, left)
        right = constants.get(right, right)
        if op is not None:
            x, y = _number(left), _number(right)
            if x is not None and y is not None:
                try:
                    value = _fold(x, op, y)
                except OverflowError:
                    value = None
                if value is not None and str(value) not in ("inf", "-inf", "nan"):
                    left, op, right = str(value), None, None
        # Only temporaries are propagated; they are assigned exactly once.
        if op is None and re.fullmatch(r"t[0-9]+", target) and _number(left) is not None:
            constants[target] = left
        result.append((target, left, op, right))
    return result


# ---------- Phase 8: Target code ----------
def generate_target(code):
    mnemonics = {"+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV"}
    lines = []
    for result, left, op, right in code:
        lines.append(f"LOAD R1, {left}")
        if op is not None:
            lines.append(f"{mnemonics[op]} R1, {right}")
        lines.append(f"STORE R1, {result}")
    return lines
