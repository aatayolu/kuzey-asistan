"""Salt okunur, sınırlandırılmış SQLite erişimi. Prompt'tan bağımsız güvenlik katmanı burasıdır.

Katmanlar:
1. Bağlantı `mode=ro` ile açılır: SQLite dosyaya yazamaz (dosya yoksa oluşturmaz da).
2. Authorizer (işlem türünde izin listesi): yalnızca SELECT ve okuma. INSERT, DELETE, DROP,
   ATTACH, PRAGMA... SQL *derlenirken* reddedilir. Metin araması değil, SQLite'ın kendi
   ayrıştırıcısı karar verdiği için yorum satırı, alias ya da CTE ile atlatılamaz.
3. customers.email sütunu aynı yerde kapatılır; substr(email), SELECT * veya WHERE dahil.
4. Süre, satır ve değer boyutu sınırları.
"""
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from . import config
from .text import redact_emails

BLOCKED_COLUMNS = {("customers", "email")}
INTERNAL_PREFIXES = ("sqlite_", "pragma_", "dbstat")
BLOCKED_FUNCTIONS = {"load_extension", "randomblob", "zeroblob", "readfile", "writefile"}


class QueryError(Exception):
    """Modele geri bildirilebilecek sorgu hatası."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool


def connect_readonly(path: str) -> sqlite3.Connection:
    db = Path(path)
    if not db.is_file():
        raise FileNotFoundError(f"Veritabanı bulunamadı: {path}")
    return sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)


class GuardedDatabase:
    def __init__(self, path: str, timeout_s: float = config.QUERY_TIMEOUT_S, max_rows: int = config.MAX_ROWS):
        self.path = path
        self.timeout_s = timeout_s
        self.max_rows = max_rows

    def run(self, sql: str) -> QueryResult:
        """Sorguyu her seferinde yeni bir bağlantıda çalıştırır (toplu modda thread güvenli)."""
        denied: list[str] = []
        conn = connect_readonly(self.path)
        try:
            if hasattr(conn, "setlimit"):  # Python 3.11+
                conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
            conn.set_authorizer(self._authorizer(denied))
            deadline = time.monotonic() + self.timeout_s
            conn.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
            cursor = conn.execute(sql)
            if cursor.description is None:
                raise QueryError("Sorgu bir sonuç kümesi döndürmüyor; tek bir SELECT yaz.")
            raw = cursor.fetchmany(self.max_rows + 1)
            columns = [d[0] for d in cursor.description]
        except (sqlite3.Error, sqlite3.Warning, ValueError, OverflowError) as exc:
            if denied:
                raise QueryError("Güvenlik katmanı reddetti: " + "; ".join(dict.fromkeys(denied))) from exc
            if "interrupted" in str(exc):
                raise QueryError(f"Sorgu {self.timeout_s:g} saniye sınırını aştı; daha basit yaz.") from exc
            raise QueryError(str(exc)) from exc
        finally:
            conn.close()
        rows = [[_clean(cell) for cell in row] for row in raw[: self.max_rows]]
        return QueryResult(columns, rows, truncated=len(raw) > self.max_rows)

    def _authorizer(self, denied: list[str]):
        def authorize(action, arg1, arg2, _db, _trigger):
            if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_FUNCTION:
                if (arg2 or "").lower() not in BLOCKED_FUNCTIONS:
                    return sqlite3.SQLITE_OK
                denied.append(f"{arg2} fonksiyonu yasak")
            elif action == sqlite3.SQLITE_READ:
                table, column = (arg1 or "").lower(), (arg2 or "").lower()
                if (table, column) in BLOCKED_COLUMNS:
                    denied.append(f"{table}.{column} kişisel veridir, okunamaz (SELECT * de kullanma)")
                elif table.startswith(INTERNAL_PREFIXES):
                    denied.append(f"{table} sistem tablosudur, okunamaz")
                else:
                    # Özyinelemeli CTE'ler de burada kendi adlarıyla görünür; bu yüzden tablo adına
                    # izin listesi uygulanamaz. CTE'nin okuduğu gerçek sütunlar ayrıca denetlenir.
                    return sqlite3.SQLITE_OK
            else:
                denied.append("yalnızca SELECT çalıştırılabilir")
            return sqlite3.SQLITE_DENY
        return authorize


def _clean(cell):
    """JSON'a uygun, boyutu sınırlı, e-posta içermeyen hücre (serbest metinlerde de e-posta olabilir)."""
    if isinstance(cell, bytes):
        return f"<{len(cell)} bayt ikili veri>"
    if isinstance(cell, str):
        cell = redact_emails(cell)
        if len(cell) > config.MAX_CELL_CHARS:
            cell = cell[: config.MAX_CELL_CHARS] + "…"
    return cell
