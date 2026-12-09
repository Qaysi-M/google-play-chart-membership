import gzip
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from package_capped import encode_review, select_newest_ids, save_json


class CappedPackageTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE reviews(app_id TEXT,review_id TEXT,collected_at TEXT,payload TEXT,PRIMARY KEY(app_id,review_id))')

    def tearDown(self):
        self.db.close()

    def add(self, rid, date, app='one'):
        self.db.execute('INSERT INTO reviews VALUES (?,?,?,?)',
                        (app, rid, '2026-10-23', json.dumps({'reviewId': rid, 'at': date, 'score': 0, 'content': None})))

    def test_selects_posted_date_not_insertion_or_collection_order(self):
        self.add('new', '2026-10-21T12:00:00')
        self.add('old', '2020-01-01T00:00:00')
        self.add('middle', '2026-09-01T00:00:00')
        ids, missing = select_newest_ids(self.db, 'one', 2)
        self.assertEqual(ids, {1, 3})
        self.assertEqual(missing, 0)

    def test_missing_dates_last_and_equal_dates_have_stable_id_tie_break(self):
        self.add('missing', None)
        self.add('z', '2026-01-01T00:00:00')
        self.add('a', '2026-01-01T00:00:00')
        self.add('broken', 'unknown')
        self.add('different-app', '2027-01-01T00:00:00', 'two')
        self.assertEqual(select_newest_ids(self.db, 'one', 1), ({3}, 0))
        self.assertEqual(select_newest_ids(self.db, 'one', 4), ({1, 2, 3, 4}, 2))

    def test_output_keeps_review_values_and_links(self):
        payload = '{"reviewId":"r","score":0,"content":"line\\ntext","at":null,"custom":[1,null]}'
        line = encode_review('app', 'r', 'captured', payload)
        row = json.loads(line)
        self.assertEqual(row['review'], json.loads(payload))
        self.assertEqual(row['app_id'], 'app')
        self.assertEqual(row['review_id'], 'r')
        self.assertEqual(row['collected_at'], 'captured')
        self.assertEqual(line.count(b'\n'), 1)

    def test_archive_members_round_trip(self):
        members = gzip.compress(b'first\n', mtime=0) + gzip.compress(b'second\n', mtime=0)
        self.assertEqual(gzip.decompress(members), b'first\nsecond\n')

    def test_checkpoint_recovers_from_temporary_windows_lock(self):
        original_replace = Path.replace
        attempts = []
        def briefly_locked(path, target):
            attempts.append(path)
            if len(attempts) < 3:
                raise PermissionError('Temporary reader lock')
            return original_replace(path, target)
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'checkpoint.json'
            path.write_text('{"completed": []}', encoding='utf-8')
            with patch.object(Path, 'replace', briefly_locked), patch('package_capped.time.sleep'):
                save_json(path, {'completed': ['category']})
            self.assertEqual(json.loads(path.read_text()), {'completed': ['category']})
            self.assertEqual(len(attempts), 3)


if __name__ == '__main__':
    unittest.main()
