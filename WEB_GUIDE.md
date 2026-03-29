# Panduan Lengkap Penggunaan Web Atlas Trading Dashboard

Dokumen ini menjelaskan cara menggunakan web Atlas Trading Dashboard secara rinci.

> Catatan penting
> - Panduan ini dibuat dari struktur UI dan template web yang aktif di workspace.
> - Screenshot otomatis langsung dari browser tidak tersedia di environment ini, jadi bagian "gambar" di bawah menggunakan **ilustrasi layout berbasis tampilan aktual komponen** agar tetap lengkap dan akurat secara fungsional.
> - Web aktif di: `http://127.0.0.1:8000`

---

# 1. Gambaran Umum

Atlas adalah dashboard trading MT5 untuk workflow:
- memilih environment `DEMO` / `REAL`
- mengatur operator config
- meninjau runtime summary
- menjalankan bot
- memonitor signal, posisi, dan history
- membaca performance secara ringkas

Navigasi utama di sidebar / header mobile:
- Dashboard
- Strategies
- Indicators
- Trade History
- Performance

---

# 2. Tampilan Utama Dashboard

## Gambar 1 — Dashboard Overview

```text
+--------------------------------------------------------------------------------------+
| ATLAS TRADING DASHBOARD                                                              |
| Environment: DEMO / REAL · XAUUSD · READY xx% · BOT RUNNING/STOPPED · MT5 STATUS    |
| [Emergency Stop]                                                                     |
+--------------------------------------------------------------------------------------+
| Command center                                                                       |
| [Start Bot] [Stop Bot] [Emergency Stop] [Refresh] [Operator Config] [Rescan MT5]    |
+--------------------------------------------------------------------------------------+
| Operator control note                                                                |
| Start Bot = otorisasi session trading aktif untuk environment terpilih               |
+--------------------------------------------------------------------------------------+
| Runtime Config Summary                                                               |
| - Primary strategy      - Symbol / env      - Volume mode      - Guard summary       |
| - Signal / indicator basis                                                          |
| - Active strategy stack                                                             |
| - Execution policy                                                                   |
| - Guard / permission status                                                          |
+--------------------------------------------------------------------------------------+
| Metric cards                                                                         |
| Bot Status | MT5 Status | Readiness | Spread | Floating PnL | DD | Open Pos | Env   |
+--------------------------------------------------------------------------------------+
| Signal Audit Trail                                                                   |
+--------------------------------------------------------------------------------------+
| MT5 Demo Bridge Readiness | Execution Checklist                                      |
+--------------------------------------------------------------------------------------+
```

## Penjelasan bagian dashboard

### A. Header status
Menampilkan:
- environment aktif
- symbol aktif
- readiness score
- bot status
- MT5 status
- tombol **Emergency Stop**

### B. Command center
Tombol utama:
- **Start Bot** → menyalakan bot sesuai environment dan config aktif
- **Stop Bot** → menghentikan sesi bot
- **Emergency Stop** → menghentikan jalur trading baru secara tegas
- **Refresh** → refresh snapshot state
- **Operator Config** → buka panel pengaturan operator
- **Rescan MT5** → scan ulang koneksi/path MT5

### C. Operator control note
Bagian ini menjelaskan aturan penting:
- pilih environment dulu
- Start Bot = otorisasi level sesi
- untuk REAL, bot boleh auto-trading tanpa approval per order setelah start
- tapi tetap harus lolos guard runtime

---

# 3. Runtime Config Summary

## Gambar 2 — Runtime Config Summary

```text
+--------------------------------------------------------------------------------------+
| Runtime Config Summary                                                               |
| Primary Strategy | Symbol / Env | Volume Mode | Guard Summary                        |
+--------------------------------------------------------------------------------------+
| Signal / Indicator Basis                                                             |
| Mandatory indicators                                                                 |
| Optional indicators                                                                  |
| Parameter indikator                                                                  |
+--------------------------------------------------------------------------------------+
| SL / TP Behavior                                                                     |
+--------------------------------------------------------------------------------------+
| Active Strategy Stack                                                                |
| - mode strategy                                                                      |
| - execution order                                                                    |
| - strategy aktif                                                                     |
+--------------------------------------------------------------------------------------+
| Effective Volume | Execution Policy | Single-indicator execution | Guard status      |
+--------------------------------------------------------------------------------------+
```

## Fungsi bagian ini
Ini adalah **source of truth** runtime sebelum bot jalan.

Yang bisa dibaca di sini:
- strategy utama
- symbol
- environment terpilih
- volume efektif
- basis signal / indikator
- parameter penting indikator
- perilaku SL/TP
- active strategy stack
- execution policy
- guard status

## Cara membacanya

### Primary strategy
Menunjukkan strategy utama yang sedang jadi prioritas.

### Symbol / env
Menunjukkan:
- symbol yang dipakai
- selected environment (`DEMO` / `REAL`)
- hint account environment dari MT5
- bot status

### Volume mode
Menunjukkan lot efektif dan mode volume.

### Guard summary
Ringkasan pemeriksaan safety/permission.

### Active strategy stack
Menunjukkan:
- mode strategy (`single`, `enabled stack`, `selected multi-strategy stack`)
- execution order
- strategy yang aktif
- style dan basis signal tiap strategy

### Execution policy
Menunjukkan batas multi-strategy:
- max total open positions
- max positions per strategy
- max positions per symbol
- opposite-direction conflict
- same-direction stacking
- cooldown

### Guard / permission status
Setiap guard ditampilkan dengan status:
- `PASS`
- `BLOCKED`
- `WARN`

Jika ada guard `BLOCKED`, bot bisa tertahan no-trade walaupun setup terlihat ada.

---

# 4. Cara Setup Awal

## Langkah 1 — Buka Operator Config
Klik tombol:
- **Operator Config**

## Gambar 3 — Operator Config (ilustrasi layout)

```text
+--------------------------------------------------------------------------------------+
| Operator Config                                                                      |
+--------------------------------------------------------------------------------------+
| Environment: [DEMO / REAL]                                                           |
| Strategy mode: [Use enabled stack / Selected multi-strategy / Single strategy]       |
| Primary strategy: [dropdown]                                                         |
| Selected strategies (multi mode): [multi-select]                                     |
| Volume (lot): [input]                                                                |
| Indicator mode: [default / single-indicator review only]                             |
+--------------------------------------------------------------------------------------+
| Execution Policy                                                                     |
| Max total open positions                                                             |
| Max positions per strategy                                                           |
| Max positions per symbol                                                             |
| Opposite-direction conflict                                                          |
| Same-direction stacking                                                              |
| Cooldown seconds                                                                     |
+--------------------------------------------------------------------------------------+
| Save / Apply                                                                         |
+--------------------------------------------------------------------------------------+
```

## Langkah 2 — Pilih environment
Pilihan utama:
- **DEMO** → untuk pengujian / supervised demo
- **REAL** → untuk akun real, auto-trading sesudah Start Bot tanpa approval per-order

## Langkah 3 — Pilih strategy mode
Pilihan:
- **Use enabled stack** → pakai stack strategy yang aktif secara default
- **Selected multi-strategy stack** → pilih beberapa strategy manual
- **Single strategy only** → hanya satu strategy aktif

## Langkah 4 — Pilih strategy
Kalau mode multi-strategy:
- pilih beberapa strategy sekaligus

Contoh aman:
- BREAKOUT_RETEST_ADX
- VWAP_PULLBACK_TREND

## Langkah 5 — Atur volume
Masukkan volume/lot yang diinginkan.

Catatan:
- sebaiknya mulai dari lot kecil
- volume tetap dibatasi broker rules dan guard backend

## Langkah 6 — Atur execution policy
Untuk awal, saran aman:
- max total open positions = 2
- max positions per strategy = 1
- max positions per symbol = 1
- opposite-direction conflict = block
- same-direction stacking = false
- cooldown seconds = 300

## Langkah 7 — Save
Setelah save, cek kembali **Runtime Config Summary**.

---

# 5. Cara Menjalankan Bot

## Demo flow
1. pastikan environment = `DEMO`
2. cek strategy, volume, dan guard di Runtime Summary
3. klik **Start Bot**
4. bot mulai scan dan berjalan sesuai policy

## Real flow
1. pastikan account real benar-benar yang ingin dipakai
2. pilih environment = `REAL`
3. cek runtime summary dengan teliti
4. klik **Start Bot**
5. setelah bot `RUNNING`, auto-trading boleh berjalan tanpa approval per order

## Gambar 4 — Start Bot Flow

```text
[Operator Config selesai]
        ↓
[Review Runtime Config Summary]
        ↓
[Klik Start Bot]
        ↓
[Bot status -> ARMED / RUNNING]
        ↓
[Signal scan -> validation -> execution jika lolos guard]
```

## Kapan pakai Stop Bot
Gunakan **Stop Bot** kalau:
- ingin menghentikan sesi trading normal
- ingin berhenti menerima order baru
- ingin ganti config dengan aman

## Kapan pakai Emergency Stop
Gunakan **Emergency Stop** kalau:
- ada kondisi anomali
- ingin hentikan jalur trading secepat mungkin
- ada kekhawatiran config/runtime tidak sehat

---

# 6. Cara Membaca Signal Audit Trail

## Gambar 5 — Signal Audit Trail

```text
+--------------------------------------------------------------------------------------+
| Signal Audit Trail                                                                   |
| [event] [strategy] [direction] [time]                                                |
| note                                                                                |
+--------------------------------------------------------------------------------------+
```

## Fungsi
Bagian ini menunjukkan jejak lifecycle signal, misalnya:
- scan
- preview
- approve/reject
- execute
- expire
- policy_blocked

## Cara membaca
Perhatikan:
- strategy code
- arah signal
- waktu
- note/alasan

Kalau banyak event `policy_blocked`, artinya filter bekerja dan banyak setup ditahan.

---

# 7. Cara Membaca MT5 Demo Bridge Readiness

## Gambar 6 — MT5 Demo Bridge Readiness

```text
+--------------------------------------------------------------------------------------+
| MT5 Demo Bridge Readiness                                                            |
| Bridge summary                                                                       |
| - terminal path                                                                      |
| - selected by                                                                        |
| - requested symbol                                                                   |
| - package runtime                                                                    |
| - initialize mode                                                                    |
| - login state hint                                                                   |
| - last runtime sync                                                                  |
| - last error                                                                         |
| [Validate Path] [Rescan]                                                             |
+--------------------------------------------------------------------------------------+
| Discovered candidates                                                                |
| daftar terminal64.exe                                                                |
+--------------------------------------------------------------------------------------+
```

## Fungsi
Untuk memastikan koneksi/path MT5 benar-benar terbaca.

## Tombol penting
- **Validate Path** → validasi path MT5 yang dipakai
- **Rescan** → scan ulang kandidat terminal

## Kalau ada error
Contoh error broker/session tetap bisa muncul di sini dan harus dicek dulu sebelum berharap bot execute.

---

# 8. Halaman Strategies

## Gambar 7 — Strategies Page

```text
+--------------------------------------------------------------------------------------+
| Strategies                                                                           |
| Active Strategies | Scalping Setups | Non-Scalping | With Live Trade Data            |
+--------------------------------------------------------------------------------------+
| Strategy Card                                                                        |
| - name, code, timeframe, RR profile, WR                                              |
| - mandatory indicators                                                               |
| - optional indicators                                                                |
| - risk note                                                                          |
| - entry checklist                                                                    |
| - toggle ON/OFF                                                                      |
+--------------------------------------------------------------------------------------+
```

## Fungsi
Halaman ini untuk melihat struktur strategy secara jelas:
- strategy mana yang aktif
- style strategy
- indikator wajib vs opsional
- risk note
- checklist entry

## Cara pakai
Gunakan halaman ini untuk:
- memahami karakter strategy
- memutuskan mana yang layak masuk multi-strategy stack
- melihat mana yang terlalu agresif untuk kondisi sekarang

---

# 9. Halaman Indicators

## Gambar 8 — Indicators Page

```text
+--------------------------------------------------------------------------------------+
| Indicators                                                                           |
| Indicator Library | Enabled Indicators | With Live Trade Data | Aggregate Coverage   |
+--------------------------------------------------------------------------------------+
| Indicator Card                                                                       |
| - name, role, classification                                                         |
| - parameters                                                                         |
| - linked strategies                                                                  |
| - top strategy                                                                       |
| - toggle ON/OFF                                                                      |
+--------------------------------------------------------------------------------------+
```

## Fungsi
Untuk melihat library indikator dan hubungannya dengan strategy.

## Cara pakai
Gunakan halaman ini untuk:
- memahami indikator apa yang jadi core
- melihat indikator mana yang hanya helper
- audit keterkaitan indikator ke strategy aktif

Catatan:
- single-indicator execution masih belum dibuka untuk broker execution live
- saat ini lebih aman dipakai sebagai review/simulation path jika tersedia di config

---

# 10. Halaman Trade History

## Gambar 9 — Trade History

```text
+--------------------------------------------------------------------------------------+
| Trade History                                                                        |
| [Filter] [Export CSV]                                                                |
+--------------------------------------------------------------------------------------+
| Broker-side MT5 Closed Deals / Orders Sync                                           |
| - strategy                                                                           |
| - symbol / side / lot                                                                |
| - result                                                                             |
| - entry / exit                                                                       |
| - pnl                                                                                |
| - position / deal / order id                                                         |
+--------------------------------------------------------------------------------------+
| Local app journal                                                                    |
| - sample/local journal terpisah dari broker history                                  |
+--------------------------------------------------------------------------------------+
```

## Fungsi
Halaman ini memisahkan dua sumber data:

### A. Broker-side MT5 history
Ini yang paling penting untuk audit hasil nyata.

### B. Local app journal
Ini hanya journal lokal/sample, jangan disamakan dengan closed deals broker.

## Cara pakai
Kalau ingin audit hasil trading beneran:
- fokus dulu ke bagian **Broker-side MT5**
- lihat result, pnl, closed at, position/deal/order linkage

---

# 11. Halaman Performance

## Gambar 10 — Performance

```text
+--------------------------------------------------------------------------------------+
| Performance                                                                          |
| Closed Trades | Win/Loss/BE | Profit Factor | Average RR | Total PnL | Max DD       |
+--------------------------------------------------------------------------------------+
| Data notes                                                                           |
+--------------------------------------------------------------------------------------+
| Strategy Performance Cards                                                           |
| - realized WR                                                                        |
| - RR                                                                                |
| - signal eval status                                                                 |
+--------------------------------------------------------------------------------------+
```

## Fungsi
Untuk membaca performa global dan per strategy.

## Yang penting dibaca
- closed trades
- win rate
- profit factor
- average RR
- expectancy R
- max drawdown

## Catatan
Performance ini tetap tergantung kualitas data lokal dan MT5 sync.
Jangan pakai satu snapshot untuk bikin kesimpulan terlalu besar.

---

# 12. Cara Baca Status Signal: ready / guarded / waiting

## `ready`
Artinya signal lolos gating utama dan bisa dipertimbangkan untuk eksekusi.

## `guarded`
Artinya ada masalah atau guard aktif, misalnya:
- session filter
- spread guard
- RR floor
- confidence di bawah threshold
- market regime tidak cocok
- news event guard aktif

## `waiting`
Artinya setup belum matang atau masih menunggu kondisi lengkap.

---

# 13. Penjelasan Filter dan Guard Penting

## A. Session filter
Memblok setup di sesi market yang kualitasnya cenderung jelek.

## B. Confidence scoring
Skor 0–100 untuk kualitas setup.
Skor rendah = no-trade bias lebih kuat.

## C. Multi-factor validation
Signal harus lolos beberapa faktor, bukan hanya satu trigger tipis.

## D. Hard RR floor
Kalau RR di bawah batas minimum strategy, trade ditolak.

## E. Market regime filter
Membedakan kondisi trend vs sideways/chop.

## F. News/high-impact event guard
Memblok trading dekat event berisiko tinggi berdasarkan event list manual/configurable.

---

# 14. SOP Singkat Penggunaan Harian

## SOP Demo Moderat
1. buka web `http://127.0.0.1:8000`
2. cek MT5 status dan readiness
3. buka Operator Config
4. pilih `DEMO`
5. pilih `Selected multi-strategy stack`
6. aktifkan:
   - BREAKOUT_RETEST_ADX
   - VWAP_PULLBACK_TREND
7. atur policy:
   - max total open positions = 2
   - max positions per strategy = 1
   - max positions per symbol = 1
   - opposite conflict = block
   - same-direction stacking = false
   - cooldown = 300
8. save
9. review Runtime Config Summary
10. pastikan guard tidak ada yang fatal
11. klik **Start Bot**
12. monitor Signal Audit Trail dan Trade History
13. kalau kondisi market jelek / aneh, klik **Stop Bot** atau **Emergency Stop**

---

# 15. Troubleshooting

## Web tidak terbuka
- pastikan server jalan di `127.0.0.1:8000`
- cek apakah app merespons 200
- kalau perlu restart uvicorn

## Signal banyak tapi tidak ada trade
Kemungkinan karena:
- status signal `guarded`
- spread guard aktif
- session filter aktif
- regime filter menahan setup
- news guard aktif
- RR di bawah floor
- confidence score kurang

## Semua signal jadi guarded
Ini bisa berarti:
- market memang jelek
- event risk dekat
- spread terlalu lebar
- policy terlalu ketat

Jangan langsung anggap bug. Bisa jadi filter bekerja sesuai desain.

## Start Bot tapi tidak eksekusi
Cek:
- MT5 handshake
- environment selected
- `ATLAS_ENABLE_MT5_ORDERS`
- spread guard
- runtime summary
- guard status

## Real mode tidak entry
Cek:
- environment benar-benar `REAL`
- Start Bot sudah dilakukan
- guard broker/runtime lolos
- event/news guard tidak sedang block
- spread masih sehat

---

# 16. Kesimpulan

Urutan penggunaan yang paling waras:
1. cek status dashboard
2. buka Operator Config
3. set environment + strategy + volume + execution policy
4. review Runtime Config Summary
5. start bot
6. monitor Signal Audit Trail + Trade History + Performance
7. stop jika kondisi tidak sehat

Atlas dirancang agar:
- trade quality lebih penting dari jumlah trade
- no-trade adalah keputusan valid
- guard yang sering menahan entry bukan musuh, tapi pelindung dari setup jelek
