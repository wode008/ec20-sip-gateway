import pathlib
import sqlite3
import tempfile
import unittest

from single_device_compat import baseline_schema, check_database


class SingleDeviceCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = pathlib.Path(self.tmp.name) / "gateway.sqlite"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.executescript(baseline_schema())
        self.db.execute("INSERT INTO settings VALUES(1,'admin','original-hash','1002')")
        self.db.commit()

    def multidevice(self, default=" DEFAULT 'quectel0'"):
        for table in ("sms", "calls"):
            self.db.execute(f"ALTER TABLE {table} ADD COLUMN line TEXT NOT NULL{default}")
        self.db.executescript("CREATE TABLE lines(id TEXT PRIMARY KEY); INSERT INTO lines VALUES('quectel0'); CREATE TABLE users(name TEXT PRIMARY KEY,secret TEXT); INSERT INTO users VALUES('he','preserved-secret');")
        self.db.commit()

    def test_legacy_database(self):
        self.assertEqual(check_database(self.path)["settings"], 1)

    def test_multidevice_database_is_unchanged_including_wal(self):
        self.db.execute("PRAGMA journal_mode=WAL")
        self.multidevice()
        self.db.execute("INSERT INTO sms(id,direction,number,body,status) VALUES('original','in','10086','original body','pending')")
        self.db.commit()
        before = self.path.read_bytes()
        wal = pathlib.Path(str(self.path) + "-wal").read_bytes()
        counts = check_database(self.path)
        self.assertEqual(counts["sms"], 1)
        self.assertEqual(counts["users"], 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(pathlib.Path(str(self.path) + "-wal").read_bytes(), wal)
        self.assertEqual(self.db.execute("SELECT secret FROM users").fetchall(), [("preserved-secret",)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM calls").fetchone(), (0,))

    def test_required_new_column_without_default_is_rejected(self):
        self.multidevice(default="")
        with self.assertRaises(sqlite3.IntegrityError):
            check_database(self.path)

    def test_other_line_is_rejected(self):
        self.multidevice()
        self.db.execute("INSERT INTO lines VALUES('quectel1')")
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "multiple line"):
            check_database(self.path)

    def test_records_on_other_line_are_rejected(self):
        self.multidevice()
        self.db.execute("INSERT INTO sms(id,direction,number,body,status,line) VALUES('other','in','10086','body','pending','quectel1')")
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "different cellular line"):
            check_database(self.path)

    def test_missing_legacy_table_is_rejected(self):
        self.db.execute("DROP TABLE sms")
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "Missing legacy tables"):
            check_database(self.path)


if __name__ == "__main__":
    unittest.main()
