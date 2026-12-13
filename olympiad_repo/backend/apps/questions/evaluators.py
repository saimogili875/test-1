import json
import re
from decimal import Decimal, InvalidOperation


def normalize_symbolic_expression(expr: str) -> str:
    """Normalize a LaTeX/symbolic expression for exact equivalence comparison."""
    s = str(expr or '').strip()
    if s.startswith('$$') and s.endswith('$$') and len(s) >= 4:
        s = s[2:-2].strip()
    elif s.startswith('$') and s.endswith('$') and len(s) >= 2:
        s = s[1:-1].strip()
    s = re.sub(r'\s+', '', s)
    s = s.replace('\\cdot', '\\times').replace('*', '\\times')
    return s


def evaluate_multi_part_numerical(expected, raw_user_answer) -> bool:
    """Evaluate a multi-part numerical response against expected dict or list."""
    if not expected:
        return False

    parsed = raw_user_answer
    if isinstance(raw_user_answer, str):
        stripped = raw_user_answer.strip()
        if not stripped:
            return False
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parts = [p.strip() for p in stripped.split(',') if p.strip()]
            parsed = parts

    if isinstance(expected, dict):
        expected_items = list(expected.items())
        if isinstance(parsed, dict):
            for idx, (key, exp_val) in enumerate(expected_items):
                user_val = parsed.get(key)
                if user_val is None:
                    user_val = parsed.get(f'part_{idx + 1}')
                if user_val is None or str(user_val).strip() == '':
                    return False
                try:
                    if abs(Decimal(str(user_val).strip()) - Decimal(str(exp_val).strip())) > Decimal('0.0001'):
                        return False
                except (InvalidOperation, ValueError):
                    return False
            return True
        if isinstance(parsed, list) and len(parsed) == len(expected_items):
            for (_, exp_val), user_val in zip(expected_items, parsed):
                try:
                    if abs(Decimal(str(user_val).strip()) - Decimal(str(exp_val).strip())) > Decimal('0.0001'):
                        return False
                except (InvalidOperation, ValueError):
                    return False
            return True
        return False

    if isinstance(expected, list) and isinstance(parsed, list) and len(parsed) == len(expected):
        for exp_val, user_val in zip(expected, parsed):
            try:
                if abs(Decimal(str(user_val).strip()) - Decimal(str(exp_val).strip())) > Decimal('0.0001'):
                    return False
            except (InvalidOperation, ValueError):
                return False
        return True

    return False


def evaluate_symbolic_numerical(expected: str, raw_user_answer) -> bool:
    """Evaluate a symbolic numerical response with normalized LaTeX comparison."""
    exp_norm = normalize_symbolic_expression(expected)
    user_norm = normalize_symbolic_expression(raw_user_answer)
    return bool(exp_norm) and exp_norm == user_norm
