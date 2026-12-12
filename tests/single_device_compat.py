"""Check rollback compatibility on an in-memory copy, never the source DB.

Usage: python3 tests/single_device_compat.py /path/to/gateway.sqlite
       python3 -m unittest discover -s tests -p 'test_*.py'
"""
import argparse
import pathlib
import re
import sqlite3


SOURCE = pathlib.Path(__file__).resolve().parents[1] / "cmd/gateway/main.go"


def baseline_schema():
    return re.search(r"const schema = `\n(.*?)`", SOURCE.read_text(), re.S).group(1)


def check_database(path):
    # SQLite's online backup includes committed WAL content. All DDL and trial
    # writes below run exclusively against this disposable in-memory copy.
    uri = pathlib.Path(path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as source:
        memory = sqlite3.connect(":memory:")
        source.backup(memory)
    try:
        return check_copy(memory)
    finally:
        memory.close()


def check_copy(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required = {"settings", "sms", "calls", "logs"}
    if not required <= tables:
        raise ValueError("Missing legacy tables: " + ", ".join(sorted(required - tables)))
    before = {name: db.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall()
              for name in tables}
    counts = {name: len(rows) for name, rows in before.items()}
    if "lines" in tables and db.execute("SELECT id FROM lines").fetchall() not in ([], [("quectel0",)]):
        raise ValueError("Legacy gateway cannot preserve multiple line routing")
    for name in ("sms", "calls"):
        columns = {row[1] for row in db.execute(f'PRAGMA table_info("{name}")')}
        if "line" in columns and db.execute(
                f'SELECT count(*) FROM "{name}" WHERE line IS NOT ? ', ("quectel0",)).fetchone()[0]:
            raise ValueError("Legacy records contain a different cellular line")
    db.executescript(baseline_schema())
    db.execute("SELECT admin,hash,sip FROM settings WHERE id=1").fetchone()
    db.execute("SELECT id,direction,number,body,status,created FROM sms ORDER BY created DESC,rowid DESC LIMIT 200").fetchall()
    db.execute("SELECT id,direction,number,status,seconds,created FROM calls ORDER BY created DESC LIMIT 200").fetchall()
    db.execute("SELECT message,created FROM logs ORDER BY id DESC LIMIT 100").fetchall()
    for name, rows in before.items():
        if db.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall() != rows:
            raise ValueError("Legacy schema changed existing rows in " + name)
    # Exercise the old writer's omitted columns: new NOT NULL columns must
    # provide compatible defaults. The source database is never written.
    db.execute("INSERT INTO sms(id,direction,number,body,status) VALUES('rollback-compat-sms','out','10086','test','queued')")
    db.execute("INSERT INTO calls(id,direction,number,status,seconds,created) VALUES('rollback-compat-call','out','10086','ended',0,CURRENT_TIMESTAMP)")
    db.execute("INSERT INTO logs(message) VALUES('rollback compatibility test')")
    for name, record_id in (("sms", "rollback-compat-sms"), ("calls", "rollback-compat-call")):
        columns = {row[1] for row in db.execute(f'PRAGMA table_info("{name}")')}
        if "line" in columns and db.execute(f'SELECT line FROM "{name}" WHERE id=?', (record_id,)).fetchone() != ("quectel0",):
            raise ValueError("Legacy inserts select an unexpected line")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    args = parser.parse_args()
    print("Legacy read/write compatibility passed; original row counts:", check_database(args.database))
