from dataclasses import dataclass

from ..inputs import OperatorError, number, token


@dataclass(frozen=True)
class Datum:
    name: str
    anchor: int
    index: int
    sense: int
    steps: int
    instrument: str

    @classmethod
    def read(cls, body, rail):
        name = token(body.get('epoch'), 'epoch')
        anchor = rail.checked(body.get('anchor'), 'anchor')
        index = number(body.get('raw_at_anchor'), 'raw_at_anchor')
        sense = number(body.get('direction'), 'direction', -1, 1)
        if not sense:
            raise OperatorError('direction must be -1 or +1')
        steps = number(body.get('scale'), 'scale', 1, 1000)
        instrument = token(body.get('gauge'), 'gauge')
        return cls(name, anchor, index, sense, steps, instrument)

    def fields(self):
        return {'epoch': self.name, 'anchor': self.anchor, 'raw_at_anchor': self.index, 'direction': self.sense,
                'scale': self.steps, 'gauge': self.instrument}

    def encode(self, x):
        return self.index + (x - self.anchor) * self.steps * self.sense

    def decode(self, shaft):
        shaft = number(shaft, 'raw', -10**13, 10**13)
        offset, fraction = divmod(shaft - self.index, self.steps)
        if fraction:
            raise OperatorError('encoder reading is between physical ticks')
        return self.anchor + offset * self.sense


def active_datum(book, rail):
    fields = book.last('epoch')
    if fields is None:
        raise OperatorError('no active encoder datum in this archive')
    return Datum.read(fields, rail)
