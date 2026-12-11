class OperatorError(Exception):
    """The action cannot be accepted with the available line evidence."""


def token(raw, label):
    if not isinstance(raw, str) or not 1 <= len(raw) <= 48:
        raise OperatorError(f'{label} needs a short identifier')
    if any(not (c.isascii() and (c.isalnum() or c in '-_')) for c in raw):
        raise OperatorError(f'{label} contains an invalid identifier character')
    return raw


def number(raw, label, minimum=-10**9, maximum=10**9):
    if type(raw) is not int or not minimum <= raw <= maximum:
        raise OperatorError(f'{label} needs an integer between {minimum} and {maximum}')
    return raw


def fields(raw):
    if not isinstance(raw, dict):
        raise OperatorError('request needs a JSON object')
    return raw


def entries(raw, label, minimum=0, maximum=4096):
    if not isinstance(raw, list) or not minimum <= len(raw) <= maximum:
        raise OperatorError(f'{label} needs {minimum} to {maximum} entries')
    return raw


def span(raw, label, *, strict=False):
    left, right = [number(item, label) for item in entries(raw, label, 2, 2)]
    if right < left or (strict and right == left):
        raise OperatorError(f'{label} has reversed or empty bounds')
    return left, right
