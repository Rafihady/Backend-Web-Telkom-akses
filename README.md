# Backend API Pembagian Tugas & Perutean Teknisi Lapangan

**Kontributor / Pengembang Modul Backend:** Rafi Hady Alghazy (NIM `2307151` — Program Studi Sistem Telekomunikasi, Universitas Pendidikan Indonesia)  
**Konteks Program:** Program Penguatan Profesional Keahlian (P3Kh) — PT Telkom Akses Bandung (STO Cicadas)

> **Catatan Ruang Lingkup Repositori:**  
> Repositori ini secara khusus memuat **modul Backend REST API dan mesin pemrosesan rute (`routing_engine.py`)** beserta dokumentasi arsitektur dan *dummy dataset* simulasi. Antarmuka web internal (*frontend dashboard*) serta dataset tiket operasional produksi perusahaan **tidak dipublikasikan** pada repositori ini karena pengelolaannya terpisah pada sisi portal internal mitra.

---

## 1. Gambaran Umum Backend

Dalam alur kerja koordinator lapangan (koorlap), daftar order pasang baru dari portal operasional (seperti Insera dan rekap Excel workorder) perlu dibagi secara adil ke sejumlah teknisi aktif berdasarkan kedekatan wilayah dan urutan kunjungan yang efisien.

Modul backend ini bertugas sebagai **layanan REST API independen** berbasis **Python + FastAPI** yang siap dikonsumsi oleh aplikasi frontend internal perusahaan maupun sistem eksternal lain melalui format pertukaran data JSON dan berkas CSV.

### Kemampuan Utama Backend
- **Multi-Mode Input Order:** Menerima input satu per satu (`POST /api/tickets/add`), tempel massal koordinat (`POST /api/tickets/bulk`), maupun unggah file `.csv` / `.xlsx` (`POST /api/tickets/upload`).
- **Normalisasi & Validasi Skema Data:** Memvalidasi rentang koordinat (`-90 <= lat <= 90`, `-180 <= lon <= 180`), mendeteksi variasi nama kolom spreadsheet, dan menghitung jarak garis lurus setiap titik terhadap koordinat kantor STO.
- **Pembagian Kuota Teknisi Seimbang:** Menjaga selisih jumlah tugas antarteknisi tetap seragam (`floor(N/K)` hingga `ceil(N/K)` tiket per teknisi).
- **Optimasi Urutan Rute & Ekspor Siap Kirim:** Menghasilkan daftar urutan kunjungan terstruktur mulai dari titik berangkat STO, tautan navigasi Google Maps tiap titik, teks rekap penugasan siap salin untuk WhatsApp, serta endpoint unduh `.csv` dan `.json`.
- **Dokumentasi OpenAPI Otomatis:** Antarmuka pengujian langsung melalui Swagger UI (`/docs`) dan ReDoc (`/redoc`).

---

## 2. Arsitektur Sistem & Langkah Kerja Backend

```mermaid
flowchart LR
    FE["Frontend / Klien Internal<br/>(Portal Web / Swagger / Curl)"] -->|HTTP JSON / Multipart| API["FastAPI Router<br/>main.py + Pydantic Validation"]
    API -->|Normalisasi & Parse| ENG["Routing Engine<br/>routing_engine.py"]
    ENG -->|1. Hitung Jarak Geografis| HAV["Matriks Jarak Haversine<br/>(STO + Titik Pelanggan)"]
    HAV -->|2. Bagi Kuota Merata| CLUS["KMeansConstrained<br/>(Kuota Seimbang per Teknisi)"]
    CLUS -->|3. Urutkan & Seimbangkan Rute| OPT["Nearest Neighbor + 2-Opt<br/>& Route Balancing"]
    OPT -->|4. Format Output| OUT["Payload Rute + Link Maps<br/>+ Format Pesan WA"]
    OUT -->|JSON / CSV Stream| FE
```

### Langkah-Langkah Alur Pemrosesan di Backend
1. **Tahap Penerimaan & Validasi Request (`main.py`):**  
   Permintaan HTTP masuk diterima FastAPI dan divalidasi skemanya menggunakan `Pydantic` (`AddTicketRequest`, `BulkTicketsRequest`, `RouteRequest`), lengkap dengan konfigurasi *CORS Middleware* agar tim frontend dapat mengakses API lintas origin.
2. **Tahap Normalisasi & Pembersihan Dataset (`_normalize_df`, `load_tickets_dataframe`, `parse_bulk_lines`):**  
   Data koordinat dikonversi menjadi tipe numerik valid, baris yang rusak dibuang secara aman, lalu dihitung kolom `jarak_depot_km` dari titik kantor STO (`DEFAULT_DEPOT = [-6.9140, 107.6550]` atau koordinat dinamis dari request).
3. **Tahap Perhitungan Matriks Jarak Geografis (`haversine_matrix`):**  
   Menggunakan pustaka `NumPy` secara tervektorisasi untuk menghitung jarak permukaan bumi (radius `6.371 km`) antarseluruh titik pelanggan serta dari kantor STO ke tiap pelanggan.
4. **Tahap Pembagian Kuota Beban Kerja (`_init_balanced_clusters`):**  
   Membagi `N` titik tiket ke `K` teknisi aktif dengan batas kapasitas minimal `floor(N / K)` dan maksimal `ceil(N / K)` sehingga tidak ada teknisi yang menerima beban berlebih.
5. **Tahap Penyusunan Urutan Kunjungan & Penyeimbangan Rute (`solve_tsp_2opt`, `_balance_and_optimize_routes`):**  
   Menyusun urutan perjalanan terpendek di dalam klaster masing-masing teknisi (*Nearest Neighbor* + pertukaran sisi *2-Opt*), kemudian menukar/memindahkan titik antarrute berdekatan sambil mengevaluasi fungsi objektif gabungan total jarak dan jarak rute terpanjang agar distribusi jarak tempuh antarteknisi tetap proporsional.
6. **Tahap Pembentukan Respons & Ekspor (`optimize_koorlap_routes`, `/api/export/*`):**  
   Merakit respons JSON terstruktur berisi ringkasan armada (`total_km`, `max_km`, `min_km`, `avg_km`, `runtime_s`), urutan kunjungan tiap teknisi beserta `maps_url`, pesan teks terformat untuk WhatsApp, dan stream file CSV/JSON yang dapat disaring per `tech_id`.

Untuk penjelasan teknis lebih rinci per komponen, lihat [ARCHITECTURE.md](./ARCHITECTURE.md).

---

## 3. Struktur Direktori Repositori

```text
github_backend_perutean_teknisi/
├── main.py                    # Entrypoint FastAPI, skema Pydantic, CORS, dan seluruh endpoint REST API
├── routing_engine.py          # Mesin normalisasi tiket, matriks Haversine, penyeimbang kuota & rute
├── sample_tickets_dummy.csv   # Dataset simulasi 12 titik koordinat dummy Bandung (bukan data pelanggan asli)
├── requirements.txt           # Daftar dependensi Python backend
├── ARCHITECTURE.md            # Penjelasan langkah-langkah arsitektur sistem backend
├── tests/
│   └── test_api.py            # Pengujian otomatis endpoint REST API (unittest + TestClient)
└── README.md
```

---

## 4. Daftar Endpoint REST API

| Method | Endpoint | Fungsi Utama |
| :--- | :--- | :--- |
| `GET` | `/` | Informasi layanan, ruang lingkup modul backend, dan daftar endpoint |
| `GET` | `/health` | Pemeriksaan status kesiapan server & jumlah tiket aktif di memori |
| `GET` | `/api/tickets` | Mengambil ringkasan serta daftar tiket aktif saat ini |
| `POST` | `/api/tickets/add` | Menambah satu tiket secara manual (`id_tiket`, `titik_distribusi`, `alamat`, `latitude`, `longitude`) |
| `POST` | `/api/tickets/bulk` | Menambahkan banyak tiket sekaligus dari teks terpisah koma / titik koma / tab |
| `DELETE` | `/api/tickets/{index_1based}` | Menghapus satu tiket berdasarkan indeks baris (`1-based`) |
| `POST` | `/api/tickets/clear` | Mengosongkan daftar tiket aktif untuk memulai input baru |
| `POST` | `/api/tickets/upload` | Mengunggah berkas daftar koordinat berformat `.csv` atau `.xlsx` |
| `POST` | `/api/tickets/load-sample` | Memuat ulang 12 titik simulasi `sample_tickets_dummy.csv` |
| `POST` | `/api/route` | Menjalankan pembagian tugas dan optimasi rute untuk `k` teknisi |
| `GET` | `/api/export/csv` | Mengunduh hasil rute terakhir sebagai berkas `.csv` (opsional `?tech_id=`) |
| `GET` | `/api/export/json` | Mengunduh hasil rute terakhir sebagai `.json` (opsional `?tech_id=`) |

### Contoh Request `POST /api/route`
```json
{
  "k": 3,
  "depot_lat": -6.9140,
  "depot_lon": 107.6550,
  "tech_names": ["Teknisi A", "Teknisi B", "Teknisi C"]
}
```

---

## 5. Cara Menjalankan Secara Lokal & Menguji API

### Persiapan Lingkungan
```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

### Menjalankan Server Backend
```bash
uvicorn main:app --reload --port 8000
```
Setelah server aktif, buka dokumentasi interaktif backend di browser:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

### Menjalankan Pengujian Otomatis
```bash
python -m unittest discover -s tests -v
```
