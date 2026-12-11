from ..inputs import OperatorError, entries, fields, number, token
from ..rail.contracts import actual_position, read_rail
from .contracts import Datum, active_datum


def transition(book, request):
    rail = read_rail(book)
    proposed = Datum.read(request, rail)
    actual = rail.checked(request.get('observed_physical'), 'observed_physical')
    shaft = number(request.get('observed_raw'), 'observed_raw', -10**13, 10**13)
    if proposed.decode(shaft) != actual:
        raise OperatorError('proposed datum disagrees with the independent witness')
    name = proposed.name
    predecessor = request.get('previous')
    if predecessor is not None:
        token(predecessor, 'previous')
    report = dict(proposed.fields(), previous=predecessor, observed_physical=actual, observed_raw=shaft)
    if book.locate('epoch', name) is not None:
        return book.record('epoch', name, report)
    if actual_position(book, rail) != actual:
        raise OperatorError('witness is not at the carriage resting position')
    flight = book.last('flight')
    if flight is not None and book.locate('arrival', flight['move']) is None:
        raise OperatorError('datum cannot change while the carriage is moving')
    current = book.last('epoch')
    if (current and current['epoch']) != predecessor:
        raise OperatorError('previous datum does not match the current controller')
    return book.record('epoch', name, report)


def survey(book, request):
    rail = read_rail(book)
    name = request.get('epoch')
    current = active_datum(book, rail) if name is None else Datum.read(book.need('epoch', token(name, 'epoch')), rail)
    readings = entries(request.get('points'), 'points', 1, 128)
    report = []
    for reading in readings:
        fields(reading)
        x = rail.checked(reading.get('physical'))
        raw = number(reading.get('raw'), 'raw', -10**13, 10**13)
        expected = current.encode(x)
        report.append({'physical': x, 'raw': raw, 'offset_steps': raw-expected, 'matches': raw == expected})
    return {'epoch': current.name, 'checks': report, 'usable': all(check['matches'] for check in report)}


def paired_witness(book, request):
    rail = read_rail(book)
    first, second = entries(request.get('pair'), 'pair', 2, 2)
    coords = [rail.checked(fields(item).get('physical')) for item in (first, second)]
    shafts = [number(item.get('raw'), 'raw', -10**13, 10**13) for item in (first, second)]
    dx = coords[1] - coords[0]
    dy = shafts[1] - shafts[0]
    if dx == 0 or dy == 0:
        raise OperatorError('two distinct physical and encoder observations are required')
    ratio, remainder = divmod(dy, dx)
    if remainder or abs(ratio) > 1000:
        raise OperatorError('the witness does not support a whole encoder scale')
    return {'anchor': coords[0], 'raw_at_anchor': shafts[0], 'direction': 1 if ratio > 0 else -1,
            'scale': abs(ratio), 'witness': [{'physical': x, 'raw': raw} for x, raw in zip(coords, shafts)]}


def recalibration_audit(book, request):
    rail = read_rail(book)
    earlier = Datum.read(book.need('epoch', token(request.get('earlier'), 'earlier')), rail)
    later = Datum.read(book.need('epoch', token(request.get('later'), 'later')), rail)
    coords = entries(request.get('positions'), 'positions', 1, 200)
    mappings = []
    for supplied in coords:
        physical = rail.checked(supplied)
        old = earlier.encode(physical)
        new = later.encode(physical)
        mappings.append({'physical': physical, 'earlier_raw': old, 'later_raw': new, 'step_delta': new-old})
    return {'earlier': earlier.name, 'later': later.name, 'projections': mappings}


def limit_sample(book, request):
    rail = read_rail(book)
    epoch = active_datum(book, rail)
    cutoff = number(request.get('raw'), 'raw', -10**13, 10**13)
    raw_left, raw_right = sorted((epoch.encode(rail.left), epoch.encode(rail.right)))
    between = raw_left <= cutoff <= raw_right
    grid = (cutoff - epoch.index) % epoch.steps == 0
    return {'fits_range': between, 'on_tick': grid, 'eligible': between and grid, 'epoch': epoch.name,
            'physical': epoch.decode(cutoff) if between and grid else None}


def directed_clearance(book, request):
    rail = read_rail(book)
    current = active_datum(book, rail)
    shaft = number(request.get('raw'), 'raw', -10**13, 10**13)
    actual = rail.checked(current.decode(shaft))
    left, right = current.encode(rail.left), current.encode(rail.right)
    return {'epoch': current.name, 'raw': shaft, 'physical': actual,
            'to_left_steps': abs(shaft-left), 'to_right_steps': abs(shaft-right),
            'positive_steps_move_to': 'right' if current.sense > 0 else 'left',
            'to_left_mm': rail.mm(actual-rail.left), 'to_right_mm': rail.mm(rail.right-actual)}


def check_resting(book, request):
    rail = read_rail(book)
    actual = actual_position(book, rail)
    proposed = Datum.read(request, rail)
    witness = number(request.get('observed_raw'), 'observed_raw', -10**13, 10**13)
    intended = proposed.encode(actual)
    return {'proposed': proposed.name, 'physical': actual, 'observed': witness, 'expected': intended,
            'matches': witness == intended, 'error': witness - intended}
