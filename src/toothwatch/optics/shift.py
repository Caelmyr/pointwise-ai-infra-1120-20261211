from ..inputs import OperatorError, token
from ..rail.contracts import actual_position, read_rail
from ..teeth.api import read_run
from ..travel.contracts import compare_run, idle, used_move
from .photograph import Camera, binding


def enlist(book, request):
    read_rail(book)
    camera = Camera.parse(request)
    return book.record('camera', camera.name, camera.body())


def photo_report(book, request):
    rail = read_rail(book)
    run = read_run(book, request)
    tag = token(request.get('exposure'), 'exposure')
    camera = Camera.parse(book.need('camera', token(request.get('camera'), 'camera')))
    marker = token(request.get('marker'), 'marker')
    coordinate = rail.checked(request.get('physical'), 'image locator')
    command, arrival = used_move(book, request)
    compare_run(command, run['run'])
    quality = camera.inspect(request.get('pixels'))
    result = {'exposure': tag, 'run': run['run'], 'camera': camera.name, 'marker': marker, 'physical': coordinate,
              'move': command['move'], 'drive_epoch': command['epoch'], 'pixels': request['pixels'],
              'hit': marker == run['marker'] and quality['adequate'], 'quality': quality}
    if book.locate('exposure', tag) is not None:
        return book.record('exposure', tag, result)
    binding(command, arrival, result)
    if (not idle(book) or actual_position(book, rail) != arrival['physical']
            or book.last('arrival')['move'] != command['move']):
        raise OperatorError('carriage has left the arrived inspection slot')
    if any(row['move'] == command['move'] and row['camera'] == camera.name for row in book.kinds('exposure')):
        raise OperatorError('camera already used this movement for an exposure')
    return book.record('exposure', tag, result)


def exposure_log(book, request):
    run = read_run(book, request)['run']
    archived = [row for row in book.kinds('exposure') if row['run'] == run]
    return {'run': run, 'exposures': len(archived), 'matches': [row['physical'] for row in archived if row['hit']],
            'photos': archived}
