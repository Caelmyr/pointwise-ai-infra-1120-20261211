from ..inputs import OperatorError, entries, fields, span, token
from ..rail.contracts import read_rail
from .wheel import Wheel, sample


def create_run(book, request):
    rail = read_rail(book)
    name = token(request.get('run'), 'run')
    low, high = span(request.get('window'), 'window')
    rail.checked(low)
    rail.checked(high)
    marker = token(request.get('marker'), 'marker')
    return book.record('run', name, {'run': name, 'rail': rail.name, 'window': [low, high], 'marker': marker})


def read_run(book, values):
    return book.need('run', token(values.get('run'), 'run'))


def stage_shipment(book, request):
    run = read_run(book, request)['run']
    shard = token(request.get('shard'), 'shard')
    material = entries(request.get('rows'), 'rows', 1)
    records = {}
    for raw in material:
        wheel_key = token(fields(raw).get('wheel'), 'wheel')
        wheel = Wheel.parse(book.need('wheel', wheel_key))
        evidence = sample(raw, wheel)
        key = f"{wheel_key}/{evidence['frame']}"
        known = records.setdefault(key, evidence)
        if known != evidence:
            raise OperatorError('same wheel frame contains conflicting observations')
    for key, evidence in sorted(records.items()):
        book.record('phase', f'{run}/{key}', dict(evidence, run=run))
    notice = {'run': run, 'shard': shard, 'frames': sorted(records)}
    return book.record('shard', f'{run}/{shard}', notice)


def samples(book, run):
    order = sorted((row for row in book.kinds('phase') if row['run'] == run),
                   key=lambda row: (row['wheel'], row['frame']))
    return order


def receipt(book, request):
    run = read_run(book, request)['run']
    shard = token(request.get('shard'), 'shard')
    proof = book.need('shard', f'{run}/{shard}')
    return dict(proof, readings=[book.need('phase', f'{run}/{key}') for key in proof['frames']])


def read_frame(book, request):
    run = read_run(book, request)['run']
    wheel = token(request.get('wheel'), 'wheel')
    frame = token(request.get('frame'), 'frame')
    recorded = book.need('phase', f'{run}/{wheel}/{frame}')
    proof = []
    for row in book.kinds('shard'):
        if row['run'] == run and f'{wheel}/{frame}' in row['frames']:
            proof.append(row['shard'])
    return {'sample': recorded, 'shards': sorted(proof), 'registry': book.need('wheel', wheel)}


def wheel_inventory(book, request):
    run = read_run(book, request)['run']
    layout = {row['wheel']: row for row in book.kinds('wheel')}
    coverage = {name: {'present': [], 'masked': [], 'unread': []} for name in layout}
    for sample_row in samples(book, run):
        coverage[sample_row['wheel']][sample_row['state']].append(sample_row['frame'])
    return {'run': run, 'wheels': [{'registry': layout[name], 'coverage': coverage[name]} for name in sorted(layout)]}
