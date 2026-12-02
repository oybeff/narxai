# Ma'lumotlar auditi (EDA)

Avtomatik yozilgan: `python analytics/eda/eda.py`.

| Manba | Qatorlar | Davr | Izoh |
|---|---|---|---|
| NarxStat, haftalik | 132051 | 2021-01-06 .. 2026-11-25 | 30 mahsulot, 14 hudud + respublika, 306 hafta |
| SIAT, oylik | 85477 | 2013-01-01 .. 2026-10-01 | 42 mahsulot, 15 hudud (respublika bilan) |
| CBU, USD kursi | 1308 | 2021-01-01 .. 2026-12-02 | eng katta bo'shliq 7 kun |
| World Bank, oylik | 13 qator | 2013-01 .. 2026-10 | 2026 gacha tugagan: Barley |

## Sifat

- Dublikat: haftalik 0, oylik 0.
- Haftalik qatorda eng katta bo'shliq: 112 kun.
- 50% dan katta haftalik o'zgarish: 179 ta (`suspicious_changes.csv`). O'chirilmagan, belgilangan.
- Haftalik o'rtacha va SIAT oylik narxi: 29384 juftlik, farq medianasi 0.00%, o'rtachasi 0.21%, 95-protsentil 1.25%.
- Ikki manba mustaqil emas bo'lishi mumkin: ikkalasi ham Statistika agentligiga tegishli.

## Model uchun mahsulotlar

Mezon: qamrov >= 98%, bo'shliq <= 21 kun, SIAT bilan farq (95-protsentil) <= 5%.
Mezondan o'tgan: 23 / 30. Tashqi narxi bor: 8.

| Mahsulot | Qamrov | Haftalik std | O'zgarmagan haftalar | Tashqi narx | Keskin o'zgaruvchan |
|---|---|---|---|---|---|
| Guruch | 99.9% | 0.018 | 11% | Rice, Thai 5% | - |
| Birinchi navli bug'doy uni | 100.0% | 0.017 | 26% | Wheat, US HRW | - |
| Qo'y go'shti | 100.0% | 0.008 | 18% | Lamb | - |
| Kungaboqar yog'i, 1 litr | 100.0% | 0.012 | 12% | Sunflower oil | - |
| Olma | 100.0% | 0.028 | 4% | - | - |
| Loviya | 100.0% | 0.012 | 14% | - | - |
| Mosh | 100.0% | 0.009 | 13% | - | - |
| Oliy navli bug'doy uni | 100.0% | 0.017 | 28% | Wheat, US HRW | - |
| Mol go'shti | 100.0% | 0.008 | 7% | Beef | - |
| Tovuq go'shti | 100.0% | 0.011 | 6% | Chicken | - |
| Yangi sog'ilgan sut | 100.0% | 0.013 | 27% | - | - |
| Tuxum, 10 donasi | 100.0% | 0.024 | 4% | - | - |
| Paxta yog'i, 1 litr | 100.0% | 0.015 | 12% | - | - |
| Sariyog' | 100.0% | 0.012 | 32% | - | - |
| Nok | 100.0% | 0.039 | 7% | - | - |
| Karam | 100.0% | 0.057 | 3% | - | ha |
| Bodring | 100.0% | 0.150 | 0% | - | ha |
| Pomidor | 100.0% | 0.125 | 0% | - | ha |
| Sabzi | 100.0% | 0.056 | 3% | - | ha |
| Piyoz | 100.0% | 0.054 | 3% | - | ha |
| Kartoshka | 100.0% | 0.035 | 3% | - | - |
| No'xat | 100.0% | 0.014 | 18% | - | - |
| Shakar | 100.0% | 0.016 | 10% | Sugar, world | - |

## Cheklovlar

- Narxlar hududiy o'rtacha: do'kon darajasidagi xatti-harakat (kelishuv, soxta chegirma) bu ma'lumotda ko'rinmaydi.
- Narxlar haftalik va oylik: kunlik yoki real vaqt ma'lumoti emas.
- Kurs hamma hududda bir xil: kurs ta'siri haqidagi axborot haftalar soni bilan cheklangan.
- World Bank narxlari oylik, jahon birjasi narxi; mahalliy importning haqiqiy narxi emas.
