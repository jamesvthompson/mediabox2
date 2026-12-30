"""Use disposable copies to verify offline comparison and uptime checks."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import field_checks
import soak


class FieldChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.before, self.after = [Path(folder.name)/i for i in ('first','second')]
        for path in (self.before,self.after):
            db = sqlite3.connect(path)
            db.execute('CREATE TABLE Tags (Id INTEGER, Label TEXT)')
            db.execute("INSERT INTO Tags VALUES (1, 'private label')")
            db.commit()
            db.close()

    def test_identical_and_changed_records_without_writes(self):
        original = self.before.read_bytes()
        check = field_checks.compare(self.before,self.after)
        self.assertEqual(check,dict(status='matched',tables=['Tags']))
        db = sqlite3.connect(self.after)
        db.execute("UPDATE Tags SET Label = 'other'")
        db.commit()
        db.close()
        check = field_checks.compare(self.before,self.after)
        self.assertEqual(check,dict(status='different',table='Tags'))
        self.assertEqual(self.before.read_bytes(),original)
        self.assertNotIn('private label',json.dumps(check))

    def test_reject_active_and_linked_copies(self):
        link = self.before.with_name('link')
        link.symlink_to(self.before)
        self.after.with_name('second-wal').write_bytes(b'pending')
        for target in (self.before,link,self.after):
            with self.assertRaises(ValueError):
                field_checks.compare(self.before,target)

    def test_restarts_even_with_no_docker_restart_count(self):
        def sample(start):
            return soak.sample(['test'],Mock(side_effect=['abc',f'abc running 0 none {start}']))
        with patch.object(soak,'sample',side_effect=[sample('a'),sample('b')]), patch.object(soak.time,'sleep'):
            with self.assertRaisesRegex(soak.ObservationError,'restart'):
                soak.monitor(['test'],60,10)

    def test_quick_observation_never_counts_as_three_days(self):
        with patch.object(soak,'sample',return_value={'abc':0}), patch.object(soak.time,'monotonic',side_effect=[0,2]), patch('builtins.print') as log:
            soak.monitor(['test'],1,1,lambda:['manager'])
        last = json.loads(log.call_args.args[0])
        self.assertTrue(last['complete'])
        self.assertFalse(last['observed72h'])
        self.assertEqual(last['http'],['manager'])
