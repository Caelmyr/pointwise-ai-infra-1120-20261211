from ..inputs import OperatorError, entries, fields, number, span, token
from ..rail.contracts import read_rail
from .api import create_run, read_frame, read_run, receipt, samples, stage_shipment, wheel_inventory
from .wheel import Wheel


def enroll(book, request):
    read_rail(book)
    wheel = Wheel.parse(request)
    previous = next((row for row in book.kinds('wheel') if row['sensor'] == wheel.sensor), None)
    if previous is not None and previous['wheel'] != wheel.name:
        raise OperatorError('sensor already identifies a different wheel')
    return book.record('wheel', wheel.name, wheel.record())


def read_samples(book, request):
    run = read_run(book, request)['run']
    wheel = request.get('wheel')
    rows = samples(book, run)
    state = request.get('state')
    if state is not None and state not in ('present', 'masked', 'unread'):
        raise OperatorError('unknown phase read status')
    if wheel is not None:
        book.need('wheel', token(wheel, 'wheel'))
        rows = [row for row in rows if row['wheel'] == wheel]
    if state is not None:
        rows = [row for row in rows if row['state'] == state]
    return {'run': run, 'rows': rows}


def check_coordinate(book, request):
    run = read_run(book, request)
    rail = read_rail(book)
    point = rail.checked(request.get('physical'))
    low, high = run['window']
    if not low <= point <= high:
        raise OperatorError('coordinate is outside the inspection window')
    readbacks = []
    for row in samples(book, run['run']):
        if row['state'] == 'present':
            readbacks.append({'wheel': row['wheel'], 'frame': row['frame'], 'ok': point % row['pitch'] == row['residue']})
    verdict = None if not readbacks else all(row['ok'] for row in readbacks)
    return {'run': run['run'], 'physical': point, 'checks': readbacks, 'verdict': verdict}


def arrivals(book, request):
    run = read_run(book, request)['run']
    rows = samples(book, run)
    tally = {wheel['wheel']: {'present': 0, 'masked': 0, 'unread': 0} for wheel in book.kinds('wheel')}
    for row in rows:
        tally[row['wheel']][row['state']] += 1
    return {'run': run, 'wheels': tally, 'shards': sorted(row['shard'] for row in book.kinds('shard') if row['run'] == run)}


def hardware_check(book, request):
    rail = read_rail(book)
    x = rail.checked(request.get('physical'))
    wheel = Wheel.parse(book.need('wheel', token(request.get('wheel'), 'wheel')))
    return {'wheel': wheel.name, 'physical': x, 'phase': wheel.phase(x), 'pitch': wheel.pitch}


ACTIONS = {'tooth-enroll': enroll, 'tooth-run': create_run, 'tooth-ship': stage_shipment, 'tooth-read': read_samples,
           'tooth-shard': receipt, 'tooth-point': check_coordinate, 'tooth-arrivals': arrivals, 'tooth-predict': hardware_check}
WRITES = {'tooth-enroll', 'tooth-run', 'tooth-ship'}


def phase_window(book, request):
    rail = read_rail(book)
    wheel = Wheel.parse(book.need('wheel', token(request.get('wheel'), 'wheel')))
    low, high = span(request.get('window'), 'window')
    rail.checked(low)
    rail.checked(high)
    pulse = number(request.get('phase'), 'phase', 0, wheel.pitch-1)
    residue = wheel.residue(pulse)
    first = low + (residue-low) % wheel.pitch
    n = (high - first) // wheel.pitch + 1 if first <= high else 0
    return {'wheel': wheel.name, 'window': [low, high], 'physical_residue': residue, 'count': n,
            'first': first if n else None, 'last': first + (n-1)*wheel.pitch if n else None,
            'period': wheel.pitch}


def registry_check(book, request):
    rail = read_rail(book)
    selected = Wheel.parse(book.need('wheel', token(request.get('wheel'), 'wheel')))
    contrast = []
    for row in entries(request.get('bench'), 'bench', 1, 100):
        point = rail.checked(fields(row).get('physical'))
        photogate = number(row.get('phase'), 'phase', 0, selected.pitch-1)
        predicted = selected.phase(point)
        contrast.append({'physical': point, 'photogate': photogate, 'predicted': predicted,
                         'exact_match': photogate == predicted})
    return {'wheel': selected.name, 'checks': contrast, 'passes': all(row['exact_match'] for row in contrast)}

ACTIONS.update({'tooth-frame': read_frame, 'tooth-registry': wheel_inventory,
                'tooth-window': phase_window, 'tooth-calibration': registry_check})
