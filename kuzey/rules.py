"""Çalışan ama iş kuralına aykırı olabilecek SQL'i yakalayan basit denetimler.

Kesin hüküm vermez: şüpheli kalıp görürse model sorguyu bir kez daha gözden geçirir. Bu yüzden
yanlış alarmın bedeli fazladan bir model çağrısıdır, yanlış cevap değildir.
"""
import re


def rule_warnings(sql: str) -> list[str]:
    s = " ".join(sql.lower().split())
    has = lambda pattern: re.search(pattern, s) is not None
    revenue = has(r"\bunit_price\b") and has(r"\bdiscount_amount\b")
    warnings = []
    if revenue and has(r"is_deleted\s*=\s*0"):
        warnings.append("Ciro hesabında is_deleted = 0 filtresi var. Silinmiş müşterilerin geçmiş siparişleri ciroya "
                        "dahildir; filtre yalnızca müşteri sayarken kullanılır.")
    if has(r"count\s*\(\s*(distinct\s+)?(\w+\.)?customer_id\s*\)") and not has(r"\bis_deleted\b"):
        warnings.append("Müşteri sayılıyor ama is_deleted = 0 koşulu yok. customers ile birleştirip silinmişleri çıkar.")
    if has(r"\bsum\s*\([^)]*shipping_fee") and has(r"\border_items\b"):
        warnings.append("shipping_fee siparişe aittir; order_items ile birleşince satır başına tekrarlanır. "
                        "Kargoyu orders üzerinden ayrı bir alt sorguda topla.")
    if has(r"\bleft (outer )?join orders\b") and has(r"\border_items\b"):
        warnings.append("orders LEFT JOIN ile bağlanmış. Durum ya da tarih koşulu ON içindeyse iptal edilen siparişlerin "
                        "kalemleri toplamda kalır; INNER JOIN ya da WHERE kullan.")
    if revenue and has(r"\bjoin returns\b"):
        warnings.append("returns doğrudan birleştirilmiş. Bir satırın birden çok iadesi varsa ciro çoğalır; "
                        "iadeleri önce order_item_id bazında topla.")
    if has(r"\border_ts\b") and not has(r"\+0?3(:00| hours?)"):
        warnings.append("order_ts UTC'dir ama '+3 hours' dönüşümü yok.")
    return warnings
