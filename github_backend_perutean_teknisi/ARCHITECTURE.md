# Arsitektur Backend Sistem Pembagian Tugas & Perutean Teknisi

Dokumen ini menjelaskan langkah-langkah rancangan teknis sisi **Backend** (`FastAPI` + `routing_engine.py`) yang dipisahkan dari lapisan antarmuka pengguna (*Frontend*). Pemisahan ini memungkinkan integrasi bersih melalui kontrak REST API JSON tanpa mengekspos antarmuka internal mitra ataupun data pelanggan produksi pada repositori publik.

---

## 1. Prinsip Pemisahan Modul (Frontend vs Backend)

| Lapisan | Tanggung Jawab | Status pada Repositori Ini |
| :--- | :--- | :--- |
| **Backend (`main.py`, `routing_engine.py`)** | Validasi input, normalisasi koordinat, komputasi jarak Haversine, pembagian kuota teknisi, optimasi urutan kunjungan, generator tautan Maps & pesan WA, serta ekspor CSV/JSON | **Tersedia penuh (fokus kontribusi repositori)** |
| **Frontend (Portal Internal Mitra)** | Formulir UI koorlap, pemilih titik di peta interaktif, panel pratinjau WhatsApp, dan manajemen sesi operasional | **Terpisah di lingkungan internal (tidak dipublikasikan)** |
| **Data Produksi** | Daftar alamat pelanggan dan kode ODP operasional lapangan | **Diganti dengan `sample_tickets_dummy.csv` (12 titik simulasi)** |

---

## 2. Langkah-Langkah Arsitektur Pemrosesan Backend

### Langkah 1 — *API Gateway, Validasi Input, & State Layanan* (`main.py`)
1. Aplikasi diinisialisasi memakai `FastAPI` dengan `CORSMiddleware` agar dapat menerima request HTTP dari klien frontend internal yang berjalan pada origin berbeda.
2. Setiap request berbadan JSON divalidasi oleh model `Pydantic`:
   - `AddTicketRequest`: memastikan koordinat bertipe `float`.
   - `BulkTicketsRequest`: menerima string teks multi-baris dari hasil salin-tempel.
   - `RouteRequest`: membatasi jumlah teknisi aktif `1 <= k <= 10` serta koordinat depot STO.
3. Saat startup, `STATE["df"]` memuat `sample_tickets_dummy.csv` sehingga endpoint langsung siap diuji melalui `/docs`.

### Langkah 2 — *Ingesti & Normalisasi Data Geografis* (`routing_engine.py`)
1. **`load_tickets_dataframe`**: Mendeteksi otomatis variasi header kolom umum (`latitude`/`lat`, `longitude`/`lon`/`lng`, `id_tiket`/`wo`, `titik_distribusi`/`odp`, `alamat`/`address`) baik dari file `.csv` maupun `.xlsx`.
2. **`append_ticket` & `parse_bulk_lines`**: Memvalidasi rentang koordinat geografis valid (`-90..90` dan `-180..180`), serta mendukung pemisah koma (`,`), titik koma (`;`), maupun tab (`\t`).
3. **`_normalize_df`**: Menghilangkan baris berkoordinat tidak valid, menata ulang indeks `no_tiket`, serta langsung menghitung `jarak_depot_km` dari kantor STO.

### Langkah 3 — *Komputasi Matriks Jarak Haversine* (`haversine_matrix`)
Untuk `N` titik lokasi pelanggan dan `1` titik kantor STO (indeks `0`), backend membentuk matriks simetris berukuran `(N + 1) x (N + 1)` menggunakan rumus Haversine tervektorisasi di atas `NumPy`:
- Memperhitungkan kelengkungan bumi (`R = 6.371 km`) sehingga hasil jarak lebih akurat dibandingkan jarak Euclidean koordinat mentah.
- Matriks dihitung sekali per eksekusi `POST /api/route`, lalu dipakai ulang oleh seluruh tahap penyusunan urutan dan evaluasi rute.

### Langkah 4 — *Pembagian Beban Kerja Teknisi Berbasis Kuota Seimbang* (`_init_balanced_clusters`)
1. Jumlah target tugas tiap teknisi dihitung terlebih dahulu sebagai `floor_q = N // K` dan `ceil_q = ceil(N / K)`.
2. Titik koordinat pelanggan dikelompokkan memakai `KMeansConstrained` dengan batas ketat `[floor_q, ceil_q]` agar:
   - Setiap teknisi menangani area geografis yang saling berdekatan.
   - Selisih jumlah order antarteknisi maksimal hanya `1` tiket.

### Langkah 5 — *Pembentukan Rute Awal & Penyeimbangan Jarak Antarteknisi* (`solve_tsp_2opt`, `_balance_and_optimize_routes`)
1. Setiap klaster teknisi disusun urutan kunjungannya berangkat dari STO (`0`) hingga kembali ke STO menggunakan heuristik *Nearest Neighbor* dan disempurnakan dengan pertukaran sisi *2-Opt* (`two_opt`) untuk menghilangkan jalur yang bersilangan.
2. Pada level armada, mesin optimasi melakukan evaluasi pertukaran (*swap*) dan pemindahan (*relocate*) antar titik tetangga terdekat (`nn_k = 6`) terhadap fungsi objektif:
   - `F = sum(jarak_rute) + lambda * max(jarak_rute)`
   - Tujuannya menyeimbangkan tidak hanya total jarak keseluruhan, melainkan juga menekan rute terpanjang agar beban jarak tiap teknisi lebih merata.

### Langkah 6 — *Serialisasi Output & Integrasi Klien* (`optimize_koorlap_routes`, `/api/export/*`)
Hasil akhir dikembalikan sebagai struktur JSON konsisten berisi:
- `config`: informasi jumlah tiket, jumlah teknisi `k`, koordinat depot STO, dan label kuota (`quota_label`).
- `summary`: metrik armada (`total_km`, `max_km`, `min_km`, `avg_km`, `runtime_s`).
- `routes`: daftar objek rute per teknisi mencakup `tech_id`, `tech_name`, `distance_km`, `ticket_count`, `wa_message` (format pesan penugasan WhatsApp siap salin), dan `stops` (tiap titik memuat `seq`, `id_tiket`, `titik_distribusi`, `alamat`, `latitude`, `longitude`, `jarak_depot_km`, serta `maps_url`).
- Endpoint tambahan `GET /api/export/csv` dan `GET /api/export/json` memungkinkan integrasi langsung ke sistem pelaporan Excel atau aplikasi eksternal lainnya.
