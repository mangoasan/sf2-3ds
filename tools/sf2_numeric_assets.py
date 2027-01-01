"""Offline numeric RPN compiler, separate from Perk query/string evaluation.

Source-compatible arithmetic grammar of 4a214614. No eval(), folding, query
execution, unknown-name-to-zero fallback or recursive parameter expansion.
"""
import re
import struct

OPS = {'+': 2, '-': 3, '*': 4, '/': 5, '%': 6, '^': 7, '|': 8, 'sin': 9, 'max': 10}
PRECEDENCE = {'+': 1, '-': 1, '*': 2, '/': 2, '%': 2, '^': 3, '|': 3, 'sin': 4, 'max': 4}
TOKEN = re.compile(r'[0-9]+(?:\.[0-9]*)?|[A-Za-z_][A-Za-z_0-9]*|[()+*/%^|,\-]')


def compile_numeric(expression, inputs=()):
    """Compile the tested ASCII RPN grammar; unsupported forms fail explicitly.

    Unary +/- inserts zero at byte zero or immediately after '(' BEFORE
    whitespace removal. Commas do not flush the operator stack in the original:
    max(1+2,3/2) means RPN 1 2 3 2 / + max, which evaluates to 3.5.
    Exponents in numeric literals and leading-dot decimals are NOT supported by
    this RPN parser (4a2176ac's strtod is a different entry point).
    Explicit numeric input identifiers stand for caller-resolved values only.
    """
    expanded = []
    for i, char in enumerate(expression):
        if char in '+-' and (i == 0 or expression[i - 1] == '('):
            expanded.append('0')
        expanded.append(char)
    text = ''.join(''.join(expanded).split())
    tokens = TOKEN.findall(text)
    if ''.join(tokens) != text or not tokens:
        raise ValueError(f'unsupported numeric expression: {expression!r}')
    names = {name: i for i, name in enumerate(inputs)}
    if len(names) != len(inputs):
        raise ValueError('duplicate input names')
    code, operators = [], []
    expect_operand = True
    for i, token in enumerate(tokens):
        if token == '(':
            if not expect_operand:
                raise ValueError('implicit multiplication')
            operators.append(token)
        elif token == ')':
            if expect_operand:
                raise ValueError('missing operand')
            while operators and operators[-1] != '(':
                code.append((OPS[operators.pop()], 0, 0.0))
            if not operators:
                raise ValueError('unmatched parenthesis')
            operators.pop()
            if operators and operators[-1] in ('sin', 'max'):
                code.append((OPS[operators.pop()], 0, 0.0))
            expect_operand = False
        elif token == ',':
            if expect_operand or '(' not in operators:
                raise ValueError('invalid comma')
            expect_operand = True
        elif token in ('sin', 'max'):
            if not expect_operand or i + 1 == len(tokens) or tokens[i + 1] != '(':
                raise ValueError('invalid function')
            operators.append(token)
        elif token in OPS:
            if expect_operand:
                raise ValueError('missing operand')
            while operators and operators[-1] != '(' and (
                    PRECEDENCE[operators[-1]] > PRECEDENCE[token] or
                    PRECEDENCE[operators[-1]] == PRECEDENCE[token] and token != '^'):
                code.append((OPS[operators.pop()], 0, 0.0))
            operators.append(token)
            expect_operand = True
        else:
            if not expect_operand:
                raise ValueError('adjacent operands')
            if token in names:
                code.append((1, names[token], 0.0))
            else:
                try:
                    value = float(token)
                except ValueError as e:
                    raise ValueError(f'unsupported operand {token!r}') from e
                code.append((0, 0, value))
            expect_operand = False
    if expect_operand or '(' in operators:
        raise ValueError('incomplete expression')
    while operators:
        code.append((OPS[operators.pop()], 0, 0.0))
    depth = 0
    for op, _, _ in code:
        if op <= 1:
            depth += 1
        elif op != 9:
            if depth < 2:
                raise ValueError('wrong argument count')
            depth -= 1
        elif not depth:
            raise ValueError('missing sin argument')
    if depth != 1:
        raise ValueError('wrong argument count')
    return code


def pack_numeric(code):
    return b''.join(struct.pack('<IId', *instruction) for instruction in code)
