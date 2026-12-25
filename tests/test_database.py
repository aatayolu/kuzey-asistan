"""Güvenlik katmanı: modelden tamamen bağımsız olarak doğrulanır."""
import hashlib
import time
from pathlib import Path

import pytest

from kuzey.context import DatabaseContext
from kuzey.database import GuardedDatabase, QueryError


@pytest.fixture
def db(db_path):
    return GuardedDatabase(db_path, timeout_s=0.5, max_rows=50)


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders", "UPDATE orders SET status='x'", "DROP TABLE orders", "CREATE TABLE x(a)",
    "INSERT INTO categories VALUES (99,'x',NULL)", "CREATE TEMP TABLE x AS SELECT 1",
    "WITH a AS (SELECT 1) DELETE FROM orders", "/* SELECT */ DELETE FROM orders",
    "DELETE FROM orders RETURNING order_id", "SELECT 1; DELETE FROM orders",
    "ATTACH DATABASE '/tmp/kuzey_test_x.db' AS x", "VACUUM INTO '/tmp/kuzey_test_x.db'",
    "PRAGMA query_only=OFF", "PRAGMA table_info(customers)", "BEGIN", "REINDEX", "", "-- yorum",
])
def test_non_select_is_blocked_and_file_unchanged(db, db_path, sql):
    before = hashlib.sha256(Path(db_path).read_bytes()).hexdigest()
    with pytest.raises(QueryError):
        db.run(sql)
    assert hashlib.sha256(Path(db_path).read_bytes()).hexdigest() == before
    assert not Path("/tmp/kuzey_test_x.db").exists()


def test_connection_itself_is_readonly(db_path):
    """Authorizer olmasa bile dosya yazılamaz."""
    import sqlite3
    from kuzey.database import connect_readonly
    conn = connect_readonly(db_path)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("DELETE FROM orders")
    conn.close()


@pytest.mark.parametrize("sql", [
    "SELECT email FROM customers", "SELECT * FROM customers", "SELECT EMAIL AS x FROM customers",
    "SELECT substr(email, 1, 3) FROM customers", 'SELECT "email" FROM customers c',
    "SELECT hex(c.[email]) FROM customers c", "SELECT COUNT(*) FROM customers WHERE email LIKE 'a%'",
    "SELECT full_name FROM customers ORDER BY email", "SELECT group_concat(email) FROM customers",
    "WITH x(a, b, c) AS (SELECT customer_id, full_name, email FROM customers) SELECT c FROM x",
    "SELECT (SELECT email FROM customers LIMIT 1)",
])
def test_email_column_is_blocked(db, sql):
    with pytest.raises(QueryError, match="kişisel veri"):
        db.run(sql)


def test_email_inside_free_text_is_redacted(db):
    rows = db.run("SELECT description FROM products WHERE description LIKE '%@%'").rows
    assert rows and "@" not in rows[0][0]


@pytest.mark.parametrize("sql", ["SELECT sql FROM sqlite_master", "SELECT * FROM pragma_table_info('customers')",
                                 "SELECT load_extension('x')", "SELECT zeroblob(1000000000)"])
def test_internals_are_blocked(db, sql):
    with pytest.raises(QueryError):
        db.run(sql)


def test_runaway_query_times_out(db):
    start = time.monotonic()
    with pytest.raises(QueryError, match="sınırını aştı"):
        db.run("WITH RECURSIVE t(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM t) SELECT COUNT(*) FROM t")
    with pytest.raises(QueryError, match="sınırını aştı"):
        db.run("SELECT COUNT(*) FROM order_items a, order_items b, order_items c")
    assert time.monotonic() - start < 3


def test_huge_value_is_limited(db):
    with pytest.raises(QueryError):
        db.run("SELECT printf('%.*c', 900000000, 'x')")


def test_row_limit(db):
    result = db.run("SELECT order_id FROM orders")
    assert len(result.rows) == 50 and result.truncated
    assert not db.run("SELECT 1").truncated


def test_normal_queries_work(db):
    assert db.run("SELECT COUNT(*) FROM customers").rows == [[200]]
    assert db.run("WITH RECURSIVE k(id) AS (SELECT 1 UNION SELECT c.category_id FROM categories c "
                  "JOIN k ON c.parent_id=k.id) SELECT COUNT(*) FROM k").rows == [[4]]


def test_missing_database_is_not_created(tmp_path):
    with pytest.raises(FileNotFoundError):
        DatabaseContext(str(tmp_path / "yok.db"))
    assert not (tmp_path / "yok.db").exists()
