from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from toothwatch.desk import Line
from toothwatch.inputs import OperatorError
from toothwatch.folio.service import open_book


class TestFolio(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.path = Path(workspace.name) / 'shift.ndjson'
        self.line = Line(self.path)
        self.line.perform('rail-set',{'rail':'a','bounds':[0,50],'initial':10,'service_gate':0})

    def test_atomic_file_stays_unchanged_on_conflict_after_partial_events(self):
        self.line.perform('tooth-run',{'run':'run','window':[0,40],'marker':'paint'})
        self.line.perform('tooth-enroll',{'wheel':'w','sensor':'s','pitch':6})
        given = {'run':'run','rows':[{'wheel':'w','frame':'z','phase':1}]}
        self.line.perform('tooth-ship',dict(given,shard='day'))
        before = self.path.read_bytes()
        wrong = [{'wheel':'w','frame':'a','phase':1},{'wheel':'w','frame':'z','phase':2}]
        with self.assertRaisesRegex(OperatorError,'conflicts with the saved'):
            self.line.perform('tooth-ship',dict(given,shard='conflict',rows=wrong))
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(len(self.line.perform('tooth-read',{'run':'run'})['rows']),1)

    def test_reopen_uses_exact_saved_prefix_under_new_writes(self):
        anchor = self.line.health()
        self.line.perform('rail-zone',{'zone':'z','window':[8,12],'usage':'inspection'})
        reopened = Line(self.path)
        review = reopened.perform('book-prefix',{'seq':anchor['cursor'],'sha256':anchor['head']})
        self.assertTrue(review['matches'])
        self.assertEqual(review['latest'],2)
        self.assertEqual(reopened.perform('book-checkpoint',{'through':1})['counts'],{'rail':1})

    def test_tampered_record_fails_read_without_rewriting_archive(self):
        raw = self.path.read_bytes().replace(b'"initial":10',b'"initial":11')
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(OperatorError,'entry 1'):
            self.line.health()
        self.assertEqual(self.path.read_bytes(),raw)

    def test_concurrent_writers_preserve_all_separate_zones(self):
        def write(slot):
            return Line(self.path).perform('rail-zone',{'zone':f'r{slot}','window':[slot,slot+1],'usage':'inspection'})
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(write,range(8)))
        self.assertEqual(len(results),8)
        self.assertEqual(self.line.health()['counts'],{'rail':1,'zone':8})
        available = self.line.perform('book-history',{'kind':'zone'})['page']
        self.assertEqual(sorted(rec['name'] for rec in available),[f'r{slot}' for slot in range(8)])

    def test_page_filters_and_carries_original_cursor(self):
        for slot in range(3):
            self.line.perform('rail-zone',{'zone':f'z{slot}','window':[slot,slot],'usage':'inspection'})
        page = self.line.perform('book-history',{'kind':'zone','limit':2})
        self.assertEqual([event['seq'] for event in page['page']],[2,3])
        self.assertEqual(page['next'],3)
        tail = self.line.perform('book-history',{'kind':'zone','after':3})
        self.assertEqual(tail['page'][0]['name'],'z2')
        self.assertIsNone(tail['next'])

    def test_lineage_cannot_reorder_proofs_and_neighbors_respect_file_start(self):
        self.line.perform('rail-zone',{'zone':'mark','window':[1,2],'usage':'inspection'})
        with self.assertRaisesRegex(OperatorError,'journal order'):
            self.line.perform('book-lineage',{'sequence':[2,1]})
        bridge = self.line.perform('book-lineage',{'sequence':[1,2]})
        neighbor = self.line.perform('book-neighbors',{'seq':1,'radius':1})
        self.assertEqual(bridge['head'],neighbor['events'][1]['sha256'])
        self.assertEqual((neighbor['start'],neighbor['end']),(1,2))

    def test_read_transaction_does_not_persist_mutation(self):
        before = self.path.read_bytes()
        with self.assertRaisesRegex(RuntimeError,'read action modified'):
            with open_book(self.path) as book:
                book.record('zone','wrong',{'point':3})
        self.assertEqual(self.path.read_bytes(),before)

    def test_clean_replay_produces_no_additional_physical_events(self):
        payload = {'zone':'outlet','window':[39,50],'usage':'transfer'}
        once = self.line.perform('rail-zone',payload)
        before = self.path.read_bytes()
        self.assertEqual(Line(self.path).perform('rail-zone',payload),once)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual([json.loads(line)['seq'] for line in before.splitlines()],[1,2])

    def test_prefix_mismatch_and_event_position_are_read_only(self):
        self.line.perform('rail-zone',{'zone':'check','window':[15,17],'usage':'reference'})
        cursor = self.line.health()['cursor']
        query = self.line.perform('book-event',{'seq':2})
        self.assertTrue(query['latest'])
        self.assertTrue(query['previous_available'])
        self.assertEqual(query['event']['body']['name'],'check')
        verified = self.line.perform('book-prefix',{'seq':2,'sha256':'0'*64})
        self.assertFalse(verified['matches'])
        self.assertEqual(self.line.health()['cursor'],cursor)
