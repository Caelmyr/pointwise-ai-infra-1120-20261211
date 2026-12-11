from ..inputs import OperatorError, entries, number, span, token
from .contracts import read_rail


def zone_keys(book):
    return [zone['name'] for zone in book.kinds('zone')]


def define_zone(book, request):
    rail = read_rail(book)
    name = token(request.get('zone'), 'zone')
    low, high = span(request.get('window'), 'window')
    rail.checked(low, 'window lower bound')
    rail.checked(high, 'window upper bound')
    use = request.get('usage')
    if use not in ('inspection', 'transfer', 'reference'):
        raise OperatorError('unknown zone use')
    return book.record('zone', name, {'name': name, 'window': [low, high], 'usage': use})


def walk_zone(book, request):
    rail = read_rail(book)
    x = rail.checked(request.get('physical'))
    hits = [zone for zone in book.kinds('zone') if zone['window'][0] <= x <= zone['window'][1]]
    return {'physical': x, 'matches': hits}


def distance_card(book, request):
    rail = read_rail(book)
    raw = entries(request.get('positions'), 'positions', 1, 1000)
    stops = [rail.checked(value) for value in raw]
    segments = []
    for first, second in zip(stops, stops[1:]):
        gap = second - first
        segments.append({'from': first, 'to': second, 'direction': (gap > 0) - (gap < 0), 'ticks': abs(gap)})
    absolute = sum(item['ticks'] for item in segments)
    return {'segments': segments, 'distance_ticks': absolute, 'distance_mm': rail.mm(absolute)}


def segment_audit(book, request):
    rail = read_rail(book)
    path = entries(request.get('positions'), 'positions', 1, 200)
    stops = [rail.checked(x) for x in path]
    barriers = [zone for zone in book.kinds('zone') if zone['usage'] == 'reference']
    segments = []
    for start, finish in zip(stops, stops[1:]):
        low, high = sorted((start, finish))
        seen = [item['name'] for item in barriers if low <= item['window'][1] and item['window'][0] <= high]
        segments.append({'from': start, 'to': finish, 'reference_zones': seen,
                         'distance_mm': rail.mm(abs(start-finish))})
    return {'rail': rail.name, 'legs': segments}


def locate_clearance(book, request):
    rail = read_rail(book)
    spot = rail.checked(request.get('physical'))
    half = number(request.get('radius'), 'radius', 0, rail.right-rail.left)
    envelope = [spot-half, spot+half]
    contained = (rail.left <= envelope[0] and envelope[1] <= rail.right)
    overlap = [zone['name'] for zone in book.kinds('zone')
               if envelope[0] <= zone['window'][1] and zone['window'][0] <= envelope[1]]
    edges = {'left': envelope[0]-rail.left, 'right': rail.right-envelope[1]}
    return {'physical': spot, 'in_gauge': contained, 'envelope': envelope, 'edge_margin': edges, 'zones': overlap}


def ruler_marks(book, request):
    rail = read_rail(book)
    low, high = span(request.get('window'), 'window')
    rail.checked(low)
    rail.checked(high)
    tick = number(request.get('spacing'), 'spacing', 1, rail.right-rail.left)
    origin = rail.checked(request.get('origin'), 'engraving origin')
    first = low + (origin-low) % tick
    marks = (high - first) // tick + 1 if first <= high else 0
    return {'window': [low, high], 'count': marks, 'first': first if marks else None,
            'last': first + (marks-1)*tick if marks else None, 'interval_mm': rail.mm(tick)}


def flank_reference(book, request):
    rail = read_rail(book)
    center = rail.checked(request.get('physical'))
    glass = [zone for zone in book.kinds('zone') if zone['usage'] == 'reference']
    flanks = {}
    for mode, side in (('left', 1), ('right', 0)):
        available = [item for item in glass
                     if (item['window'][side]-center) * (-1 if mode == 'left' else 1) >= 0]
        if available:
            selected = min(available, key=lambda item: (abs(item['window'][side]-center), item['name']))
            flank = selected['window'][side]
            flanks[mode] = {'zone': selected['name'], 'physical': flank, 'distance': abs(flank-center)}
        else:
            flanks[mode] = None
    return {'center': center, 'flanks': flanks}
