from dataclasses import dataclass

from ..inputs import OperatorError, number, token


@dataclass(frozen=True)
class Reader:
    label: str
    base: int
    step: int
    wheel: int

    @classmethod
    def parse(cls, request, rail):
        label = token(request.get('reader'), 'reader')
        base = rail.checked(request.get('base'), 'index base')
        step = number(request.get('sector_ticks'), 'sector_ticks', 1, rail.right - rail.left + 1)
        if base != rail.left:
            raise OperatorError('index reader must start with the first rail tick')
        wheel = number(request.get('guard_modulus'), 'guard_modulus', 2, 31)
        return cls(label, base, step, wheel)

    def body(self):
        return {'reader': self.label, 'base': self.base, 'sector_ticks': self.step, 'guard_modulus': self.wheel}

    def sector(self, rail, index):
        count = (rail.right - self.base) // self.step
        index = number(index, 'sector', 0, count)
        start = self.base + self.step * index
        return [start, min(rail.right, start + self.step - 1)]

    def guard(self, index):
        return (index * 3 + 1) % self.wheel


def cut_window(sector, window):
    low = max(window[0], sector[0])
    high = min(window[1], sector[1])
    return [low, high] if low <= high else None
