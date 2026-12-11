from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from toothwatch.desk import HANDLERS, Line
from toothwatch.folio.service import Book
from toothwatch.inputs import OperatorError


CASE_WHEELS = [('gear6', 6), ('gear8', 8), ('gear4', 4)]
CASE_PHASES = {'gear6': 4, 'gear8': 2, 'gear4': 2}
GOOD_PIXELS = [186, 192, 178, None]
OTHER_PIXELS = [120, 130, 125, None]


class ReplayCase(unittest.TestCase):
    """The mandated 0..47 replay case, driven through the production handlers."""

    def setUp(self):
        self.book = Book([])
        self.op('rail-set', rail='replay', bounds=[0, 47], initial=28,
                service_gate=0, tick_mm=[1, 1])
        # Initial control box: absolute slot 36 is raw step 0; moving to smaller
        # slots adds 2 raw steps per physical tick (direction -1, scale 2).
        self.op('datum-set', epoch='box-old', anchor=36, raw_at_anchor=0,
                direction=-1, scale=2, gauge='position-head',
                observed_physical=28, observed_raw=16)
        for wheel, pitch in CASE_WHEELS:
            self.op('tooth-enroll', wheel=wheel, sensor='sensor-' + wheel,
                    pitch=pitch, offset=0, sense=1)
        self.op('tooth-run', run='replay', window=[0, 47], marker='target-imprint')

    def op(self, name, **values):
        return HANDLERS[name](self.book, values)

    def ship_case(self, run='replay', shards=('s8', 's6', 's4'), order=None):
        order = order or ['gear8', 'gear6', 'gear4']
        for shard, wheel in zip(shards, order):
            self.op('tooth-ship', run=run, shard=shard,
                    rows=[{'wheel': wheel, 'frame': 'f', 'phase': CASE_PHASES[wheel]}])

    def locate(self, run='replay'):
        return self.op('tooth-locate', run=run)

    def camera_eye(self):
        return self.op('camera-set', camera='eye', ceiling=200, minimum_pixels=2,
                       minimum_mean=[90, 1])

    def camera_glass(self):
        return self.op('camera-set', camera='glass', ceiling=255, minimum_pixels=2,
                       minimum_mean=[100, 1])

    def snap(self, exposure, move, slot=34, marker='target-imprint', pixels=None,
             run='replay', camera='eye'):
        return self.op('camera-snap', run=run, move=move, exposure=exposure,
                       camera=camera, marker=marker, physical=slot,
                       pixels=pixels if pixels is not None else GOOD_PIXELS)


class TestJointLocalization(ReplayCase):
    def test_mandated_case_yields_exactly_slots_ten_and_thirty_four(self):
        self.ship_case()
        loc = self.locate()
        self.assertEqual(loc['status'], 'multiple')
        self.assertEqual(loc['candidates'], [10, 34])
        self.assertEqual(loc['candidate_count'], 2)
        self.assertEqual(loc['congruence'], {'residue': 10, 'modulus': 24,
                                             'first_in_window': 10})
        self.assertEqual({c['wheel']: (c['pitch'], c['residue']) for c in loc['constraints']},
                         {'gear4': (4, 2), 'gear6': (6, 4), 'gear8': (8, 2)})
        self.assertEqual(loc['ignored'], {'masked': [], 'unread': []})

    def test_shard_reorder_resplit_and_same_identity_rereport_keep_conclusion(self):
        one = self.op('tooth-ship', run='replay', shard='whole', rows=[
            {'wheel': 'gear4', 'frame': 'f', 'phase': 2},
            {'wheel': 'gear6', 'frame': 'f', 'phase': 4},
            {'wheel': 'gear8', 'frame': 'f', 'phase': 2}])
        first = self.locate()
        cursor_after_first = self.book.cursor
        # Re-cut into different shards, reverse order, and re-report identical frames.
        self.ship_case(shards=('re8', 're6', 're4'), order=['gear4', 'gear8', 'gear6'])
        self.op('tooth-ship', run='replay', shard='whole-again', rows=[
            {'wheel': 'gear8', 'frame': 'f', 'phase': 2},
            {'wheel': 'gear6', 'frame': 'f', 'phase': 4},
            {'wheel': 'gear4', 'frame': 'f', 'phase': 2}])
        second = self.locate()
        self.assertEqual(second['candidates'], first['candidates'])
        self.assertEqual(second['congruence'], first['congruence'])
        self.assertEqual([c['residue'] for c in second['constraints']],
                         [c['residue'] for c in first['constraints']])
        # Only shard receipts were added; phase identities were deduplicated.
        phase_events = [e for e in self.book.events if e['kind'] == 'phase']
        self.assertEqual(len(phase_events), 3)
        self.assertGreater(self.book.cursor, cursor_after_first)
        self.assertEqual(one['frames'], ['gear4/f', 'gear6/f', 'gear8/f'])

    def test_masked_and_unread_never_constrain(self):
        self.ship_case()
        baseline = self.locate()
        self.op('tooth-ship', run='replay', shard='blind', rows=[
            {'wheel': 'gear6', 'frame': 'dark', 'state': 'masked'},
            {'wheel': 'gear8', 'frame': 'lost', 'state': 'unread'}])
        after = self.locate()
        self.assertEqual(after['candidates'], baseline['candidates'])
        self.assertEqual(after['ignored']['masked'],
                         [{'wheel': 'gear6', 'frame': 'dark'}])
        self.assertEqual(after['ignored']['unread'],
                         [{'wheel': 'gear8', 'frame': 'lost'}])

    def test_missing_valid_evidence_is_insufficient_not_a_guess(self):
        self.op('tooth-ship', run='replay', shard='blind-only', rows=[
            {'wheel': 'gear6', 'frame': 'dark', 'state': 'masked'},
            {'wheel': 'gear8', 'frame': 'lost', 'state': 'unread'}])
        loc = self.locate()
        self.assertEqual(loc['status'], 'insufficient')
        self.assertEqual(loc['candidates'], [])
        point = self.op('tooth-point', run='replay', physical=34)
        self.assertIsNone(point['verdict'])

    def test_conflicting_phases_are_reported(self):
        self.op('tooth-enroll', wheel='even2', sensor='s2', pitch=2, offset=0, sense=1)
        self.op('tooth-enroll', wheel='mod4', sensor='s4', pitch=4, offset=0, sense=1)
        self.op('tooth-run', run='conflict', window=[0, 47], marker='m')
        self.op('tooth-ship', run='conflict', shard='c', rows=[
            {'wheel': 'even2', 'frame': 'a', 'phase': 0},   # x ≡ 0 mod 2
            {'wheel': 'mod4', 'frame': 'b', 'phase': 1}])  # x ≡ 1 mod 4
        loc = self.op('tooth-locate', run='conflict')
        self.assertEqual(loc['status'], 'conflict')
        self.assertEqual(loc['candidates'], [])

    def test_registered_window_filters_the_alias_class(self):
        self.ship_case()
        self.op('tooth-run', run='narrow', window=[0, 20], marker='target-imprint')
        self.op('tooth-ship', run='narrow', shard='n', rows=[
            {'wheel': 'gear6', 'frame': 'f', 'phase': 4},
            {'wheel': 'gear8', 'frame': 'f', 'phase': 2},
            {'wheel': 'gear4', 'frame': 'f', 'phase': 2}])
        loc = self.op('tooth-locate', run='narrow')
        self.assertEqual(loc['status'], 'unique')
        self.assertEqual(loc['candidates'], [10])
        with self.assertRaisesRegex(OperatorError, 'outside the inspection window'):
            self.op('tooth-point', run='narrow', physical=34)

    def test_non_coprime_pitches_merge_without_coprimality_assumption(self):
        # x ≡ 4 mod 6 and x ≡ 0 mod 8 are compatible: class x ≡ 16 mod 24.
        self.op('tooth-enroll', wheel='p6', sensor='sp6', pitch=6)
        self.op('tooth-enroll', wheel='p8', sensor='sp8', pitch=8)
        self.op('tooth-run', run='crt', window=[0, 47], marker='m')
        self.op('tooth-ship', run='crt', shard='x', rows=[
            {'wheel': 'p6', 'frame': 'a', 'phase': 4},
            {'wheel': 'p8', 'frame': 'b', 'phase': 0}])
        loc = self.op('tooth-locate', run='crt')
        self.assertEqual(loc['congruence'], {'residue': 16, 'modulus': 24,
                                             'first_in_window': 16})
        self.assertEqual(loc['candidates'], [16, 40])


class TestGateFirstDelivery(ReplayCase):
    def gate_visit(self, proof='sector1', sector=1, guard=4):
        self.op('gate-enroll', reader='zone24', base=0, sector_ticks=24, guard_modulus=7)
        plan = self.op('move-plan', run='replay', move='replay-gate',
                       physical=0, purpose='index')
        self.op('move-go', move='replay-gate', controller='box-old')
        arrival = self.op('move-arrive', move='replay-gate', gauge='position-head',
                          observed_raw=plan['controller_target'])
        self.assertTrue(arrival['at_target'])
        return self.op('gate-read', reader='zone24', run='replay', move='replay-gate',
                       proof=proof, sector=sector, guard=guard, marker='target-imprint')

    def test_route_costs_and_gate_strategy_delivery(self):
        self.ship_case()
        sweep = self.op('campaign-route', run='replay', strategy='sweep', from_physical=28)
        self.assertEqual([(leg['physical'], leg['distance_ticks']) for leg in sweep['legs']],
                         [(34, 6), (10, 24)])
        self.assertEqual(sweep['route_ticks'], 30)
        self.assertEqual(sweep['camera_exposures_planned'], 2)
        self.assertEqual([leg['raw_current_epoch'] for leg in sweep['legs']], [4, 52])

        gate_pre = self.op('campaign-route', run='replay', strategy='gate', from_physical=28)
        self.assertEqual(gate_pre['legs'][0]['move'], 'replay-gate')
        self.assertEqual((gate_pre['legs'][0]['physical'], gate_pre['legs'][0]['distance_ticks'],
                          gate_pre['legs'][0]['raw_current_epoch']), (0, 28, 72))

        proof = self.gate_visit()
        self.assertEqual((proof['bounds'], proof['supported']), ([24, 47], [24, 47]))
        routed = self.op('campaign-route', run='replay', strategy='gate',
                         gate_proof='sector1', from_physical=28)
        self.assertEqual(routed['effective_slots'], [34])
        self.assertEqual(routed['route_ticks'], 62)
        self.assertEqual(routed['camera_exposures_planned'], 1)
        self.op('campaign-choose', run='replay', strategy='gate', gate_proof='sector1',
                campaign='gate-first-choice')

        self.camera_eye()
        self.op('move-plan', run='replay', move='replay-cand-34', physical=34, purpose='scan')
        sent = self.op('move-go', move='replay-cand-34', controller='box-old')
        arrival = self.op('move-arrive', move='replay-cand-34', gauge='position-head',
                          observed_raw=4)
        self.assertEqual((sent['sent_raw'], arrival['physical'], arrival['at_target']),
                         (4, 34, True))
        photo = self.snap('replay-photo-34', 'replay-cand-34')
        self.assertTrue(photo['hit'])

        status = self.op('campaign-status', run='replay')
        self.assertEqual(status['effective_candidates'], [34])
        self.assertEqual(status['photographed_slots'], [34])
        self.assertEqual(status['pending_slots'], [])
        self.assertEqual(status['totals'],
                         {'arrival_ticks': 62, 'arrivals': 2, 'exposures': 1, 'hit_slots': [34]})

        handover = self.op('handover-deliver', run='replay', handover='delivery-final')
        self.assertEqual(handover['verdict'], 'confirmed')
        self.assertEqual(handover['confirmed_slots'], [34])
        self.assertEqual(handover['pending_slots'], [])
        bundle = handover['deliveries'][0]
        self.assertTrue(bundle['lineage']['position_consistent'])
        self.assertEqual(bundle['lineage']['raw_steps_issued'], 4)
        self.assertEqual(bundle['lineage']['raw_steps_read_back'], 4)
        self.assertEqual(bundle['lineage']['gauge_physical'], 34)
        self.assertEqual(bundle['control_receipt']['sent_raw'], 4)
        self.assertEqual(bundle['arrival_receipt']['observed_raw'], 4)
        # The two receipts and the photo stay independently readable.
        record = self.op('move-record', move='replay-cand-34')
        self.assertEqual(record['dispatch']['sent_raw'], 4)
        self.assertEqual(record['readback']['observed_raw'], 4)
        self.assertEqual(self.op('camera-receipt', exposure='replay-photo-34'), photo)
        lineage = self.op('camera-lineage', exposure='replay-photo-34')
        self.assertTrue(lineage['position_consistent'])
        self.assertEqual(self.op('handover-read', handover='delivery-final'), handover)

        # Read-only campaign queries never append events; handover re-delivery is idempotent.
        cursor = self.book.cursor
        for _ in range(3):
            self.op('campaign-status', run='replay')
            self.op('tooth-locate', run='replay')
            self.op('handover-deliver', run='replay', handover='delivery-final')
        self.assertEqual(self.book.cursor, cursor)


class TestSweepResumeWithControllerSwap(ReplayCase):
    def stage_first_photo(self):
        self.ship_case()
        self.op('campaign-choose', run='replay', strategy='sweep', campaign='sweep-choice')
        for slot, raw in ((34, 4), (10, 52)):
            self.op('move-plan', run='replay', move=f'replay-cand-{slot}',
                    physical=slot, purpose='scan')
        self.op('move-go', move='replay-cand-34', controller='box-old')
        self.op('move-arrive', move='replay-cand-34', gauge='position-head', observed_raw=4)
        self.camera_eye()
        photo = self.snap('replay-photo-34', 'replay-cand-34')
        self.assertTrue(photo['hit'])
        partial = self.op('handover-deliver', run='replay', handover='shift-partial')
        return photo, partial

    def test_partial_handover_then_new_zero_resumes_and_confirms(self):
        photo, partial = self.stage_first_photo()
        self.assertEqual(partial['verdict'], 'in_progress')
        self.assertEqual(partial['confirmed_slots'], [34])
        self.assertEqual(partial['pending_slots'], [10])
        self.assertEqual(len(partial['deliveries']), 1)
        self.assertEqual(partial['deliveries'][0]['photo_receipt']['exposure'], 'replay-photo-34')

        # Legally stop at the successfully arrived slot 34 and sign the new zero there.
        self.op('datum-set', epoch='box-b', anchor=34, raw_at_anchor=0, direction=-1, scale=2,
                gauge='new-head', observed_physical=34, observed_raw=0, previous='box-old')
        # The old numeric address 52 (old box address for slot 10) is still an
        # executable integer in the new box, but now decodes to physical slot 8.
        shifted = self.op('datum-point', epoch='box-b', raw=52)
        self.assertEqual(shifted['physical'], 8)
        old_meaning = self.op('datum-point', epoch='box-old', raw=52)
        self.assertEqual(old_meaning['physical'], 10)
        compared = self.op('datum-compare', earlier='box-old', later='box-b', positions=[10, 34])
        self.assertEqual([row['step_delta'] for row in compared['projections']], [-4, -4])

        status = self.op('campaign-status', run='replay')
        self.assertEqual(status['active_epoch'], 'box-b')
        self.assertEqual(status['current_physical'], 34)
        self.assertEqual(status['photographed_slots'], [34])
        self.assertEqual(status['pending_slots'], [10])
        self.assertEqual(status['next'], [{'slot': 10, 'move': 'replay-cand-10-box-b',
                                           'purpose': 'scan', 'physical': 10,
                                           'epoch': 'box-b', 'controller_target': 48}])
        # The command planned under the old zero cannot be dispatched on the new box.
        with self.assertRaisesRegex(OperatorError, 'older datum'):
            self.op('move-go', move='replay-cand-10', controller='box-b')

        # Continuation drives the todo slot with the current datum and a fresh identity.
        plan = self.op('move-plan', run='replay', move='replay-cand-10-box-b',
                       physical=10, purpose='scan')
        self.assertEqual(plan['controller_target'], 48)
        self.op('move-go', move='replay-cand-10-box-b', controller='box-b')
        arrival = self.op('move-arrive', move='replay-cand-10-box-b', gauge='new-head',
                          observed_raw=48)
        self.assertEqual((arrival['physical'], arrival['at_target'], arrival['distance']),
                         (10, True, 24))
        second = self.snap('replay-photo-10', 'replay-cand-10-box-b', slot=10,
                           marker='other-imprint', pixels=OTHER_PIXELS)
        self.assertFalse(second['hit'])
        self.assertTrue(second['quality']['adequate'])

        final = self.op('handover-deliver', run='replay', handover='shift-final')
        self.assertEqual(final['verdict'], 'confirmed')
        self.assertEqual(final['confirmed_slots'], [34])
        self.assertEqual(final['pending_slots'], [])
        evidence_by_slot = {item['slot']: item for item in final['slot_evidence']}
        self.assertEqual(evidence_by_slot[10]['negative_photos'], ['replay-photo-10'])
        self.assertEqual(evidence_by_slot[34]['positive_photos'], ['replay-photo-34'])
        self.assertEqual(self.op('move-cost', run='replay')['distance'], 30)
        self.assertEqual(self.op('camera-log', run='replay')['exposures'], 2)

        # Re-transmitting the whole continuation adds no travel, exposure or events.
        cursor = self.book.cursor
        self.op('move-plan', run='replay', move='replay-cand-10-box-b', physical=10, purpose='scan')
        self.op('move-go', move='replay-cand-10-box-b', controller='box-b')
        self.op('move-arrive', move='replay-cand-10-box-b', gauge='new-head', observed_raw=48)
        self.op('camera-snap', run='replay', move='replay-cand-10-box-b', exposure='replay-photo-10',
                camera='eye', marker='other-imprint', physical=10, pixels=OTHER_PIXELS)
        self.op('handover-deliver', run='replay', handover='shift-final')
        self.assertEqual(self.book.cursor, cursor)
        self.assertEqual(self.op('camera-log', run='replay')['exposures'], 2)
        self.assertEqual(self.op('move-cost', run='replay')['distance'], 30)
        # The first-shift photo remains bound to its original absolute slot/epoch.
        first_lineage = self.op('camera-lineage', exposure='replay-photo-34')
        self.assertEqual((first_lineage['received_position'], first_lineage['drive_epoch']),
                         (34, 'box-old'))
        self.assertEqual(photo, self.op('camera-receipt', exposure='replay-photo-34'))


class TestGateFirstResumeAfterSeveralCandidates(ReplayCase):
    def test_swap_after_gate_and_first_photo_preserves_gate_progress(self):
        # Exact 0..47 rail with the 24-tick reader anchored at 0: sector 1 is [24, 47].
        self.op('tooth-enroll', wheel='p6', sensor='s-p6', pitch=6, offset=0, sense=1)
        self.op('tooth-run', run='gatecase', window=[0, 47], marker='mark')
        self.op('tooth-ship', run='gatecase', shard='g', rows=[
            {'wheel': 'p6', 'frame': 'f', 'phase': 0}])
        loc = self.op('tooth-locate', run='gatecase')
        self.assertEqual(loc['candidates'], [0, 6, 12, 18, 24, 30, 36, 42])

        self.op('gate-enroll', reader='zone24', base=0, sector_ticks=24, guard_modulus=7)
        gate_plan = self.op('move-plan', run='gatecase', move='gc-gate', physical=0, purpose='index')
        self.assertEqual(gate_plan['controller_target'], 72)
        self.op('move-go', move='gc-gate', controller='motor')
        self.op('move-arrive', move='gc-gate', gauge='position-head', observed_raw=72)
        proof = self.op('gate-read', reader='zone24', run='gatecase', move='gc-gate',
                        proof='gc-proof', sector=1, guard=4, marker='mark')
        self.assertEqual(proof['supported'], [24, 47])
        status = self.op('campaign-status', run='gatecase')
        self.assertEqual(status['effective_candidates'], [24, 30, 36, 42])

        self.camera_glass()
        self.op('move-plan', run='gatecase', move='gc-c24', physical=24, purpose='scan')
        self.op('move-go', move='gc-c24', controller='motor')
        self.op('move-arrive', move='gc-c24', gauge='position-head', observed_raw=24)
        self.op('camera-snap', run='gatecase', move='gc-c24', exposure='gc-p24',
                camera='glass', marker='mark', physical=24, pixels=[120, 130, 140])

        # Mid-campaign controller swap while several gate-narrowed candidates remain.
        self.op('datum-set', epoch='b', anchor=24, raw_at_anchor=0, direction=-1, scale=2,
                gauge='new-head', observed_physical=24, observed_raw=0, previous='box-old')
        resumed = self.op('campaign-status', run='gatecase')
        self.assertEqual(resumed['photographed_slots'], [24])
        self.assertEqual(resumed['pending_slots'], [30, 36, 42])
        self.assertEqual([item['controller_target'] for item in resumed['next']], [-12, -24, -36])

        for slot, raw in ((30, -12), (36, -24), (42, -36)):
            move = f'gc-c{slot}-b'
            self.op('move-plan', run='gatecase', move=move, physical=slot, purpose='scan')
            self.op('move-go', move=move, controller='newbox')
            self.op('move-arrive', move=move, gauge='new-head', observed_raw=raw)
            self.op('camera-snap', run='gatecase', move=move, exposure=f'gc-p{slot}',
                    camera='glass', marker='other', physical=slot, pixels=[100, 110])
        handover = self.op('handover-deliver', run='gatecase', handover='gc-final')
        self.assertEqual(handover['verdict'], 'confirmed')
        self.assertEqual(handover['confirmed_slots'], [24])
        self.assertEqual(self.op('camera-log', run='gatecase')['exposures'], 4)


class TestCampaignFailureModes(ReplayCase):
    def setup_drive_fault(self):
        self.ship_case()
        self.camera_eye()
        self.op('move-plan', run='replay', move='fa-c10', physical=10, purpose='scan')
        self.op('move-go', move='fa-c10', controller='box-old')
        # Independent gauge reports raw 68 under the old zero -> physical slot 2,
        # not the commanded address slot 10.
        arrival = self.op('move-arrive', move='fa-c10', gauge='position-head', observed_raw=68)
        self.assertEqual((arrival['physical'], arrival['at_target']), (2, False))
        wire = self.op('move-wire-check', move='fa-c10')
        self.assertTrue(wire['command_matches'])
        self.assertEqual(wire['gauge_stop'], 2)
        return arrival

    def test_drive_address_miss_is_caught_and_photo_claim_at_planned_slot_rejected(self):
        self.setup_drive_fault()
        # A move whose independent arrival missed the planned slot cannot carry a
        # photo receipt at all: the positioning gate fires before locator binding.
        with self.assertRaisesRegex(OperatorError, 'physical arrival failed the positioning check'):
            self.snap('fa-photo', 'fa-c10', slot=10)
        self.assertEqual(self.book.kinds('exposure'), [])
        handover = self.op('handover-deliver', run='replay', handover='fa-handover')
        self.assertNotEqual(handover['verdict'], 'confirmed')
        self.assertEqual(handover['confirmed_slots'], [])
        self.assertTrue(any(fault['move'] == 'fa-c10' and fault['measured'] == 2
                            for fault in handover['drive_faults']))
        replay = self.op('move-replay', move='fa-c10')
        self.assertFalse(replay['measured_at_requested_point'])
        # The control-box wire address itself was the correct encoding of slot 10;
        # the independent gauge readback is what proves the drive missed.
        wire = self.op('move-wire-check', move='fa-c10')
        self.assertEqual((wire['command_matches'], wire['gauge_stop']), (True, 2))

    def test_camera_slot_mismatch_is_rejected_and_leaves_no_photo(self):
        self.ship_case()
        self.camera_eye()
        self.op('move-plan', run='replay', move='ok-c34', physical=34, purpose='scan')
        self.op('move-go', move='ok-c34', controller='box-old')
        self.op('move-arrive', move='ok-c34', gauge='position-head', observed_raw=4)
        with self.assertRaisesRegex(OperatorError, 'image locator disagrees'):
            self.snap('bad-camera-slot', 'ok-c34', slot=10)
        self.assertEqual(self.op('camera-log', run='replay')['exposures'], 0)
        handover = self.op('handover-deliver', run='replay', handover='cam-fault')
        self.assertEqual(handover['verdict'], 'in_progress')
        self.assertEqual(handover['confirmed_slots'], [])
        self.assertEqual(handover['pending_slots'], [10, 34])

    def test_conflicting_evidence_handover_reports_conflict(self):
        self.op('tooth-enroll', wheel='even2', sensor='s2', pitch=2)
        self.op('tooth-enroll', wheel='mod4', sensor='s4', pitch=4)
        self.op('tooth-run', run='bad', window=[0, 47], marker='m')
        self.op('tooth-ship', run='bad', shard='c', rows=[
            {'wheel': 'even2', 'frame': 'a', 'phase': 0},
            {'wheel': 'mod4', 'frame': 'b', 'phase': 1}])
        handover = self.op('handover-deliver', run='bad', handover='bad-handover')
        self.assertEqual(handover['verdict'], 'phase_conflict')
        self.assertEqual(handover['confirmed_slots'], [])
        self.assertEqual(handover['deliveries'], [])


class TestHandoverUncertainty(ReplayCase):
    def test_handover_without_any_valid_phase_is_insufficient(self):
        handover = self.op('handover-deliver', run='replay', handover='empty-handover')
        self.assertEqual(handover['verdict'], 'insufficient_evidence')
        self.assertEqual(handover['confirmed_slots'], [])
        self.assertEqual(handover['pending_slots'], [])
        self.assertEqual(handover['deliveries'], [])

    def test_same_positive_imprint_at_two_candidates_is_not_arbitrarily_resolved(self):
        self.ship_case()
        self.camera_eye()
        # Photograph slot 34 with the target marker.
        self.op('move-plan', run='replay', move='amb-c34', physical=34, purpose='scan')
        self.op('move-go', move='amb-c34', controller='box-old')
        self.op('move-arrive', move='amb-c34', gauge='position-head', observed_raw=4)
        self.snap('amb-photo-34', 'amb-c34', slot=34)
        # The same imprint is then also seen at the other candidate slot 10.
        self.op('move-plan', run='replay', move='amb-c10', physical=10, purpose='scan')
        self.op('move-go', move='amb-c10', controller='box-old')
        arrival = self.op('move-arrive', move='amb-c10', gauge='position-head', observed_raw=52)
        self.assertEqual((arrival['physical'], arrival['at_target']), (10, True))
        self.snap('amb-photo-10', 'amb-c10', slot=10)

        handover = self.op('handover-deliver', run='replay', handover='ambiguous-handover')
        self.assertEqual(handover['verdict'], 'multiple_target_imprints')
        self.assertEqual(handover['confirmed_slots'], [10, 34])
        self.assertEqual(len(handover['deliveries']), 2)
        self.assertEqual({bundle['slot'] for bundle in handover['deliveries']}, {10, 34})
        status = self.op('campaign-status', run='replay')
        self.assertEqual(status['totals']['hit_slots'], [10, 34])
        # The archive keeps both independent receipts instead of choosing one.
        self.assertEqual(self.op('camera-log', run='replay')['matches'], [34, 10])


class TestReopenAcrossProcesses(unittest.TestCase):
    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.path = Path(self.work.name) / 'campaign.ndjson'

    def line(self):
        return Line(self.path)

    def apply(self, line, action, payload):
        return line.perform(action, payload)

    def test_partial_and_final_receipts_survive_reopen_and_retransmission(self):
        line = self.line()
        self.apply(line, 'rail-set', {'rail': 'replay', 'bounds': [0, 47], 'initial': 28,
                                      'service_gate': 0, 'tick_mm': [1, 1]})
        for wheel, pitch in CASE_WHEELS:
            self.apply(line, 'tooth-enroll', {'wheel': wheel, 'sensor': 'sensor-' + wheel,
                                              'pitch': pitch, 'offset': 0, 'sense': 1})
        self.apply(line, 'tooth-run', {'run': 'replay', 'window': [0, 47],
                                       'marker': 'target-imprint'})
        for shard, wheel in zip(('s8', 's6', 's4'), ('gear8', 'gear6', 'gear4')):
            self.apply(line, 'tooth-ship', {'run': 'replay', 'shard': shard,
                                            'rows': [{'wheel': wheel, 'frame': 'f',
                                                      'phase': CASE_PHASES[wheel]}]})
        self.apply(line, 'datum-set', {'epoch': 'box-old', 'anchor': 36, 'raw_at_anchor': 0,
                                       'direction': -1, 'scale': 2, 'gauge': 'head',
                                       'observed_physical': 28, 'observed_raw': 16})
        self.apply(line, 'tooth-locate', {'run': 'replay'})
        self.apply(line, 'move-plan', {'run': 'replay', 'move': 'rs-c34', 'physical': 34,
                                       'purpose': 'scan'})
        self.apply(line, 'move-plan', {'run': 'replay', 'move': 'rs-c10', 'physical': 10,
                                       'purpose': 'scan'})
        self.apply(line, 'move-go', {'move': 'rs-c34', 'controller': 'box-old'})
        self.apply(line, 'move-arrive', {'move': 'rs-c34', 'gauge': 'head', 'observed_raw': 4})
        self.apply(line, 'camera-set', {'camera': 'eye', 'ceiling': 200, 'minimum_pixels': 2,
                                        'minimum_mean': [90, 1]})
        self.apply(line, 'camera-snap', {'run': 'replay', 'move': 'rs-c34',
                                         'exposure': 'rs-photo-34', 'camera': 'eye',
                                         'marker': 'target-imprint', 'physical': 34,
                                         'pixels': GOOD_PIXELS})
        partial = self.apply(line, 'handover-deliver', {'run': 'replay', 'handover': 'partial'})
        self.assertEqual(partial['verdict'], 'in_progress')

        # A brand-new process reopens the archive and reconstructs the campaign state.
        reopened = self.line()
        status = reopened.perform('campaign-status', {'run': 'replay'})
        self.assertEqual(status['photographed_slots'], [34])
        self.assertEqual(status['pending_slots'], [10])
        self.assertEqual(reopened.perform('handover-read', {'handover': 'partial'})['verdict'],
                         'in_progress')
        self.apply(reopened, 'datum-set', {'epoch': 'box-b', 'anchor': 34, 'raw_at_anchor': 0,
                                           'direction': -1, 'scale': 2, 'gauge': 'new-head',
                                           'observed_physical': 34, 'observed_raw': 0,
                                           'previous': 'box-old'})
        self.apply(reopened, 'move-plan', {'run': 'replay', 'move': 'rs-c10-b', 'physical': 10,
                                           'purpose': 'scan'})
        self.apply(reopened, 'move-go', {'move': 'rs-c10-b', 'controller': 'box-b'})
        self.apply(reopened, 'move-arrive', {'move': 'rs-c10-b', 'gauge': 'new-head',
                                             'observed_raw': 48})
        self.apply(reopened, 'camera-snap', {'run': 'replay', 'move': 'rs-c10-b',
                                             'exposure': 'rs-photo-10', 'camera': 'eye',
                                             'marker': 'other-imprint', 'physical': 10,
                                             'pixels': OTHER_PIXELS})
        final = reopened.perform('handover-deliver', {'run': 'replay', 'handover': 'final'})
        self.assertEqual(final['verdict'], 'confirmed')
        self.assertEqual(final['confirmed_slots'], [34])

        # Yet another process can audit both receipts and both photos.
        auditor = self.line()
        bundle = auditor.perform('handover-read', {'handover': 'final'})['deliveries'][0]
        self.assertEqual(bundle['control_receipt'], {'move': 'rs-c34', 'controller': 'box-old',
                                                     'epoch': 'box-old', 'from': 28, 'sent_raw': 4})
        self.assertEqual(bundle['arrival_receipt']['observed_raw'], 4)
        self.assertEqual(auditor.perform('camera-receipt', {'exposure': 'rs-photo-34'})['hit'], True)
        self.assertEqual(auditor.perform('camera-receipt', {'exposure': 'rs-photo-10'})['hit'], False)
        self.assertEqual(auditor.perform('move-record', {'move': 'rs-c10-b'})['readback']['physical'], 10)
        health_before = auditor.health()

        # Re-transmitting the continuation through a fresh Line changes nothing.
        again = self.line()
        again.perform('move-go', {'move': 'rs-c10-b', 'controller': 'box-b'})
        again.perform('move-arrive', {'move': 'rs-c10-b', 'gauge': 'new-head', 'observed_raw': 48})
        again.perform('camera-snap', {'run': 'replay', 'move': 'rs-c10-b',
                                      'exposure': 'rs-photo-10', 'camera': 'eye',
                                      'marker': 'other-imprint', 'physical': 10,
                                      'pixels': OTHER_PIXELS})
        again.perform('handover-deliver', {'run': 'replay', 'handover': 'final'})
        self.assertEqual(again.health()['cursor'], health_before['cursor'])
        self.assertEqual(again.perform('camera-log', {'run': 'replay'})['exposures'], 2)
        self.assertEqual(again.perform('move-cost', {'run': 'replay'})['distance'], 30)
        # The journal is a valid hash-chained sequence after all reopen writes.
        history = again.perform('book-history', {'limit': 250})
        self.assertEqual(history['cursor'], health_before['cursor'])


if __name__ == '__main__':
    unittest.main()
