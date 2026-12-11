from fractions import Fraction

from ..inputs import entries, token
from ..rail.contracts import read_rail
from ..teeth.api import read_run
from .photograph import Camera, exposure_stats
from .shift import enlist, exposure_log, photo_report


def read_photo(book, request):
    return book.need('exposure', token(request.get('exposure'), 'exposure'))


def inspect_pixels(book, request):
    camera = Camera.parse(book.need('camera', token(request.get('camera'), 'camera')))
    return {'camera': camera.name, **camera.inspect(request.get('pixels'))}


def spot(book, request):
    run = read_run(book, request)['run']
    x = read_rail(book).checked(request.get('physical'))
    observed = [row for row in book.kinds('exposure') if row['run'] == run and row['physical'] == x]
    return {'run': run, 'physical': x, 'positive_exposures': [row['exposure'] for row in observed if row['hit']],
            'capture_epochs': sorted({row['drive_epoch'] for row in observed}), 'count': len(observed)}


ACTIONS = {'camera-set': enlist, 'camera-snap': photo_report, 'camera-receipt': read_photo, 'camera-log': exposure_log,
           'camera-assay': inspect_pixels, 'camera-spot': spot}
WRITES = {'camera-set', 'camera-snap'}


def quality_report(book, request):
    run = read_run(book, request)['run']
    collected = [row for row in book.kinds('exposure') if row['run'] == run]
    stats = {}
    for row in collected:
        quality = row['quality']
        total = stats.setdefault(row['camera'], {'shots': 0, 'good': 0, 'pixels': 0, 'mean_mass': Fraction(0)})
        total['shots'] += 1
        total['good'] += quality['adequate']
        total['pixels'] += quality['measured_pixels']
        total['mean_mass'] += Fraction(*quality['mean']) * quality['measured_pixels']
    for total in stats.values():
        aggregate = total.pop('mean_mass') / total['pixels']
        total['mean'] = [aggregate.numerator, aggregate.denominator]
    return {'run': run, 'camera_quality': stats}


def photo_line(book, request):
    exposure = read_photo(book, request)
    plan = book.need('plan', exposure['move'])
    flight = book.need('flight', exposure['move'])
    measured = book.need('arrival', exposure['move'])
    return {'exposure': exposure['exposure'], 'run': exposure['run'], 'drive_epoch': measured['epoch'],
            'plan_position': plan['physical'], 'sent_raw': flight['sent_raw'], 'readback_raw': measured['observed_raw'],
            'camera_position': exposure['physical'], 'received_position': measured['physical'],
            'position_consistent': measured['physical'] == exposure['physical'] == plan['physical']}


def shot_delta(book, request):
    reference = book.need('exposure', token(request.get('reference'), 'reference'))
    comparison = read_photo(book, request)
    chosen_quality = comparison['quality']
    older_quality = reference['quality']
    change = Fraction(*chosen_quality['mean']) - Fraction(*older_quality['mean'])
    return {'exposure': comparison['exposure'], 'reference': reference['exposure'],
            'same_camera': comparison['camera'] == reference['camera'],
            'measured_pixels_delta': chosen_quality['measured_pixels'] - older_quality['measured_pixels'],
            'mean_delta': [change.numerator, change.denominator]}


ACTIONS.update({'camera-quality': quality_report, 'camera-lineage': photo_line, 'camera-delta': shot_delta})


def exposure_card(book, request):
    exposure = read_photo(book, request)
    camera = Camera.parse(book.need('camera', exposure['camera']))
    run = read_run(book, {'run': exposure['run']})
    diagnostics = exposure_stats(camera, exposure['pixels'])
    return {'exposure': exposure['exposure'], 'camera': camera.body(), 'statistics': diagnostics,
            'inspected': exposure['physical'], 'requested_marker': run['marker'], 'seen_marker': exposure['marker'],
            'matches_requested_marker': exposure['marker'] == run['marker'], 'positive': exposure['hit']}


def inspect_camera_sweep(book, request):
    camera = Camera.parse(book.need('camera', token(request.get('camera'), 'camera')))
    reads = entries(request.get('frames'), 'frames', 1, 64)
    good = []
    for i, pixels in enumerate(reads):
        status = exposure_stats(camera, pixels)
        good.append({'frame': i, 'statistics': status})
    return {'camera': camera.name, 'frames': good, 'all_adequate': all(frame['statistics']['adequate'] for frame in good)}


ACTIONS.update({'camera-exposure-card': exposure_card, 'camera-test-card': inspect_camera_sweep})
