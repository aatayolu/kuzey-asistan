# Değerlendirme raporu

## Nasıl ölçtüm

Test seti 36 sorudur: verilen 7 soru ve benim eklediğim 29 soru (18 SQL, 11 davranış). `eval/build_gold.py` içinde tanımlıdır.

- **Beklenen cevap sayı değil, SQL'dir.** Aynı set, başka bir veritabanında da çalışır.
- **İki veritabanı kullanılır.** İkincisi (`eval/make_variant_db.py`) aynı şemada sentetiktir ve geliştirme verisinde olmayan durumlar içerir: bir satıra birden çok iade, üç seviyeli kategori, Türkiye saatiyle 2026'ya düşen siparişler, başka şehir yazımları, açıklamada e-posta. Amaç gizli test koşulunu taklit etmek.
- **Karşılaştırma sonuç satırları üzerindendir**, SQL metni üzerinden değil. Fazladan sütun kabul edilir ve raporda not düşülür.
- **Gold'un kendisi de test edilir.** V1–V6, verilen cevaplarla birebir tutuyor. Riskli olanları (net ciro, aylık ciro, iade oranı, müşteri ve şehir sayıları) `tests/test_gold_independent.py` SQL kullanmadan yeniden hesaplıyor.
- **Sızıntı kontrolü vardır.** Prompt'taki örnek sorular test setinde bulunmaz.

## Verideki tuzaklar ve etkileri

Kurala uyulmazsa sonucun ne kadar kaydığını ölçtüm. Test soruları bu tabloya göre seçildi.

| Tuzak | Yanlış | Doğru | Veri | Test |
|---|---|---|---|---|
| Mart cirosu UTC'ye göre | 651.505,76 | 612.534,41 | geliştirme | V6, T6, T18 |
| İptaller ciroya dahil | 8.253.922,71 | 7.658.155,47 | geliştirme | V3 |
| `city = 'İstanbul'` | 68 müşteri | 146 müşteri | geliştirme | T3, T4 |
| Silinmiş müşteriler sayılıyor | 450 | 420 | geliştirme | T2, T14 |
| `LIKE '%çaydanlık%'` | 0 ürün | 3 ürün | geliştirme | T8 |
| Kargo ücreti kalemlerle birleşince | 71.031,50 | 55.895,40 | geliştirme | T12 |
| Elektronik, alt kategorisiz | 0 ürün | 40 ürün | geliştirme | V5, T15 |
| İadeler doğrudan birleşince ciro | 64.135.749,06 | 61.482.696,58 | ikinci | T5, T9 |

Son satır, ikinci veritabanının neden gerekli olduğunu gösteriyor: geliştirme verisinde her satırın en çok bir iadesi olduğu için bu hata orada **görünmez**.

Ad bazında gruplama da benzer bir tuzaktır: 450 müşteride 109 ad birden fazla kişiye ait. `customer_id` yerine adla gruplanırsa en çok harcayan müşteri yanlış çıkar (T11).

## Güvenlik katmanı

Modelden bağımsız test edilir (`tests/test_database.py`): 16 yazma ve yönetim komutu, 2 boş girdi, 11 e-posta okuma yolu, sonsuz ve çok yavaş sorgu, dev değer, satır sınırı. Yazma denemelerinden sonra dosyanın özeti (SHA-256) değişmiyor.

Bu testler geliştirme sırasında gerçek bir hata yakaladı. İlk sürümdeki tablo izin listesi, özyinelemeli CTE adlarını da "bilinmeyen tablo" sayıp reddediyordu; bütün alt kategorili sorular bozulacaktı. Liste, sistem tablolarını kapatacak şekilde değiştirildi.

## Model doğruluğu

> **HENÜZ ÖLÇÜLMEDİ.** Aşağıdaki komut çalıştırılınca sonuçlar `docs/eval_sonuclari.md` dosyasına yazılır; bu bölüm o sonuçlara göre doldurulmalıdır.

```bash
python eval/make_variant_db.py variant.db
python eval/run_eval.py --db ecommerce_dev.db --db variant.db
```

## Başarısız örneklerin analizi

> Ölçümden sonra doldurulacak.

## Ölçümün sınırları

- 36 soru küçük bir settir; tek bir soru yaklaşık 3 puan eder.
- Test setini ve prompt'u aynı kişi yazdı. Varsayılan yorumlarım (ör. "en çok satan" = adet) testte de doğru sayılıyor.
- Belirsizlik testleri varsayımın yazıldığını denetler, varsayımın iyi olduğunu denetlemez.
- Özet cümlesinin kalitesi otomatik ölçülmüyor; yalnızca sayıları denetleniyor.

## Sonraki adımlar

1. Gerçek kullanıcı sorularından, başka birinin etiketlediği bir test seti oluşturmak.
2. Mantık hatalarını yakalamak için zor sorularda SQL'i iki kez bağımsız üretip sonuçları karşılaştırmak; uyuşmazsa kullanıcıyı uyarmak.
3. Ciro ve net ciro gibi ölçüleri görünüm (view) olarak tanımlamak; kural, modelin hatırlamasına bağlı kalmasın.
4. Aynı sette daha küçük bir modeli ölçüp doğruluk/maliyet dengesine bakmak.
