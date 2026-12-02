# PriceGuard ma'lumot to'plami

Qayta qurish: `python scripts/build_dataset.py` (avval `python -m backend.app.ingest`,
kunlik kurs uchun `python scripts/collect_fx_daily.py`).

Faqat modellarni ko'rsatishga yetadigan **8 tovar**: yog', un, shakar, guruch, mol go'shti, tovuq, tuxum, kartoshka.

**Qatlamlar aralashtirilmaydi.** A haqiqiy (`is_demo=0`), B sintetik (`is_demo=1`).
Haftalik, oylik, kunlik va bir kunlik qatorlar alohida fayllarda.

| Fayl | Nima | Manba |
|---|---|---|
| `A_weekly_real.csv` | haftalik narx, 14 hudud + respublika, 2023-01..2026-11 | NarxStat |
| `A_monthly_real.csv` | oylik narx, 2019-01..2026-10 | SIAT |
| `A_stores_real.csv` | do'kon narxlari, bitta kun (2026-12-02) | korzinka.uz |
| `B_merchant_daily_synthetic.csv.gz` | sintetik kunlik do'kon paneli, 120 kun, 5 do'kon | simulyatsiya, seed 20261202 |
| `B_events_synthetic.csv` | ichiga joylangan hodisalar (ground truth) | simulyatsiya |

## Ustunlar

| Ustun | Ma'nosi |
|---|---|
| `date`, `region` | kuzatuv sanasi, hudud |
| `category`, `canonical_product_id`, `product_name` | toifa, mahsulot kodi, nomi |
| `merchant_id` | do'kon; hudud o'rtachasida bo'sh |
| `current_price`, `old_price` | narx va chizilgan narx, so'm |
| `min_price_30d` | **sanadan oldingi** 30 kundagi eng past narx; 30 kunlik tarix bo'lmasa bo'sh |
| `price_lag` | oldingi kuzatuvdagi narx |
| `price_type`, `frequency` | `aggregate` / `sku_regular` / `sku_promo`; `weekly` / `monthly` / `daily` / `snapshot` |
| `unit`, `pack_qty` | birlik va o'ram hajmi |
| `usd_uzs`, `usd_source` | kurs va u kunlikmi yoki oylikmi |
| `external_price_idx` | World Bank narxi, 2022-01 = 100, **oldingi oy** qiymati; mos tovar bo'lmasa bo'sh |
| `basket_qty`, `basket_weight` | rasmiy savat miqdori va 2022-01 narxidagi xarajat ulushi |
| `source_id`, `source_url`, `is_demo` | manba va sintetik belgisi |
| `label`, `event_id`, `promo_start_date` | faqat B: joylangan holat |

## B qatlamidagi holatlar

| `label` | Nima simulyatsiya qilingan | Detektor uchun |
|---|---|---|
| `honest_promo` | chizilgan narx = oldingi 30 kunlik minimum | signal bermasligi kerak |
| `fake_discount` | aksiyadan oldin narx ko'tarilgan | signal |
| `never_charged_old_price` | chizilgan narx hech qachon bo'lmagan | signal |
| `sync_hike` | 4–6 do'kon 2 kun ichida birga ko'targan | signal |
| `common_cost_rise` | deyarli hamma do'kon 2 hafta ichida ko'targan | qiyin salbiy misol |
| `single_jump` | bitta do'kon sakragan | qiyin salbiy misol |
| `normal` | hech narsa | |

## Cheklovlar

- B qatlami haqiqiy sotuvchilar haqida **hech narsa isbotlamaydi**. Faqat narx darajasi haqiqiy
  haftalik o'rtachaga bog'langan; do'konlar, aksiyalar va hodisalar o'ylab chiqilgan.
- Unda olingan precision va recall detektorning sinov muhitidagi sifati, bozordagi emas.
- Sintetik narxlarda `usd_uzs` va tashqi indeks ta'siri faqat haftalik o'rtacha orqali kiradi.
- 8 tovar rasmiy savatning bir qismi: `basket_weight` to'liq savatdagi ulush, yig'indisi 1 emas. To'liq indeks uchun `ml/index.py` ishlatiladi.
- Elektronika yig'ilmagan.
