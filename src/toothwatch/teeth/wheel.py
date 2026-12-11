from dataclasses import dataclass

from ..inputs import OperatorError, fields, number, token


@dataclass(frozen=True)
class Wheel:
    name: str
    pitch: int
    offset: int
    sense: int
    sensor: str

    @classmethod
    def parse(cls, body):
        fields(body)
        name = token(body.get('wheel'), 'wheel')
        sensor = token(body.get('sensor'), 'sensor')
        pitch = number(body.get('pitch'), 'pitch', 2, 10**8)
        offset = number(body.get('offset', 0), 'offset') % pitch
        sense = number(body.get('sense', 1), 'sense', -1, 1)
        if sense == 0:
            raise OperatorError('wheel sense must be forward or reverse')
        return cls(name, pitch, offset, sense, sensor)

    def record(self):
        return {'wheel': self.name, 'pitch': self.pitch, 'offset': self.offset, 'sense': self.sense,
                'sensor': self.sensor}

    def phase(self, physical):
        return (self.sense * physical + self.offset) % self.pitch

    def residue(self, phase):
        return (self.sense * (phase - self.offset)) % self.pitch


def sample(raw, wheel):
    fields(raw)
    name = token(raw.get('wheel'), 'wheel')
    if name != wheel.name:
        raise OperatorError('sample wheel does not match its registry entry')
    frame = token(raw.get('frame'), 'frame')
    measured = raw.get('phase')
    state = raw.get('state', 'present')
    if state == 'present':
        measured = number(measured, 'phase', 0, wheel.pitch-1)
        residue = wheel.residue(measured)
    elif state in ('masked', 'unread') and measured is None:
        residue = None
    else:
        raise OperatorError('masked and unread samples must have no phase')
    return {'wheel': name, 'frame': frame, 'phase': measured, 'state': state, 'residue': residue,
            'pitch': wheel.pitch}
