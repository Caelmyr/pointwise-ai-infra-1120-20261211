from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from toothwatch.__main__ import main
from toothwatch.desk import Line
from toothwatch.endpoint import open_server


class TestInterfaces(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.file = Path(work.name) / 'archive.ndjson'
        self.env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]/'src'),PYTHONDONTWRITEBYTECODE='1')

    def cli(self, *arguments, **kwargs):
        command = [sys.executable,'-m','toothwatch','--journal',str(self.file),*arguments]
        return subprocess.run(command,env=self.env,text=True,capture_output=True,timeout=4,**kwargs)

    def server(self):
        srv = open_server(Line(self.file),'127.0.0.1',0)
        self.addCleanup(srv.server_close)
        thread = Thread(target=srv.serve_forever,kwargs={'poll_interval':.01})
        thread.start()
        self.addCleanup(thread.join,1)
        self.addCleanup(srv.shutdown)
        return f'http://127.0.0.1:{srv.server_port}'

    def fetch(self,url,path,body=None):
        raw = None if body is None else json.dumps(body).encode()
        with urlopen(Request(url+path,data=raw),timeout=2) as response:
            return json.load(response)

    def test_cli_manages_physical_slot_and_http_recovers_same_exposure(self):
        produced = json.loads(self.cli('demo',check=True).stdout)
        self.assertEqual(produced['arrival']['physical'],34)
        self.assertEqual(produced['dispatch']['sent_raw'],4)
        self.assertTrue(produced['exposure']['hit'])
        url = self.server()
        self.assertIn('/control/camera-snap',self.fetch(url,'/routes')['post'])
        self.assertEqual(self.fetch(url,'/healthz')['status'],'ok')
        response = self.fetch(url,'/control/camera-receipt',{'exposure':'supply-pulse'})
        self.assertEqual(response,produced['exposure'])

    def test_http_errors_are_explicit_for_json_shape_and_route(self):
        url = self.server()
        for route, data, status in [('/unknown',None,404),('/control/rail-set',[],400)]:
            with self.assertRaises(HTTPError) as result:
                self.fetch(url,route,data)
            with result.exception as error:
                self.assertEqual(error.code,status)
                self.assertIn('error',json.load(error))

    def test_benchmark_and_fault_are_actual_cli_actions(self):
        def run_command(*arguments):
            stdout = StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(main(['--journal', str(self.file), *arguments]), 0)
            return json.loads(stdout.getvalue())

        result = run_command('bench','--rounds','4')
        self.assertEqual(result['pairs'],4)
        self.assertGreater(result['p95_pair_us'],0)
        self.assertGreater(result['peak_bytes'],0)
        self.file = self.file.with_name('fault.ndjson')
        faults = run_command('fault','--seed','62')
        self.assertTrue(faults['unchanged'])
        self.assertEqual(set(faults['blocked']),{'tooth-ship','datum-point','camera-assay'})

    def test_http_write_reopens_through_subsequent_cli_read(self):
        server = self.server()
        report = {'rail':'web','bounds':[-10,40],'initial':6,'service_gate':-1}
        self.assertEqual(self.fetch(server,'/control/rail-set',report)['rail'],'web')
        read = self.cli('apply','rail-status','-',input='{}',check=True)
        restored = json.loads(read.stdout)
        self.assertEqual(restored['physical'],6)
        self.assertFalse(restored['at_gate'])
        self.assertIsNone(restored['active_epoch'])

    def test_health_after_disk_tamper_reports_unavailable_for_real_server(self):
        url = self.server()
        self.fetch(url,'/control/rail-set',{'rail':'web','bounds':[0,20],'initial':5,'service_gate':0})
        contents = self.file.read_bytes().replace(b'"initial":5', b'"initial":7')
        self.file.write_bytes(contents)
        with self.assertRaises(HTTPError) as failing:
            self.fetch(url,'/healthz')
        with failing.exception as error:
            self.assertEqual(error.code,503)
            self.assertIn('entry 1',json.load(error)['error'])
