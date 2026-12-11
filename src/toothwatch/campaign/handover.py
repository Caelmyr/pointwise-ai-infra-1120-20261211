"""Shift handover package for a campaign run.

The package never promotes a candidate beyond what the archived evidence proves:
tooth congruences give the candidate range, a qualified gate sector may narrow it,
and only an independent, lineage-consistent photo at a candidate slot can mark the
target imprint there.  The control-box raw-step receipt, the independent gauge
readback and the photo locator are all embedded and remain readable through the
ordinary journal actions after the archive is reopened.
"""

from ..inputs import token
from ..rail.contracts import read_rail
from ..teeth.api import read_run
from .progress import apply_gate, gate_certificates, slot_evidence
from .solve import locate_run


def decide_verdict(loc_status, effective, reports):
    """Return ``(verdict, confirmed_slots, pending_slots)`` from current evidence."""
    if loc_status == 'insufficient':
        return 'insufficient_evidence', [], []
    if loc_status == 'conflict':
        return 'phase_conflict', [], []
    if loc_status == 'many':
        return 'candidates_too_many', [], list(effective)
    if not effective:
        return 'gate_range_empty', [], []
    by_slot = {report['slot']: report for report in reports}
    positives = [slot for slot, report in by_slot.items() if report['positive_photos']]
    pending = [slot for slot, report in by_slot.items() if not report['usable_photo']]
    if len(positives) >= 2:
        return 'multiple_target_imprints', sorted(positives), sorted(pending)
    if len(positives) == 1 and not pending:
        return 'confirmed', positives, []
    if len(positives) == 1:
        return 'in_progress', positives, sorted(pending)
    if not pending:
        # Every candidate got an adequate independent photo and none carries the marker.
        return 'target_not_observed', [], []
    return 'in_progress', [], sorted(pending)


def delivery_bundle(report):
    """The three-way receipt bundle for one positively photographed slot."""
    bundles = []
    for photo in report['photos']:
        if not photo['hit'] or not photo['lineage_ok']:
            continue
        bundles.append({
            'slot': report['slot'],
            'photo_receipt': {
                'exposure': photo['exposure'], 'camera': photo['camera'],
                'marker_read': photo['marker_read'], 'marker_expected': photo['marker_expected'],
                'pixels_measured': photo['measured_pixels'], 'hit': photo['hit'],
                'camera_physical': report['slot'],
            },
            'control_receipt': photo['control_receipt'],
            'arrival_receipt': photo['arrival_receipt'],
            'lineage': {
                'move': photo['move'], 'drive_epoch': photo['drive_epoch'],
                'raw_steps_issued': (photo['control_receipt'] or {}).get('sent_raw'),
                'raw_steps_read_back': (photo['arrival_receipt'] or {}).get('observed_raw'),
                'gauge_physical': (photo['arrival_receipt'] or {}).get('physical'),
                'camera_physical': report['slot'],
                'position_consistent': photo['lineage_ok'],
            },
        })
    return bundles


def build_handover(book, request):
    read_rail(book)
    run = read_run(book, request)
    run_name = run['run']
    name = token(request.get('handover', run_name), 'handover')
    loc = locate_run(book, run_name)
    proofs = gate_certificates(book, run_name)
    restrictions = [proof['supported'] for proof in proofs]
    effective = (apply_gate(loc['candidates'], restrictions)
                 if loc['status'] in ('unique', 'multiple') else [])
    reports = [slot_evidence(book, run_name, slot, run['marker']) for slot in effective]
    verdict, confirmed, pending = decide_verdict(loc['status'], effective, reports)
    drive_faults = []
    for report in reports:
        drive_faults.extend(report['drive_misses'])
    deliveries = []
    for slot in confirmed:
        report = next(item for item in reports if item['slot'] == slot)
        deliveries.extend(delivery_bundle(report))
    body = {
        'handover': name,
        'run': run_name,
        'marker': run['marker'],
        'window': run['window'],
        'verdict': verdict,
        'confirmed_slots': confirmed,
        'pending_slots': pending,
        'effective_candidates': effective,
        'localization_status': loc['status'],
        'localization_reason': loc['reason'],
        'congruence': loc['congruence'],
        'constraints': loc['constraints'],
        'gate': [{'proof': p['proof'], 'reader': p['reader'], 'sector': p['sector'],
                  'bounds': p['bounds'], 'supported': p['supported'], 'guard': p['guard']}
                 for p in proofs],
        'slot_evidence': reports,
        'drive_faults': drive_faults,
        'deliveries': deliveries,
        'operator_note': request.get('note'),
    }
    return book.record('handover', name, body)


def read_handover(book, request):
    return book.need('handover', token(request.get('handover'), 'handover'))
