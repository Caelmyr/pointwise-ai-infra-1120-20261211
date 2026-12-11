"""End-to-end checks for scripts/replay_campaign.py through the real CLI entry.

These tests spawn the replay driver as a separate process; the driver in turn drives
``python -m toothwatch apply <action> <json>`` subprocesses, so the normal delivery,
the cross-process continuation and both fault injections are exercised exactly as a
duty operator would run them.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / 'scripts' / 'replay_campaign.py'
SRC = REPO / 'src'


class TestReplayProductionEntry(unittest.TestCase):
    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.workdir = Path(self.work.name) / 'replay'
        self.env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE='1')

    def run_driver(self, *arguments, timeout=240):
        return subprocess.run([sys.executable, str(SCRIPT), *arguments],
                              cwd=str(REPO), env=self.env, text=True,
                              capture_output=True, timeout=timeout)

    def scenario_results(self, stdout):
        results = {}
        for line in stdout.splitlines():
            if line.startswith('SCENARIO_RESULT '):
                payload = json.loads(line[len('SCENARIO_RESULT '):])
                results[payload['scenario']] = payload
        return results

    def test_all_scenarios_demo_and_both_failures_through_cli(self):
        proc = self.run_driver('all', '--workdir', str(self.workdir))
        self.assertEqual(proc.returncode, 0, msg=proc.stderr[-4000:] + proc.stdout[-4000:])
        marker = 'REPLAY_SUMMARY '
        summary_line = next(line for line in proc.stdout.splitlines() if line.startswith(marker))
        summary = json.loads(summary_line[len(marker):])
        results = {item['scenario']: item for item in summary['scenarios']}
        self.assertEqual(set(results), {'delivery', 'resume-a', 'resume-b',
                                        'fault-address', 'fault-camera'})

        delivery = results['delivery']
        self.assertEqual(delivery['candidates'], [10, 34])
        self.assertEqual(delivery['verdict'], 'confirmed')
        self.assertEqual(delivery['confirmed_slots'], [34])
        self.assertEqual((delivery['travel_ticks'], delivery['exposures']), (62, 1))
        self.assertTrue(delivery['idempotent'])
        self.assertEqual(delivery['cursor_before_replay'], delivery['cursor_after_replay'])

        resume_a = results['resume-a']
        self.assertEqual(resume_a['partial_verdict'], 'in_progress')
        self.assertEqual(resume_a['confirmed'], [34])
        self.assertEqual(resume_a['pending'], [10])
        self.assertEqual(resume_a['old_address_52_under_new_box'], 8)
        self.assertEqual(resume_a['next_move'], 'replay-cand-10-box-b')
        self.assertEqual(resume_a['next_raw'], 48)

        resume_b = results['resume-b']
        self.assertEqual(resume_b['verdict'], 'confirmed')
        self.assertEqual(resume_b['confirmed_slots'], [34])
        self.assertEqual((resume_b['travel_ticks'], resume_b['exposures']), (30, 2))
        self.assertIn('older datum', resume_b['stale_plan_blocked'])
        self.assertFalse(resume_b['photo_at_10_hit'])

        fault_addr = results['fault-address']
        self.assertEqual(fault_addr['planned_slot'], 10)
        self.assertEqual(fault_addr['measured_slot'], 2)
        self.assertFalse(fault_addr['at_target'])
        self.assertTrue(fault_addr['command_matches_wire'])
        self.assertIn('positioning check', fault_addr['photo_blocked'])
        self.assertEqual(fault_addr['exposures'], 0)
        self.assertEqual(fault_addr['handover_verdict'], 'in_progress')
        self.assertEqual(len(fault_addr['drive_faults']), 1)

        fault_camera = results['fault-camera']
        self.assertEqual(fault_camera['arrived_slot'], 34)
        self.assertEqual(fault_camera['camera_claimed_slot'], 10)
        self.assertIn('image locator disagrees', fault_camera['photo_blocked'])
        self.assertEqual(fault_camera['exposures'], 0)
        self.assertEqual(fault_camera['handover_verdict'], 'in_progress')
        self.assertEqual(fault_camera['pending'], [10, 34])

        # The delivery archive is independently reopenable through the production CLI:
        # the final handover and the photo receipt are both queryable in a new process.
        journal = self.workdir / 'delivery' / 'shift.ndjson'
        handover = self.cli_apply(journal, 'handover-read', {'handover': 'delivery-final'})
        self.assertEqual(handover['verdict'], 'confirmed')
        bundle = handover['deliveries'][0]
        self.assertEqual(bundle['control_receipt']['sent_raw'], 4)
        self.assertEqual(bundle['arrival_receipt']['observed_raw'], 4)
        self.assertTrue(bundle['lineage']['position_consistent'])
        receipt = self.cli_apply(journal, 'camera-receipt', {'exposure': 'replay-photo-34'})
        self.assertTrue(receipt['hit'])
        self.assertEqual(receipt['physical'], 34)

    def test_cross_process_resume_command_is_retransmissible_without_new_work(self):
        cross = self.workdir / 'cross'
        first_a = self.run_driver('resume-a', '--workdir', str(cross))
        self.assertEqual(first_a.returncode, 0, msg=first_a.stderr[-2000:])
        first_b = self.run_driver('resume-b', '--workdir', str(cross))
        self.assertEqual(first_b.returncode, 0, msg=first_b.stderr[-2000:])
        results = self.scenario_results(first_b.stdout)
        finished = results['resume-b']
        cursor_after_first = finished['cursor']

        # Reboot-style re-transmission of the whole continuation command.
        second_b = self.run_driver('resume-b', '--workdir', str(cross))
        self.assertEqual(second_b.returncode, 0, msg=second_b.stderr[-2000:])
        again = self.scenario_results(second_b.stdout)['resume-b']
        self.assertEqual(again['cursor'], cursor_after_first)
        self.assertEqual((again['travel_ticks'], again['exposures']), (30, 2))
        self.assertEqual(again['verdict'], 'confirmed')

        # The partial handover from the first shift is still readable alongside final.
        journal = cross / 'shift.ndjson'
        partial = self.cli_apply(journal, 'handover-read', {'handover': 'partial'})
        self.assertEqual(partial['verdict'], 'in_progress')
        self.assertEqual(partial['pending_slots'], [10])
        final = self.cli_apply(journal, 'handover-read', {'handover': 'final'})
        self.assertEqual(final['confirmed_slots'], [34])

    def cli_apply(self, journal, action, payload):
        proc = subprocess.run(
            [sys.executable, '-m', 'toothwatch', '--journal', str(journal),
             'apply', action, '-'],
            input=json.dumps(payload), env=self.env, text=True,
            capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        return json.loads(proc.stdout)


if __name__ == '__main__':
    unittest.main()
