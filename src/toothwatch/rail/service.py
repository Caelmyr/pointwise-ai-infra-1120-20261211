from ..inputs import OperatorError, span, token
from .contracts import Rail, actual_position, read_rail
from .zones import (define_zone, distance_card, flank_reference, locate_clearance,
                    ruler_marks, segment_audit, walk_zone, zone_keys)


def register(book, request):
    return book.record('rail', 'layout', Rail.parse(request).body())


def read(book, _request):
    return read_rail(book).body()


def status(book, _request):
    rail = read_rail(book)
    actual = actual_position(book, rail)
    at_gate = actual == rail.service_gate
    travel = book.last('flight')
    running = travel is not None and book.locate('arrival', travel['move']) is None
    epoch = book.last('epoch')
    return {'rail': rail.name, 'physical': actual, 'at_gate': at_gate, 'busy': running, 'zones': zone_keys(book),
            'active_epoch': epoch['epoch'] if epoch else None}


def allowance(book, request):
    rail = read_rail(book)
    current = actual_position(book, rail)
    target = rail.checked(request.get('physical'))
    stopped = request.get('stationary', False)
    if type(stopped) is not bool:
        raise OperatorError('stationary must be a boolean')
    if stopped and current != target:
        raise OperatorError('the carriage is not at the requested position')
    return {'current': current, 'target': target, 'delta': target-current,
            'remaining': [target - rail.left, rail.right - target]}


ACTIONS = {'rail-set': register, 'rail-read': read, 'rail-status': status, 'rail-zone': define_zone,
           'rail-zones-at': walk_zone, 'rail-distance': distance_card, 'rail-allowance': allowance}
WRITES = {'rail-set', 'rail-zone'}


def stop_window(book, request):
    rail = read_rail(book)
    low, high = span(request.get('window'), 'window')
    rail.checked(low)
    rail.checked(high)
    actual = actual_position(book, rail)
    target = max(low, min(actual, high))
    net = target - actual
    return {'window': [low, high], 'actual': actual, 'nearest': target, 'steps_to_window': abs(net),
            'closer_boundary': None if net == 0 else ('left' if net > 0 else 'right')}


def zone_proof(book, request):
    rail = read_rail(book)
    zone = book.need('zone', token(request.get('zone'), 'zone'))
    lo, hi = zone['window']
    x = actual_position(book, rail)
    return {'zone': zone, 'actual': x, 'contains': lo <= x <= hi, 'length_mm': rail.mm(hi - lo),
            'distance_from_gate': [lo - rail.service_gate, hi - rail.service_gate]}

ACTIONS.update({'rail-crossings': segment_audit, 'rail-clearance': locate_clearance,
                'rail-nearest': stop_window, 'rail-zone-proof': zone_proof})

ACTIONS.update({'rail-ruler': ruler_marks, 'rail-adjacent-reference': flank_reference})
