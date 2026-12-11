"""Campaign progress, compliant route advice and the reopened-shift view.

The campaign layer never invents hardware: every leg is still executed through the
existing move-plan / move-go / move-arrive actions and every photo through
camera-snap.  This module only reads the verified journal and derives what has
actually happened, so a fresh process after a reboot sees exactly the same progress.
"""

from ..datum.contracts import active_datum
from ..inputs import OperatorError, token
from ..rail.contracts import actual_position, read_rail
from ..teeth.api import read_run
from .solve import locate_run


SWEEP = 'sweep'
GATE_FIRST = 'gate'
STRATEGIES = (SWEEP, GATE_FIRST)


def gate_certificates(book, run_name):
    return [proof for proof in book.kinds('index-proof') if proof['run'] == run_name]


def gate_restrictions(book, run_name):
    """Absolute sector ranges a valid gate read has certified for this run."""
    return [proof['supported'] for proof in gate_certificates(book, run_name)]


def apply_gate(candidates, restrictions):
    return [slot for slot in candidates
            if all(low <= slot <= high for low, high in restrictions)]


def suggested_move_name(book, run_name, slot, epoch_name):
    """Deterministic move identity for a candidate slot.

    A plan already bound to the active datum is reused (idempotent re-transmission).
    Plans bound to an older controller epoch keep their own identity; continuation
    under the new zero gets a fresh identity suffixed with the epoch name.
    """
    base = f'{run_name}-cand-{slot}'
    plans = [plan for plan in book.kinds('plan')
             if plan['run'] == run_name and plan['physical'] == slot]
    current = next((plan for plan in plans if plan['epoch'] == epoch_name), None)
    if current is not None:
        return current['move']
    if not plans:
        return base
    return f'{base}-{epoch_name}'


def slot_evidence(book, run_name, slot, expected_marker=None):
    """Everything archived for one absolute candidate slot."""
    photos = []
    for exposure in book.kinds('exposure'):
        if exposure['run'] != run_name or exposure['physical'] != slot:
            continue
        plan = book.locate('plan', exposure['move'])
        flight = book.locate('flight', exposure['move'])
        arrival = book.locate('arrival', exposure['move'])
        lineage_ok = bool(plan and flight and arrival
                          and arrival['at_target']
                          and exposure['physical'] == arrival['physical'] == plan['physical'])
        photos.append({
            'exposure': exposure['exposure'], 'camera': exposure['camera'],
            'marker_read': exposure['marker'], 'marker_expected': expected_marker,
            'marker_matches_run': expected_marker is not None and exposure['marker'] == expected_marker,
            'hit': exposure['hit'], 'adequate': exposure['quality']['adequate'],
            'measured_pixels': exposure['quality']['measured_pixels'],
            'move': exposure['move'], 'drive_epoch': exposure['drive_epoch'],
            'lineage_ok': lineage_ok,
            'control_receipt': None if flight is None else {
                'move': flight['move'], 'controller': flight['controller'],
                'epoch': flight['epoch'], 'from': flight['from'],
                'sent_raw': flight['sent_raw']},
            'arrival_receipt': None if arrival is None else {
                'move': arrival['move'], 'gauge': arrival['gauge'],
                'epoch': arrival['epoch'], 'observed_raw': arrival['observed_raw'],
                'physical': arrival['physical'], 'at_target': arrival['at_target'],
                'distance': arrival['distance']},
        })
    moves = []
    for plan in book.kinds('plan'):
        if plan['run'] != run_name or plan['physical'] != slot:
            continue
        flight = book.locate('flight', plan['move'])
        arrival = book.locate('arrival', plan['move'])
        voided = book.locate('void', plan['move'])
        moves.append({
            'move': plan['move'], 'purpose': plan['purpose'], 'epoch': plan['epoch'],
            'controller_target': plan['controller_target'],
            'bound_to_active_epoch': None,  # filled by caller when epoch known
            'controller': flight['controller'] if flight else None,
            'sent_raw': flight['sent_raw'] if flight else None,
            'status': ('void' if voided else 'arrived' if arrival else
                       'in_flight' if flight else 'planned'),
            'arrival': arrival,
        })
    positive = [photo for photo in photos if photo['hit'] and photo['lineage_ok']]
    negative = [photo for photo in photos
                if not photo['hit'] and photo['adequate'] and photo['lineage_ok']]
    return {
        'slot': slot,
        'photos': photos,
        'moves': moves,
        'positive_photos': [p['exposure'] for p in positive],
        'negative_photos': [p['exposure'] for p in negative],
        'has_photo': bool(photos),
        'usable_photo': bool(positive or negative),
        'drive_misses': [{'move': m['move'], 'planned': slot,
                          'measured': m['arrival']['physical'],
                          'observed_raw': m['arrival']['observed_raw'],
                          'gauge': m['arrival']['gauge']}
                         for m in moves if m['arrival'] is not None and not m['arrival']['at_target']],
    }


def order_slots(candidates, start, order):
    remaining = list(candidates)
    ordered = []
    current = start
    while remaining:
        if order == 'slot':
            chosen = min(remaining)
        else:
            chosen = min(remaining, key=lambda slot: (abs(slot - current), slot))
        ordered.append(chosen)
        remaining.remove(chosen)
        current = chosen
    return ordered


def build_route(book, request):
    rail = read_rail(book)
    run_name = token(request.get('run'), 'run')
    strategy = request.get('strategy', SWEEP)
    if strategy not in STRATEGIES:
        raise OperatorError('campaign strategy must be sweep or gate-first')
    order = request.get('order', 'nearest')
    if order not in ('nearest', 'slot'):
        raise OperatorError('route order must be nearest or slot')
    loc = locate_run(book, run_name)
    if loc['status'] not in ('unique', 'multiple'):
        raise OperatorError(f'cannot route a campaign with localization status {loc["status"]}')
    datum = active_datum(book, rail)
    if 'from_physical' in request:
        start = rail.checked(request.get('from_physical'), 'route start')
    else:
        start = actual_position(book, rail)
    restrictions = gate_restrictions(book, run_name)
    proof_name = request.get('gate_proof')
    chosen_restrictions = restrictions
    if proof_name is not None:
        proof = book.need('index-proof', token(proof_name, 'gate_proof'))
        if proof['run'] != run_name:
            raise OperatorError('gate proof belongs to another run')
        chosen_restrictions = [proof['supported']]
    targets = apply_gate(loc['candidates'], chosen_restrictions)
    if strategy == SWEEP:
        ordered = order_slots(targets, start, order)
        legs = []
        previous = start
        for slot in ordered:
            name = suggested_move_name(book, run_name, slot, datum.name)
            legs.append({'seq': len(legs) + 1, 'kind': 'scan', 'move': name,
                         'purpose': 'scan', 'physical': slot,
                         'distance_ticks': abs(slot - previous),
                         'raw_current_epoch': datum.encode(slot),
                         'epoch': datum.name})
            previous = slot
        gate_legs = 0
        exposures_planned = len(ordered)
        note = 'photograph every candidate; one adequate photo per candidate slot'
    else:
        gate_name = f'{run_name}-gate'
        legs = [{'seq': 1, 'kind': 'index', 'move': gate_name, 'purpose': 'index',
                 'physical': rail.service_gate, 'distance_ticks': abs(rail.service_gate - start),
                 'raw_current_epoch': datum.encode(rail.service_gate), 'epoch': datum.name}]
        gate_legs = 1
        scan_legs = []
        if proof_name is not None:
            gate_position = rail.service_gate
            ordered = order_slots(targets, gate_position, order)
            previous = gate_position
            for slot in ordered:
                name = suggested_move_name(book, run_name, slot, datum.name)
                scan_legs.append({'seq': len(legs) + len(scan_legs) + 1, 'kind': 'scan',
                                  'move': name, 'purpose': 'scan', 'physical': slot,
                                  'distance_ticks': abs(slot - previous),
                                  'raw_current_epoch': datum.encode(slot), 'epoch': datum.name})
                previous = slot
            legs.extend(scan_legs)
            exposures_planned = len(ordered)
            note = 'gate sector restricts the scan; still take one independent photo per remaining candidate'
        else:
            ordered = []
            exposures_planned = None
            note = ('drive to the service gate and read the qualified sector code first; '
                    'then re-run campaign-route with gate_proof to plan the narrowed scan legs')
    total_ticks = sum(leg['distance_ticks'] for leg in legs)
    route = {
        'run': run_name, 'strategy': strategy, 'order': order, 'start_physical': start,
        'active_epoch': datum.name, 'gate_visits_planned': gate_legs,
        'candidate_slots': loc['candidates'], 'gate_restrictions': chosen_restrictions,
        'effective_slots': targets if proof_name is not None or strategy == SWEEP else None,
        'ordered_slots': ordered, 'legs': legs, 'route_ticks': total_ticks,
        'route_mm': rail.mm(total_ticks), 'camera_exposures_planned': exposures_planned,
        'note': note,
    }
    return route


def choose_campaign(book, request):
    run_name = token(request.get('run'), 'run')
    name = token(request.get('campaign', run_name), 'campaign')
    strategy = request.get('strategy', SWEEP)
    if strategy not in STRATEGIES:
        raise OperatorError('campaign strategy must be sweep or gate-first')
    existing = book.locate('campaign', name)
    if existing is not None:
        saved_route = existing['route']
        if saved_route.get('run') != run_name or saved_route.get('strategy') != strategy:
            raise OperatorError('campaign identity already binds another run or strategy')
        return existing
    route = build_route(book, request)
    body = {'campaign': name, 'route': route}
    return book.record('campaign', name, body)


def campaign_status(book, request):
    rail = read_rail(book)
    run_name = token(request.get('run'), 'run')
    run = read_run(book, {'run': run_name})
    loc = locate_run(book, run_name)
    proofs = gate_certificates(book, run_name)
    restrictions = [proof['supported'] for proof in proofs]
    effective = apply_gate(loc['candidates'], restrictions) if loc['status'] in ('unique', 'multiple') else []
    datum = active_datum(book, rail)
    start = actual_position(book, rail)
    reports = [slot_evidence(book, run_name, slot, run['marker']) for slot in effective]
    for report in reports:
        for move in report['moves']:
            move['bound_to_active_epoch'] = move['epoch'] == datum.name
    photographed = sorted(slot for slot, report in zip(effective, reports) if report['has_photo'])
    cleared = sorted(slot for slot, report in zip(effective, reports) if report['usable_photo'])
    pending = [slot for slot, report in zip(effective, reports) if not report['usable_photo']]
    all_exposures = [row for row in book.kinds('exposure') if row['run'] == run_name]
    arrivals = [row for row in book.kinds('arrival') if row['run'] == run_name]
    drive_faults = []
    for report in reports:
        drive_faults.extend(report['drive_misses'])
    for row in arrivals:
        plan = book.locate('plan', row['move'])
        if plan is not None and plan['physical'] not in effective and not row['at_target']:
            drive_faults.append({'move': row['move'], 'planned': plan['physical'],
                                 'measured': row['physical'], 'observed_raw': row['observed_raw'],
                                 'gauge': row['gauge']})
    campaign_events = [event['body'] for event in book.by_kind.get('campaign', [])
                       if event['body'].get('route', {}).get('run') == run_name]
    next_actions = []
    for slot in pending:
        name = suggested_move_name(book, run_name, slot, datum.name)
        next_actions.append({'slot': slot, 'move': name, 'purpose': 'scan',
                              'physical': slot, 'epoch': datum.name,
                              'controller_target': datum.encode(slot)})
    return {
        'run': run_name, 'marker': run['marker'], 'window': run['window'],
        'localization': {key: loc[key] for key in
                         ('status', 'candidates', 'candidate_count', 'congruence', 'reason', 'constraints')},
        'gate': [{'proof': p['proof'], 'reader': p['reader'], 'sector': p['sector'],
                  'bounds': p['bounds'], 'supported': p['supported'], 'guard': p['guard']}
                 for p in proofs],
        'gate_restrictions': restrictions,
        'chosen_campaign': campaign_events[-1] if campaign_events else None,
        'active_epoch': datum.name, 'current_physical': start,
        'at_gate': start == rail.service_gate,
        'effective_candidates': effective,
        'slots': reports,
        'photographed_slots': photographed,
        'cleared_slots': cleared,
        'pending_slots': pending,
        'drive_faults': drive_faults,
        'totals': {'arrival_ticks': sum(row['distance'] for row in arrivals),
                   'arrivals': len(arrivals), 'exposures': len(all_exposures),
                   'hit_slots': sorted({row['physical'] for row in all_exposures if row['hit']})},
        'next': next_actions,
    }
