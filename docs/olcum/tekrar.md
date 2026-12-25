# Ölçüm sonuçları

`eval/run_eval.py` tarafından üretildi. Modeller (sırayla denenir): `gemini-3.5-flash-lite, gemini-3.1-flash-lite`, düşünme: `medium`.

## ecommerce_dev.db

| Seviye | Doğru | Toplam |
|---|---|---|
| zor | 3 | 3 |
| ayrık | 3 | 3 |
| **Toplam** | **6** | **6** |

- Gecikme: medyan 6.0 sn, en yavaş 85.9 sn
- Maliyet (ücretli katman fiyatıyla tahmin): soru başına $0.00290, toplam $0.017
- Yedek modelin devreye girdiği soru: 6
- İş kuralı denetimine takılan: 2, SQL hatası alan: 0, şablon cevaba düşen: 0

| No | Konu | Sonuç | Not | Deneme | Süre (sn) |
|---|---|---|---|---|---|
| T11 | aynı isim | ✓ |  | 1 | 5.4 |
| T12 | satır çoğalması | ✓ |  | 2 | 85.9 |
| T14 | müşteri sayımı | ✓ |  | 1 | 4.9 |
| H1 | müşteri sayımı | ✓ |  | 2 | 4.1 |
| H4 | şehir + silinmiş | ✓ |  | 1 | 6.6 |
| H8 | kategori ağacı | ✓ | satır/sütun düzeni farklı | 1 | 63.2 |

## variant.db

| Seviye | Doğru | Toplam |
|---|---|---|
| zor | 3 | 3 |
| ayrık | 3 | 3 |
| **Toplam** | **6** | **6** |

- Gecikme: medyan 4.5 sn, en yavaş 7.1 sn
- Maliyet (ücretli katman fiyatıyla tahmin): soru başına $0.00241, toplam $0.014
- Yedek modelin devreye girdiği soru: 6
- İş kuralı denetimine takılan: 1, SQL hatası alan: 0, şablon cevaba düşen: 0

| No | Konu | Sonuç | Not | Deneme | Süre (sn) |
|---|---|---|---|---|---|
| T11 | aynı isim | ✓ |  | 1 | 4.6 |
| T12 | satır çoğalması | ✓ |  | 2 | 7.1 |
| T14 | müşteri sayımı | ✓ |  | 1 | 4.4 |
| H1 | müşteri sayımı | ✓ |  | 1 | 6.5 |
| H4 | şehir + silinmiş | ✓ |  | 1 | 4.1 |
| H8 | kategori ağacı | ✓ |  | 1 | 3.9 |

