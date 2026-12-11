from toothwatch.inputs import OperatorError
from workcell import Workcell


class TestDatum(Workcell):
    def setUp(self):
        super().setUp()
        self.set_datum()

    def test_signed_electrical_window_in_reverse(self):
        expected = {'epoch':'a','at_left':76,'at_right':-32,'electrical':[-32,76]}
        self.assertEqual(self.op('datum-range'), expected)
        lookup = self.op('datum-point', physical=52)
        self.assertEqual(lookup['raw'], -32)
        self.assertEqual(self.op('datum-point', raw=-32), lookup)
        with self.assertRaisesRegex(OperatorError, 'raw witness disagrees'):
            self.op('datum-point', raw=-30, physical=52)

    def test_between_ticks_and_beyond_rail_are_distinct(self):
        half = self.op('datum-admissible', raw=7)
        self.assertEqual(half, {'fits_range':True,'on_tick':False,'eligible':False,'epoch':'a','physical':None})
        before = self.op('datum-admissible', raw=78)
        self.assertFalse(before['fits_range'])
        self.assertTrue(before['on_tick'])
        with self.assertRaisesRegex(OperatorError,'between physical ticks'):
            self.op('datum-point', raw=7)

    def test_pair_fitting_preserves_integer_direction(self):
        data = [{'physical':34,'raw':4},{'physical':10,'raw':52}]
        verdict = self.op('datum-pair', pair=data)
        self.assertEqual((verdict['anchor'],verdict['direction'],verdict['scale']), (34,-1,2))
        data[1]['raw'] = 51
        with self.assertRaisesRegex(OperatorError,'whole encoder scale'):
            self.op('datum-pair', pair=data)

    def test_zero_change_requires_matching_predecessor_and_actual_witness(self):
        failing = {'epoch':'b','anchor':28,'observed_raw':0,'previous':'missing'}
        with self.assertRaisesRegex(OperatorError,'does not match the current'):
            self.set_datum(**failing)
        self.assertEqual(self.op('datum-read')['epoch'],'a')
        failing.update(previous='a', observed_raw=2)
        with self.assertRaisesRegex(OperatorError,'disagrees'):
            self.set_datum(**failing)
        self.assertEqual(len(self.op('datum-list')['epochs']),1)

    def test_reset_resting_position_checks_offsets_and_keeps_old_projections(self):
        self.set_datum(epoch='b',anchor=28,observed_raw=0,previous='a')
        self.assertEqual(self.op('datum-point', physical=10)['raw'],36)
        self.assertEqual(self.op('datum-point', epoch='a',physical=10)['raw'],52)
        comparison = self.op('datum-compare', earlier='a',later='b',positions=[10,34])
        self.assertEqual([row['step_delta'] for row in comparison['projections']],[-16,-16])

    def test_zero_change_during_motion_is_refused(self):
        self.setup_run()
        self.move('move1',34)
        self.op('move-go', move='move1',controller='motor')
        with self.assertRaisesRegex(OperatorError,'while the carriage is moving'):
            self.set_datum(epoch='b',anchor=28,observed_raw=0,previous='a')

    def test_archived_epoch_replay_keeps_new_current_datum(self):
        previous = self.op('datum-read')
        self.set_datum(epoch='b',anchor=28,observed_raw=0,previous='a')
        count = self.book.cursor
        self.assertEqual(self.set_datum(), previous)
        self.assertEqual(self.book.cursor,count)
        self.assertEqual(self.op('datum-read')['epoch'],'b')

    def test_clearance_tracks_reverse_step_sense_in_physical_units(self):
        report = self.op('datum-clearance', raw=4)
        self.assertEqual(report['positive_steps_move_to'],'left')
        self.assertEqual((report['to_left_steps'],report['to_right_steps']),(72,36))
        self.assertEqual(report['to_left_mm'],[24,1])
        self.assertEqual(report['to_right_mm'],[12,1])

    def test_resting_dry_run_does_not_enroll_new_controller(self):
        cursor = self.book.cursor
        proposed = dict(epoch='preview',anchor=28,raw_at_anchor=0,direction=1,scale=4,gauge='ruler')
        preview = self.op('datum-resting',**proposed,observed_raw=3)
        self.assertFalse(preview['matches'])
        self.assertEqual(preview['error'],3)
        self.assertEqual(preview['expected'],0)
        self.assertEqual(preview['physical'],28)
        self.assertEqual(self.book.cursor,cursor)
