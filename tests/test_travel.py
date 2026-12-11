from toothwatch.inputs import OperatorError
from workcell import Workcell


class TestTravel(Workcell):
    def setUp(self):
        super().setUp()
        self.setup_run()
        self.set_datum()

    def test_absolute_target_encoding_and_signed_displacement(self):
        plan = self.move('go',34)
        self.assertEqual(plan['controller_target'],4)
        sent = self.op('move-go',move='go',controller='motor')
        self.assertEqual((sent['from'],sent['sent_raw']),(28,4))
        done = self.op('move-arrive',move='go',gauge='shaft',observed_raw=4)
        self.assertTrue(done['at_target'])
        self.assertEqual(done['physical'],34)
        self.assertEqual(self.op('move-cost',run='shift')['millimetres'],[4,1])

    def test_arrival_other_slot_is_archived_as_a_miss(self):
        self.move('go',34)
        self.op('move-go',move='go',controller='motor')
        recorded = self.op('move-arrive',move='go',gauge='shaft',observed_raw=68)
        self.assertEqual(recorded['physical'],2)
        self.assertFalse(recorded['at_target'])
        self.assertEqual(self.op('rail-status')['physical'],2)
        self.assertEqual(self.op('move-cost',run='shift')['missed'],1)
        self.assertEqual(self.op('move-replay',move='go')['measured'],2)

    def test_flight_admits_one_continuous_physical_command(self):
        self.move('first',34)
        self.move('second',10)
        old = self.op('move-go',move='first',controller='motor')
        with self.assertRaisesRegex(OperatorError,'in flight'):
            self.op('move-go',move='second',controller='motor')
        self.assertTrue(self.op('rail-status')['busy'])
        self.assertEqual(self.op('move-go',move='first',controller='motor'),old)
        self.assertEqual(len(self.book.kinds('flight')),1)

    def test_older_datum_does_not_mean_old_move_has_moved(self):
        old = self.move('stale',10)
        self.set_datum(epoch='b',anchor=28,observed_raw=0,previous='a')
        pending = self.op('move-pending',run='shift')['pending']
        self.assertEqual(pending,[{'move':'stale','destination':10,'status':'waiting','epoch':'a','address_current':False}])
        with self.assertRaisesRegex(OperatorError,'older datum'):
            self.op('move-go',move='stale',controller='motor')
        self.assertEqual(self.move('stale',10),old)
        self.assertEqual(self.move('current',10)['controller_target'],36)

    def test_run_windows_and_service_gate_have_separate_intents(self):
        with self.assertRaisesRegex(OperatorError,'inside the run window'):
            self.move('wrong',0)
        with self.assertRaisesRegex(OperatorError,'service gate'):
            self.move('wrong',10,'index')
        gate = self.run_move('gate',0,'index')
        self.assertEqual(gate['physical'],0)
        self.assertTrue(self.op('rail-status')['at_gate'])

    def test_cancelled_moves_never_dispatch_and_fed_moves_cannot_cancel(self):
        self.move('drop',34)
        verdict = self.op('move-cancel',move='drop',operator='reader',reason='guard closed')
        self.assertEqual(verdict['reason'],'guard closed')
        with self.assertRaisesRegex(OperatorError,'withdrawn'):
            self.op('move-go',move='drop',controller='motor')
        self.run_move('run',34)
        with self.assertRaisesRegex(OperatorError,'physical consequences'):
            self.op('move-cancel',move='run',operator='reader',reason='shift finished')

    def test_persisted_direction_totals_across_short_legs(self):
        self.run_move('go',34)
        self.run_move('back',10)
        report = self.op('move-directions',run='shift')
        self.assertEqual(report['ticks'],{'forward':6,'backward':24,'stationary':0})
        self.assertEqual(report['reversals'],1)
        self.assertEqual(report['epochs'],{'a':30})
        footprint = self.op('move-footprint',run='shift')
        self.assertEqual(footprint['span'],[10,34])
        self.assertEqual(footprint['purpose']['scan'],{'distance':30,'visits':2,'misses':0})

    def test_move_readback_and_named_plan_are_idempotent(self):
        first = self.run_move('again',34)
        cursor = self.book.cursor
        self.assertEqual(self.run_move('again',34),first)
        self.assertEqual(self.book.cursor,cursor)
        with self.assertRaisesRegex(OperatorError,'another destination'):
            self.move('again',10)
        self.assertTrue(self.op('move-wire-check',move='again')['command_matches'])
