from dataclasses import dataclass
from fractions import Fraction

from ..inputs import OperatorError, number, span, token


@dataclass(frozen=True)
class Rail:
    name: str
    left: int
    right: int
    initial: int
    service_gate: int
    mm_num: int
    mm_den: int

    @classmethod
    def parse(cls, values):
        name = token(values.get('rail'), 'rail')
        left, right = span(values.get('bounds'), 'bounds', strict=True)
        if right - left > 10**7:
            raise OperatorError('the rail span exceeds the supported gauge')
        initial = number(values.get('initial'), 'initial', left, right)
        service = number(values.get('service_gate'), 'service_gate', left, right)
        ratio = values.get('tick_mm', [1, 1])
        if not isinstance(ratio, list) or len(ratio) != 2:
            raise OperatorError('tick_mm needs a numerator and denominator')
        mm = Fraction(number(ratio[0], 'numerator', 1, 10**5), number(ratio[1], 'denominator', 1, 10**5))
        return cls(name, left, right, initial, service, mm.numerator, mm.denominator)

    def body(self):
        return {'rail': self.name, 'bounds': [self.left, self.right], 'initial': self.initial,
                'service_gate': self.service_gate, 'tick_mm': [self.mm_num, self.mm_den]}

    def checked(self, x, label='position'):
        return number(x, label, self.left, self.right)

    def mm(self, steps):
        value = Fraction(steps * self.mm_num, self.mm_den)
        return [value.numerator, value.denominator]


def read_rail(book):
    return Rail.parse(book.need('rail', 'layout'))


def actual_position(book, rail):
    last_stop = book.last('arrival')
    return last_stop['physical'] if last_stop is not None else rail.initial
