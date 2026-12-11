from ..datum.contracts import Datum, active_datum
from ..rail.contracts import read_rail
from ..teeth.api import read_run
from .contracts import read_move
from .driving import acknowledge, cancel, dispatch, plan


def current_report(book, request):
    command = read_move(book, request)
    rail = read_rail(book)
    saved = command['move']
    live = book.locate('flight', saved)
    arrived = book.locate('arrival', saved)
    cancelled = book.locate('void', saved)
    active = active_datum(book, rail)
    flags = {'arrived': bool(arrived), 'in_flight': live is not None and arrived is None,
             'withdrawn': bool(cancelled), 'current_address': command['epoch'] == active.name}
    return {'command': command, 'dispatch': live, 'readback': arrived, 'cancelled': cancelled, 'flags': flags}


def travel_account(book, request):
    rail = read_rail(book)
    run = read_run(book, request)['run']
    look = [row for row in book.kinds('arrival') if row['run'] == run]
    distance = sum(row['distance'] for row in look)
    return {'run': run, 'distance': distance, 'millimetres': rail.mm(distance), 'successful': sum(r['at_target'] for r in look),
            'missed': sum(not row['at_target'] for row in look), 'visits': [row['physical'] for row in look]}


def outstanding(book, request):
    run = read_run(book, request)['run']
    active = active_datum(book, read_rail(book)).name
    plans = []
    for item in book.kinds('plan'):
        key = item['move']
        if item['run'] == run and book.locate('arrival', key) is None and book.locate('void', key) is None:
            disposition = 'moving' if book.locate('flight', key) is not None else 'waiting'
            plans.append({'move': key, 'destination': item['physical'], 'status': disposition,
                          'epoch': item['epoch'], 'address_current': item['epoch'] == active})
    return {'run': run, 'pending': plans}


ACTIONS = {'move-plan': plan, 'move-go': dispatch, 'move-arrive': acknowledge, 'move-cancel': cancel,
           'move-record': current_report, 'move-cost': travel_account, 'move-pending': outstanding}
WRITES = {'move-plan', 'move-go', 'move-arrive', 'move-cancel'}


def direction_account(book, request):
    rail = read_rail(book)
    run = read_run(book, request)['run']
    selected = [row for row in book.kinds('arrival') if row['run'] == run]
    totals = {'forward': 0, 'backward': 0, 'stationary': 0}
    by_epoch = {}
    changes = 0
    prior = None
    for row in selected:
        change = row['physical'] - row['from']
        if change > 0:
            totals['forward'] += change
        elif change < 0:
            totals['backward'] -= change
        else:
            totals['stationary'] += 1
        if change:
            sense = change > 0
            changes += prior is not None and prior != sense
            prior = sense
        epoch = row['epoch']
        by_epoch[epoch] = by_epoch.get(epoch, 0) + row['distance']
    return {'run': run, 'ticks': totals, 'reversals': changes, 'epochs': by_epoch,
            'distance_mm': rail.mm(totals['backward'] + totals['forward'])}


def dispatch_checks(book, request):
    rail = read_rail(book)
    command = read_move(book, request)
    datum = Datum.read(book.need('epoch', command['epoch']), rail)
    stop = datum.decode(command['controller_target'])
    archived = book.locate('arrival', command['move'])
    return {'move': command['move'], 'epoch': datum.name, 'wire_destination': stop,
            'command_matches': stop == command['physical'], 'gauge_stop': archived and archived['physical'],
            'wire_in_bounds': rail.left <= stop <= rail.right}


def replay_report(book, request):
    report = current_report(book, request)
    plan = report['command']
    result = report['readback']
    verdict = None if result is None else result['physical'] == plan['physical']
    return {'move': plan['move'], 'planned': plan['physical'], 'measured': result and result['physical'],
            'in_flight': report['flags']['in_flight'], 'measured_at_requested_point': verdict}


ACTIONS.update({'move-directions': direction_account, 'move-wire-check': dispatch_checks, 'move-replay': replay_report})


def movement_footprint(book, request):
    run = read_run(book, request)['run']
    stops = [row for row in book.kinds('arrival') if row['run'] == run]
    points = sorted({point for row in stops for point in (row['from'], row['physical'])})
    verified = sorted({row['physical'] for row in stops if row['at_target']})
    by_intent = {}
    for row in stops:
        kind = book.need('plan', row['move'])['purpose']
        report = by_intent.setdefault(kind, {'distance': 0, 'visits': 0, 'misses': 0})
        report['distance'] += row['distance']
        report['visits'] += 1
        report['misses'] += not row['at_target']
    return {'run': run, 'span': [points[0], points[-1]] if points else None, 'verified_stops': verified,
            'physical_bounds_seen': points, 'purpose': by_intent}


ACTIONS['move-footprint'] = movement_footprint
