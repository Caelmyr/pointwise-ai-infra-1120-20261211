from ..datum.contracts import Datum, active_datum
from ..inputs import OperatorError, number, token
from ..rail.contracts import actual_position, read_rail
from ..teeth.api import read_run
from .contracts import idle, read_move


def plan(book, request):
    rail = read_rail(book)
    name = token(request.get('move'), 'move')
    target = rail.checked(request.get('physical'))
    run = read_run(book, request)
    purpose = request.get('purpose')
    if purpose == 'scan':
        low, high = run['window']
        if not low <= target <= high:
            raise OperatorError('scan movement must stay inside the run window')
    elif purpose == 'index':
        if target != rail.service_gate:
            raise OperatorError('index movement must stop at the service gate')
    else:
        raise OperatorError('purpose must be scan or index')
    saved = book.locate('plan', name)
    if saved is not None:
        if (saved['run'], saved['purpose'], saved['physical']) != (run['run'], purpose, target):
            raise OperatorError('move identity already binds another destination')
        return saved
    datum = active_datum(book, rail)
    body = {'move': name, 'run': run['run'], 'purpose': purpose, 'epoch': datum.name,
            'controller_target': datum.encode(target), 'physical': target}
    return book.record('plan', name, body)


def dispatch(book, request):
    rail = read_rail(book)
    command = read_move(book, request)
    key = command['move']
    controller = token(request.get('controller'), 'controller')
    earlier = book.locate('flight', key)
    if earlier is not None:
        if earlier['controller'] != controller:
            raise OperatorError('dispatch has an existing controller receipt')
        return earlier
    if book.locate('void', key) is not None:
        raise OperatorError('move was withdrawn before dispatch')
    datum = active_datum(book, rail)
    if datum.name != command['epoch']:
        raise OperatorError('move address belongs to an older datum')
    if not idle(book):
        raise OperatorError('carriage already has one movement in flight')
    issued = {'move': key, 'controller': controller, 'from': actual_position(book, rail),
              'epoch': command['epoch'], 'sent_raw': command['controller_target']}
    return book.record('flight', key, issued)


def acknowledge(book, request):
    rail = read_rail(book)
    command = read_move(book, request)
    name = command['move']
    live = book.need('flight', name)
    gauge = token(request.get('gauge'), 'gauge')
    raw = number(request.get('observed_raw'), 'observed_raw', -10**13, 10**13)
    original = Datum.read(book.need('epoch', live['epoch']), rail)
    actual = rail.checked(original.decode(raw), 'measured rail position')
    distance = abs(live['from'] - actual)
    report = {'move': name, 'run': command['run'], 'epoch': live['epoch'], 'gauge': gauge, 'from': live['from'],
              'observed_raw': raw, 'physical': actual, 'distance': distance, 'at_target': actual == command['physical']}
    return book.record('arrival', name, report)


def cancel(book, request):
    command = read_move(book, request)
    name = command['move']
    if book.locate('flight', name) is not None:
        raise OperatorError('issued movement already has physical consequences')
    actor = token(request.get('operator'), 'operator')
    reason = request.get('reason')
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 160:
        raise OperatorError('a withdrawal needs a short reason')
    return book.record('void', name, {'move': name, 'run': command['run'], 'operator': actor, 'reason': reason.strip()})
