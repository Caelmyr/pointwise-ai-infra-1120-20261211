from toothwatch.inputs import OperatorError
from workcell import Workcell


class TestIndexGate(Workcell):
    def setUp(self):
        super().setUp()
        self.setup_run()
        self.set_datum()
        self.reader()

    def test_slot_bounds_and_partial_tail(self):
        expected = [(-2,0,[-2,21]),(21,0,[-2,21]),(22,1,[22,45]),(52,2,[46,52])]
        for x, bin_number, span in expected:
            with self.subTest(point=x):
                sector = self.op('gate-sector',reader='g1',physical=x)
                self.assertEqual((sector['sector'],sector['bounds']),(bin_number,span))
        inventory = self.op('gate-inventory',reader='g1')
        self.assertTrue(inventory['short_tail'])
        self.assertEqual(inventory['sectors'],3)

    def test_gate_cert_restricts_site_without_replacing_camera(self):
        self.run_move('gate1',0,'index')
        proof = self.gate()
        self.assertEqual(proof['bounds'],[22,45])
        self.assertEqual(proof['supported'],[22,45])
        output = self.op('gate-match',proof='ref1',positions=[10,34,45,46])
        self.assertEqual(output['match'],[34,45])
        self.assertEqual(output['outside'],[10,46])
        self.assertEqual(self.op('camera-log',run='shift')['exposures'],0)

    def test_gate_rejects_wrong_guard_even_on_exact_gate_visit(self):
        self.run_move('gate1',0,'index')
        with self.assertRaisesRegex(OperatorError,'guard digit'):
            self.gate(guard=3)
        self.assertEqual(self.op('gate-history',run='shift')['proof_count'],0)
        self.assertEqual(self.gate()['sector'],1)
        self.assertTrue(self.op('gate-parity',proof='ref1',guard=4)['matches'])
        self.assertFalse(self.op('gate-parity',proof='ref1',guard=3)['matches'])

    def test_reference_cannot_be_taken_on_ordinary_slot_or_wrong_run(self):
        self.setup_run(run='other')
        self.run_move('scan',34)
        with self.assertRaisesRegex(OperatorError,'only be observed at the service gate'):
            self.gate(move='scan')
        self.run_move('gate1',0,'index',run='other')
        with self.assertRaisesRegex(OperatorError,'different inspection run'):
            self.gate()

    def test_gate_archive_replay_does_not_require_same_resting_position(self):
        self.run_move('gate1',0,'index')
        saved = self.gate()
        self.run_move('next',34)
        self.assertEqual(self.gate(),saved)
        with self.assertRaisesRegex(OperatorError,'left this service gate visit'):
            self.gate(proof='new')
        self.assertTrue(self.op('gate-audit',proof='ref1')['gate_evidence_valid'])

    def test_gate_window_retains_empty_overlap_explicitly(self):
        words = self.op('gate-window',reader='g1',run='shift',sectors=[0,1,2])['sectors']
        self.assertEqual([row['run_intersection'] for row in words],[[2,21],[22,45],None])
        self.assertEqual(words[2]['span'],[46,52])

    def test_reference_guard_does_not_hide_reading_wrong_sector(self):
        report = self.op('gate-align',reader='g1',samples=[{'physical':10,'sector':1,'guard':4},
                                                           {'physical':34,'sector':1,'guard':4}])
        self.assertFalse(report['valid'])
        self.assertEqual(report['samples'][0],{'physical':10,'sector':1,'sector_ok':False,'guard_ok':True})
        self.assertTrue(report['samples'][1]['sector_ok'])

    def test_reader_comparison_reports_actual_common_window(self):
        self.reader(reader='g2',sector_ticks=8)
        compared = self.op('gate-compare-readers', readers=['g1','g2'],physical=34)
        self.assertEqual(compared['common_span'],[30,37])
        self.assertEqual([row['sector'] for row in compared['reader_sectors']],[1,4])
