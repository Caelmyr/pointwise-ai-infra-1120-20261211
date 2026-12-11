from toothwatch.inputs import OperatorError
from workcell import Workcell


class TestTeeth(Workcell):
    def setUp(self):
        super().setUp()
        self.setup_run()
        self.use_wheel()

    def send(self, rows, shard='s1'):
        return self.op('tooth-ship', run='shift', shard=shard, rows=rows)

    def test_reverse_wheel_phases_round_trip_on_two_aliases(self):
        for point in (10,34):
            prediction = self.op('tooth-predict', wheel='reverse', physical=point)
            self.assertEqual(prediction['phase'], 1)
        self.send([{'wheel':'reverse','frame':'p','phase':1}])
        for point, expected in [(10,True),(34,True),(11,False)]:
            self.assertEqual(self.op('tooth-point', run='shift', physical=point)['verdict'], expected)
        self.assertEqual(self.op('tooth-read', run='shift')['rows'][0]['residue'], 2)

    def test_mask_unread_and_valid_zero_are_independent(self):
        self.send([{'wheel':'reverse','frame':'k','state':'masked'}, {'wheel':'reverse','frame':'u','state':'unread'}])
        self.assertIsNone(self.op('tooth-point', run='shift', physical=3)['verdict'])
        self.send([{'wheel':'reverse','frame':'z','phase':0}], 's2')
        self.assertTrue(self.op('tooth-point', run='shift', physical=3)['verdict'])
        counts = self.op('tooth-arrivals', run='shift')['wheels']['reverse']
        self.assertEqual(counts, {'present':1,'masked':1,'unread':1})
        isolated = self.op('tooth-read',run='shift',state='masked')['rows']
        self.assertEqual([row['frame'] for row in isolated], ['k'])

    def test_mask_with_sensor_value_and_sensor_duplication_are_rejected(self):
        with self.assertRaisesRegex(OperatorError, 'must have no phase'):
            self.send([{'wheel':'reverse','frame':'k','state':'masked','phase':1}])
        with self.assertRaisesRegex(OperatorError, 'different wheel'):
            self.use_wheel(wheel='extra')
        self.assertEqual(self.op('tooth-read', run='shift')['rows'], [])

    def test_arrival_order_with_duplicate_frames_changes_no_witness(self):
        a = {'wheel':'reverse','frame':'a','phase':1}
        b = {'wheel':'reverse','frame':'b','phase':1}
        self.send([b,a])
        first = self.op('tooth-read', run='shift')
        self.send([a,b,b], 's2')
        self.assertEqual(self.op('tooth-read', run='shift'), first)
        self.assertEqual(self.op('tooth-frame', run='shift', wheel='reverse', frame='b')['shards'], ['s1','s2'])

    def test_conflict_inside_one_shard_cannot_add_even_one_frame(self):
        with self.assertRaisesRegex(OperatorError, 'conflicting observations'):
            self.send([{'wheel':'reverse','frame':'a','phase':0},{'wheel':'reverse','frame':'a','phase':1}])
        self.assertEqual(self.op('tooth-read', run='shift')['rows'], [])

    def test_repeated_frame_is_isolated_by_run_scope(self):
        self.setup_run(run='next')
        self.send([{'wheel':'reverse','frame':'a','phase':0}])
        self.op('tooth-ship', run='next', shard='s1', rows=[{'wheel':'reverse','frame':'a','phase':1}])
        self.assertEqual(self.op('tooth-shard', run='next', shard='s1')['readings'][0]['phase'], 1)
        self.assertEqual(self.op('tooth-shard', run='shift', shard='s1')['readings'][0]['phase'], 0)

    def test_single_wheel_window_retains_negative_origin_and_endpoints(self):
        self.assertEqual(self.op('tooth-window', wheel='reverse', phase=1, window=[-2,26]),
                         {'wheel':'reverse','window':[-2,26],'physical_residue':2,'count':4,'first':2,'last':26,'period':8})
        self.assertEqual(self.op('tooth-window', wheel='reverse', phase=1, window=[3,9])['count'],0)

    def test_calibration_keeps_failed_reads_and_never_conceals_negative_ticks(self):
        out = self.op('tooth-calibration', wheel='reverse', bench=[{'physical':-2,'phase':5},{'physical':10,'phase':0}])
        self.assertFalse(out['passes'])
        self.assertEqual([v['predicted'] for v in out['checks']], [5,1])
        self.assertEqual([v['exact_match'] for v in out['checks']], [True,False])

    def test_unregistered_and_misordered_scope_never_authorize_an_alien_window(self):
        with self.assertRaisesRegex(OperatorError,'registry|did not arrive'):
            self.send([{'wheel':'missing','frame':'a','phase':0}])
        with self.assertRaisesRegex(OperatorError,'outside the inspection window'):
            self.op('tooth-point',run='shift',physical=1)
        by_wheel = self.op('tooth-registry',run='shift')['wheels']
        self.assertEqual(by_wheel[0]['coverage'],{'present':[],'masked':[],'unread':[]})
        self.assertEqual(by_wheel[0]['registry']['offset'],3)
