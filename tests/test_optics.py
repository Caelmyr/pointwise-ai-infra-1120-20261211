from toothwatch.inputs import OperatorError
from workcell import Workcell


class TestOptics(Workcell):
    def setUp(self):
        super().setUp()
        self.setup_run()
        self.set_datum()
        self.camera()
        self.run_move('move1',34)

    def test_optical_mean_counts_only_measured_pixels_and_preserves_fraction(self):
        quality = self.op('camera-assay',camera='glass',pixels=[100,None,101])
        self.assertEqual(quality['mean'],[201,2])
        self.assertEqual(quality['measured_pixels'],2)
        self.assertEqual(quality['masked_pixels'],1)
        self.assertTrue(quality['adequate'])
        dim = self.op('camera-assay',camera='glass',pixels=[98,101])
        self.assertFalse(dim['adequate'])

    def test_valid_marker_at_foreign_locator_cannot_be_registered(self):
        with self.assertRaisesRegex(OperatorError,'image locator disagrees'):
            self.photo(physical=10)
        self.assertEqual(self.op('camera-log',run='shift')['exposures'],0)
        self.assertTrue(self.op('move-record',move='move1')['readback']['at_target'])
        saved = self.photo()
        self.assertTrue(saved['hit'])
        self.assertTrue(self.op('camera-lineage',exposure='photo1')['position_consistent'])

    def test_unscorable_shot_with_masks_and_outliers_never_becomes_proof(self):
        with self.assertRaisesRegex(OperatorError,'too few measured'):
            self.photo(pixels=[None,None,22])
        with self.assertRaisesRegex(OperatorError,'pixel needs an integer'):
            self.photo(pixels=[100,256])
        self.assertEqual(self.op('camera-log',run='shift')['photos'],[])

    def test_camera_cannot_reattach_new_exposure_to_a_past_visit(self):
        self.run_move('departed',10)
        with self.assertRaisesRegex(OperatorError,'left the arrived'):
            self.photo()
        self.run_move('returned',34)
        with self.assertRaisesRegex(OperatorError,'left the arrived'):
            self.photo()

    def test_archived_photo_survives_controller_change_and_late_request(self):
        original = self.photo()
        self.set_datum(epoch='b',anchor=34,observed_physical=34,observed_raw=0,previous='a')
        self.run_move('next',10)
        cursor = self.book.cursor
        self.assertEqual(self.photo(),original)
        self.assertEqual(self.book.cursor,cursor)
        self.assertEqual(self.op('camera-spot',run='shift',physical=34)['capture_epochs'],['a'])

    def test_camera_per_visit_uses_actual_exposure_identity(self):
        self.photo()
        with self.assertRaisesRegex(OperatorError,'already used this movement'):
            self.photo(exposure='second')
        self.run_move('new-site',10)
        verified = self.photo(exposure='third',move='new-site',physical=10,marker='some-other')
        self.assertFalse(verified['hit'])
        self.assertEqual(self.op('camera-log',run='shift')['matches'],[34])

    def test_exposure_card_reports_true_saturated_count_and_median(self):
        self.photo(pixels=[0,None,120,255,255])
        report = self.op('camera-exposure-card',exposure='photo1')
        self.assertEqual(report['statistics']['saturated'],2)
        self.assertEqual(report['statistics']['median'],[375,2])
        self.assertEqual(report['statistics']['yield'],[4,5])
        self.assertEqual(report['statistics']['mean'],[315,2])

    def test_quality_report_is_weighted_by_measured_pixels(self):
        self.photo(pixels=[100,110])
        self.run_move('new-site',10)
        self.photo(exposure='second',move='new-site',physical=10,pixels=[90,None,100,110,120])
        qa = self.op('camera-quality',run='shift')['camera_quality']['glass']
        self.assertEqual(qa,{'shots':2,'good':2,'pixels':6,'mean':[105,1]})
        delta = self.op('camera-delta',exposure='second',reference='photo1')
        self.assertEqual(delta['mean_delta'],[0,1])
        self.assertEqual(delta['measured_pixels_delta'],2)

    def test_bench_photos_report_each_frame_without_creating_exposure(self):
        initial = self.book.cursor
        result = self.op('camera-test-card',camera='glass',frames=[[30,50],[110,120,130]])
        self.assertFalse(result['all_adequate'])
        self.assertEqual([frame['frame'] for frame in result['frames']],[0,1])
        self.assertEqual([frame['statistics']['mean'] for frame in result['frames']],[[40,1],[120,1]])
        self.assertEqual(self.book.cursor,initial)
