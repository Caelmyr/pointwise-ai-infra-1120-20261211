from toothwatch.inputs import OperatorError
from workcell import Workcell


class TestRail(Workcell):
    def test_reduced_units_and_canonical_replay(self):
        read = self.op('rail-read')
        self.assertEqual(read['tick_mm'], [2, 3])
        cursor = self.book.cursor
        self.assertEqual(self.op('rail-set', **dict(read, tick_mm=[6, 9])), read)
        self.assertEqual(self.book.cursor, cursor)

    def test_reject_inverted_bounds_and_noninteger_tick(self):
        source = self.op('rail-read')
        with self.assertRaisesRegex(OperatorError, 'empty bounds'):
            self.op('rail-set', **dict(source, bounds=[2, 2]))
        with self.assertRaisesRegex(OperatorError, 'initial needs an integer'):
            self.op('rail-set', **dict(source, initial=True))
        self.assertEqual(self.op('rail-read'), source)

    def test_inclusive_zone_endpoint_and_separate_reference_marker(self):
        for key, window, kind in [('start', [-2, 1], 'reference'), ('overlap', [1,8], 'inspection')]:
            self.op('rail-zone', zone=key, window=window, usage=kind)
        self.assertEqual([z['name'] for z in self.op('rail-zones-at', physical=1)['matches']], ['start','overlap'])
        self.assertEqual(self.op('rail-zones-at', physical=52)['matches'], [])
        self.assertFalse(self.op('rail-zone-proof', zone='start')['contains'])

    def test_travel_card_keeps_direction_and_counts_reversals(self):
        route = self.op('rail-distance', positions=[28,34,10,10])
        self.assertEqual(route['distance_ticks'], 30)
        self.assertEqual(route['distance_mm'], [20,1])
        self.assertEqual([hop['direction'] for hop in route['segments']], [1,-1,0])
        self.assertEqual(self.op('rail-distance', positions=[0])['segments'], [])

    def test_envelope_uses_signed_margin_where_out_of_bounds(self):
        self.op('rail-zone', zone='guard', window=[-1,1], usage='reference')
        comparison = self.op('rail-clearance', physical=0, radius=4)
        self.assertEqual(comparison['envelope'], [-4,4])
        self.assertFalse(comparison['in_gauge'])
        self.assertEqual(comparison['edge_margin']['left'], -2)
        self.assertEqual(comparison['zones'], ['guard'])

    def test_nearest_window_is_a_physical_direction_decision(self):
        self.assertEqual(self.op('rail-nearest', window=[-1,10])['steps_to_window'], 18)
        self.assertEqual(self.op('rail-nearest', window=[-1,10])['closer_boundary'], 'right')
        self.assertEqual(self.op('rail-nearest', window=[30,50])['nearest'], 30)
        self.assertIsNone(self.op('rail-nearest', window=[28,28])['closer_boundary'])

    def test_reference_zones_count_when_segment_travels_in_reverse(self):
        self.op('rail-zone', zone='low', window=[0,4], usage='reference')
        self.op('rail-zone', zone='rack', window=[8,14], usage='inspection')
        report = self.op('rail-crossings', positions=[50,2,8])
        self.assertEqual([r['reference_zones'] for r in report['legs']], [['low'], ['low']])
        card = self.op('rail-adjacent-reference', physical=8)
        self.assertEqual(card['flanks']['left'], {'zone': 'low','physical':4,'distance':4})
        self.assertIsNone(card['flanks']['right'])

    def test_ruler_marks_use_absolute_origin_and_degenerate_window(self):
        self.assertEqual(self.op('rail-ruler', window=[-1,12], origin=3, spacing=4),
                         {'window':[-1,12], 'count':4,'first':-1,'last':11,'interval_mm':[8,3]})
        self.assertEqual(self.op('rail-ruler', window=[0,0], origin=3, spacing=4)['count'], 0)
