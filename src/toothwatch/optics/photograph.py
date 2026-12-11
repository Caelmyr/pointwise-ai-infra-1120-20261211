from dataclasses import dataclass
from fractions import Fraction

from ..inputs import OperatorError, entries, number, token


@dataclass(frozen=True)
class Camera:
    name: str
    max_sample: int
    min_good: int
    adequate: Fraction

    @classmethod
    def parse(cls, values):
        camera = token(values.get('camera'), 'camera')
        maximum = number(values.get('ceiling'), 'ceiling', 1, 65535)
        floor = number(values.get('minimum_pixels'), 'minimum_pixels', 1, 256)
        numerator, denominator = entries(values.get('minimum_mean'), 'minimum_mean', 2, 2)
        cut = Fraction(number(numerator, 'minimum_mean numerator', 0, 2**24),
                       number(denominator, 'minimum_mean denominator', 1, 2**20))
        if cut > maximum:
            raise OperatorError('camera threshold exceeds full scale')
        return cls(camera, maximum, floor, cut)

    def body(self):
        return {'camera': self.name, 'ceiling': self.max_sample, 'minimum_pixels': self.min_good,
                'minimum_mean': [self.adequate.numerator, self.adequate.denominator]}

    def inspect(self, raw):
        pixels = entries(raw, 'pixels', 1, 256)
        included = [number(value, 'pixel', 0, self.max_sample) for value in pixels if value is not None]
        count = len(included)
        if count < self.min_good:
            raise OperatorError('exposure has too few measured pixels')
        mean = Fraction(sum(included), count)
        return {'measured_pixels': count, 'masked_pixels': len(pixels)-count,
                'mean': [mean.numerator, mean.denominator], 'adequate': mean >= self.adequate}


def binding(move, readback, photo):
    if move['purpose'] != 'scan':
        raise OperatorError('reference gate visit does not make an inspection photo')
    if photo['physical'] != readback['physical']:
        raise OperatorError('image locator disagrees with the arrived physical slot')


def exposure_stats(camera, raw):
    evaluated = camera.inspect(raw)
    selected = sorted(value for value in raw if value is not None)
    saturation = sum(value == camera.max_sample for value in selected)
    middle = len(selected) // 2
    if len(selected) % 2:
        median = Fraction(selected[middle])
    else:
        median = Fraction(selected[middle-1] + selected[middle], 2)
    return {'minimum': selected[0], 'maximum': selected[-1], 'saturated': saturation,
            'median': [median.numerator, median.denominator], 'yield': [len(selected), len(raw)], **evaluated}
