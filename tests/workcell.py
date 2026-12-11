import unittest

from toothwatch.desk import HANDLERS
from toothwatch.folio.service import Book


class Workcell(unittest.TestCase):
    def setUp(self):
        self.book = Book([])
        self.op('rail-set', rail='bench', bounds=[-2, 52], initial=28, service_gate=0, tick_mm=[2, 3])

    def op(self, name, **fields):
        return HANDLERS[name](self.book, fields)

    def setup_run(self, **values):
        return self.op('tooth-run', **{'run': 'shift', 'window': [2, 45], 'marker': 'target', **values})

    def set_datum(self, **values):
        spec = {'epoch': 'a', 'anchor': 36, 'raw_at_anchor': 0, 'direction': -1, 'scale': 2,
                'gauge': 'ruler', 'observed_physical': 28, 'observed_raw': 16}
        return self.op('datum-set', **{**spec, **values})

    def use_wheel(self, **values):
        return self.op('tooth-enroll', **{'wheel': 'reverse', 'sensor': 'blue', 'pitch': 8, 'sense': -1,
                                         'offset': 3, **values})

    def move(self, name, physical, purpose='scan', **values):
        return self.op('move-plan', **{'run': 'shift', 'move': name, 'physical': physical, 'purpose': purpose, **values})

    def run_move(self, name, physical, purpose='scan', **values):
        planned = self.move(name, physical, purpose, **values)
        self.op('move-go', move=name, controller='motor')
        return self.op('move-arrive', move=name, gauge='linear', observed_raw=planned['controller_target'])

    def camera(self, **values):
        return self.op('camera-set', **{'camera': 'glass', 'ceiling': 255, 'minimum_pixels': 2,
                                       'minimum_mean': [100, 1], **values})

    def photo(self, **values):
        return self.op('camera-snap', **{'exposure': 'photo1', 'camera': 'glass', 'run': 'shift',
                                        'move': 'move1', 'marker': 'target', 'physical': 34,
                                        'pixels': [100, None, 110], **values})

    def reader(self, **values):
        return self.op('gate-enroll', **{'reader': 'g1', 'base': -2, 'sector_ticks': 24, 'guard_modulus': 7, **values})

    def gate(self, **values):
        return self.op('gate-read', **{'reader': 'g1', 'run': 'shift', 'move': 'gate1', 'proof': 'ref1',
                                       'sector': 1, 'guard': 4, 'marker': 'target', **values})
