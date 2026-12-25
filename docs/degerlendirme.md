# Değerlendirme raporu

## Nasıl ölçtüm

Test seti 51 sorudur: verilen 7 soru ve eklediğim 44 soru (30 SQL, 14 davranış). Bunların 15'i (H ile başlayanlar) sonradan yazılan ayrık settir. Hepsi `eval/build_gold.py` içinde tanımlıdır.

- **Beklenen cevap sayı değil, SQL'dir.** Aynı set, başka bir veritabanında da çalışır.
- **İki veritabanı kullanılır.** İkincisi (`eval/make_variant_db.py`) aynı şemada sentetiktir ve geliştirme verisinde olmayan durumlar içerir: bir satıra birden çok iade, üç seviyeli kategori, Türkiye saatiyle 2026'ya düşen siparişler, başka şehir yazımları, açıklamada e-posta. Amaç gizli test koşulunu taklit etmek.
- **Karşılaştırma sonuç satırları üzerindendir**, SQL metni üzerinden değil. Satır sırası farkı ve fazladan sütun kabul edilir, raporda not düşülür.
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

Model: `gemini-3.5-flash-lite` (ücretsiz katman). Ayrıntılı çıktılar: [tur 1](olcum/tur1.md), [tur 2](olcum/tur2.md), [tur 3](olcum/tur3.md).

| Tur | Ne değişti | Geliştirme verisi | İkinci veritabanı |
|---|---|---|---|
| 1 | İlk sürüm, 36 soru | 36/36 | 34/36 |
| 2 | Eşitlik düzeltmesi + 15 yeni ayrık soru | 50/51 | 48/51 |
| 3 | Aşağıdaki 2–4 numaralı düzeltmeler | 48/51 | 47/51 (tamamı yedek modelle) |

**En dürüst tahmin tur 2'deki ayrık sorulardır: 27/30 (%90).** Bu 15 soru, prompt o halini aldıktan sonra yazıldı ve ilk kez çalıştırıldı. Tur 3 daha yüksek çıksa da bu sorulara bakılarak düzeltme yapıldığı için artık bağımsız bir ölçüm değildir; yalnızca "düzeltmeler başka bir şeyi bozdu mu" sorusuna cevap verir.

<!-- GECIKME -->

## Başarısız örneklerin analizi

Tur 1 ve 2'deki 6 başarısızlık dört ayrı nedene iniyor. Dördü de SQL hatası vermedi; hepsi çalışan ama yanlış ya da eksik cevaplardı.

| # | Sınıf | Soru | Ne oldu | Düzeltme |
|---|---|---|---|---|
| 1 | Sessiz tahmin | T4, T10 (tur 1) | Üçüncülükte İzmir ve Ankara 24'er müşteriyle eşitti; `LIMIT 3` yalnızca Ankara'yı gösterdi. İade nedenlerinde de aynısı oldu. | `LIMIT` yerine `RANK()`; eşit olanların hepsi döner. Gold SQL'ler de böyle değiştirildi. |
| 2 | İş kuralı atlandı | H1 (tur 2) | "Sipariş veren kaç müşteri" sorusu yalnızca `orders` tablosundan sayıldı, silinmiş hesaplar dahil oldu (134, doğrusu 118). Aynı soru geliştirme verisinde doğru cevaplandı. | Kural, bu durumu açıkça söyleyecek şekilde yazıldı. |
| 3 | Tarih inceliği | H12 (tur 2, iki veride) | İade tarihi gün, sipariş zamanı saat içeriyor; farkı doğrudan alınca ortalama yaklaşık yarım gün kısa çıktı (12,84, doğrusu 13,47). | Prompt'a "önce güne indir" notu eklendi. |
| 4 | Sayı denetiminde yanlış alarm | B11 (tur 2) | Özet "01.01.2025" yazınca denetim bunu uydurma sayı sandı ve cevabı atıp kapsam bilgisi olmayan yedek metni kullandı. | Tarihler parçalanarak denetleniyor; yedek metin de veri kapsamını söylüyor. |

**Çıkardığım sonuçlar**

- Hata düzeltme döngüsü ölçümde hiç gerekmedi (testlerle doğrulandı). Asıl risk çalışmayan sorgu değil, çalışan yanlış sorgudur.
- 2 numaralı hata, aynı sorunun bir veride doğru, diğerinde yanlış cevaplanabildiğini gösteriyor. Modelin davranışı çalıştırmalar arasında değişiyor; tek turluk sonuç kesin sayılmamalı.
- Altı hatanın beşi ikinci veritabanında çıktı. Yalnızca verilen veritabanıyla ölçseydim eşitlik ve silinmiş müşteri sorunlarını görmezdim.
- Prompt'a kural eklemek kırılgandır. Silinmiş müşteri kuralı baştan beri yazılıydı ve yine de atlandı. Kalıcı çözüm, aşağıdaki 3. adımdır.

## Ölçümün sınırları

- 51 soru küçük bir settir; tek bir soru yaklaşık 2 puan eder.
- Test setini ve prompt'u aynı kişi yazdı. Varsayılan yorumlarım (ör. "en çok satan" = adet) testte de doğru sayılıyor.
- Satır sırası denetlenmez; yanlış sıralanmış bir liste geçebilir.
- Belirsizlik testleri varsayımın yazıldığını denetler, varsayımın iyi olduğunu denetlemez.
- Özet cümlesinin kalitesi otomatik ölçülmüyor; yalnızca sayıları denetleniyor.

Sonuçları yeniden üretmek için:

```bash
python eval/make_variant_db.py variant.db
python eval/run_eval.py --db ecommerce_dev.db --db variant.db
```

## Sonraki adımlar

1. Gerçek kullanıcı sorularından, başka birinin etiketlediği bir test seti oluşturmak.
2. Mantık hatalarını yakalamak için zor sorularda SQL'i iki kez bağımsız üretip sonuçları karşılaştırmak; uyuşmazsa kullanıcıyı uyarmak.
3. Ciro ve net ciro gibi ölçüleri görünüm (view) olarak tanımlamak; kural, modelin hatırlamasına bağlı kalmasın.
4. Aynı seti daha büyük bir modelle ve her soruyu birkaç kez çalıştırarak ölçmek; tutarlılığı ve doğruluk/maliyet dengesini görmek.
