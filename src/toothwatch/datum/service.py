from ..inputs import OperatorError, number, token
from ..rail.contracts import read_rail
from .calibration import (check_resting, directed_clearance, limit_sample, paired_witness,
                          recalibration_audit, survey, transition)
from .contracts import Datum, active_datum


def list_epochs(book, _request):
    return {'epochs': book.kinds('epoch')}


def raw_range(book, request):
    rail = read_rail(book)
    name = request.get('epoch')
    candidate = active_datum(book, rail) if name is None else Datum.read(book.need('epoch', token(name, 'epoch')), rail)
    left, right = candidate.encode(rail.left), candidate.encode(rail.right)
    return {'epoch': candidate.name, 'at_left': left, 'at_right': right, 'electrical': sorted([left, right])}


def projection(book, request):
    rail = read_rail(book)
    selected = request.get('epoch')
    if selected is None:
        datum = active_datum(book, rail)
    else:
        datum = Datum.read(book.need('epoch', token(selected, 'epoch')), rail)
    if 'physical' in request:
        physical = rail.checked(request['physical'])
        raw = datum.encode(physical)
        if 'raw' in request and number(request['raw'], 'raw', -10**13, 10**13) != raw:
            raise OperatorError('raw witness disagrees with the supplied physical coordinate')
    else:
        raw = request.get('raw')
        physical = rail.checked(datum.decode(raw))
    return {'epoch': datum.name, 'raw': raw, 'physical': physical}


def read(book, request):
    name = request.get('epoch')
    if name is None:
        name = active_datum(book, read_rail(book)).name
    return book.need('epoch', token(name, 'epoch'))


ACTIONS = {'datum-set': transition, 'datum-read': read, 'datum-list': list_epochs,
           'datum-point': projection, 'datum-range': raw_range, 'datum-survey': survey}
WRITES = {'datum-set'}

ACTIONS.update({'datum-pair': paired_witness, 'datum-compare': recalibration_audit, 'datum-admissible': limit_sample})

ACTIONS.update({'datum-clearance': directed_clearance, 'datum-resting': check_resting})
