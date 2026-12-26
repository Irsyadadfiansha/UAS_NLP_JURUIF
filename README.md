# JuruIF — Chatbot Pedoman Akademik Teknik Informatika Berbasis RAG

**JuruIF** adalah aplikasi web chatbot akademik berbasis **Retrieval-Augmented Generation (RAG)** yang dirancang khusus untuk membantu mahasiswa dan sivitas akademika Teknik Informatika dalam mencari informasi peraturan serta petunjuk teknis akademik secara cepat, akurat, dan dapat diverifikasi melalui sitasi halaman dokumen resmi.

---

## 🎯 Tujuan Website

Website **JuruIF** dibangun sebagai proyek **Ujian Akhir Semester (UAS) Natural Language Processing (NLP)** dengan tujuan utama:

1. **Mempermudah Akses Informasi Akademik**
   Mahasiswa sering kali perlu membaca beberapa dokumen pedoman akademik yang panjang (seperti *Pedoman Generative AI*, *Petunjuk Teknis Kerja Praktik*, *MBKM*, *Seminar Proposal*, *Tugas Akhir Skripsi*, dan *Tugas Akhir Artikel Ilmiah*) hanya untuk mencari satu aturan spesifik. JuruIF memungkinkan pencarian informasi melalui percakapan bahasa alami berbahasa Indonesia.
2. **Menyajikan Jawaban yang Akurat dan Terverifikasi (Anti-Halusinasi)**
   Dengan arsitektur RAG, setiap jawaban disusun berdasarkan potongan teks (*chunk*) dari dokumen resmi yang terindeks, dilengkapi rujukan **judul dokumen, nomor halaman, bagian/pasal, dan kutipan asli** yang tervalidasi langsung terhadap basis data.
3. **Menangani Pertanyaan di Luar Cakupan (*Out-of-Scope*) Secara Jujur**
   Menggunakan mekanisme pengaman dua lapis (*similarity threshold* pada vektor BGE-M3 dan validasi *structured output* oleh LLM) agar sistem menolak pertanyaan di luar dokumen pedoman akademik secara transparan alih-alih mengarang jawaban.
4. **Mendukung Tata Kelola Pengetahuan & Evaluasi Model NLP**
   Menyediakan Panel Administrator lengkap untuk mengunggah dan memperbarui dokumen PDF (termasuk dukungan OCR halaman pindaian), menginspeksi proses retrieval secara interaktif, serta mengevaluasi kualitas model RAG secara terukur (`Hit@k`, `Recall@k`, `MRR`, akurasi sitasi, *Out-of-Scope metrics*, *Faithfulness*, dan *Relevance*).

---

## 🛠️ Tech Stack

| Kategori | Teknologi | Peran dalam Sistem |
| --- | --- | --- |
| **Frontend** | Next.js 15 (App Router), React 19, TypeScript (strict) | Antarmuka web interaktif, routing, dan manajemen state klien |
| **Styling & UI** | Tailwind CSS v4 (`@custom-variant dark`), `lucide-react` | Desain responsif, tema Dark/Light kontras tinggi (WCAG 2.1), dan ikonografi |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic v2 | REST API asinkron, streaming jawaban via Server-Sent Events (SSE), dan validasi skema |
| **ORM & Migrasi** | SQLAlchemy 2, Alembic, `psycopg` v3 | Pemodelan relasional dan manajemen migrasi skema basis data |
| **Database & Vector Search** | PostgreSQL 17 + `pgvector` | Penyimpanan data relasional dan pencarian vektor 1024 dimensi dengan indeks HNSW (`vector_cosine_ops`) |
| **Embedding Lokal** | `BAAI/bge-m3` via `sentence-transformers` & NumPy | Representasi vektor dense (L2-normalized) untuk *Hybrid Retrieval* (Dense + Lexical RRF) |
| **Large Language Model (LLM)** | Google Gemini API (`gemini-2.5-flash`) via SDK `google-genai` | *Query rewriting*, generasi jawaban dengan *structured JSON output*, dan *LLM-as-a-Judge* pada evaluasi |
| **Ekstraksi PDF & OCR** | PyMuPDF (`pymupdf`), Tesseract OCR (`pytesseract`, `ind`), Pillow | Ekstraksi teks & tabel dari PDF serta OCR otomatis untuk halaman hasil scan |
| **Keamanan & Autentikasi** | Argon2id (`argon2-cffi`), PyJWT (HS256), Cookie `HttpOnly` + Double-Submit CSRF | Autentikasi berbasis peran (`guest`, `student`, `admin`), hashing sandi, proteksi CSRF, dan *rate limiting* |
| **Pengujian & Linting** | `pytest`, `pytest-asyncio`, `ruff`, ESLint, TypeScript | Pengujian unit/integrasi otomatis serta penjagaan kualitas kode |
| **Orkestrasi & Deployment** | Docker & Docker Compose | Menjalankan seluruh layanan (`db`, `backend`, `frontend`) secara terisolasi dan konsisten |

---

## 🖥️ Tampilan Website & Fitur Antarmuka

Antarmuka JuruIF dirancang dengan gaya modern yang bersih, mendukung **Mode Gelap (Dark Mode)** dengan latar `#0D0F12` serta **Mode Terang (Light Mode)** `#FAFAFA` yang dipadukan aksen kuning khas `#FEF116`, tipografi *Plus Jakarta Sans* untuk keterbacaan teks, dan *JetBrains Mono* untuk angka metrik serta kode sitasi.

### 1. Halaman Utama Chatbot (`/`)
- **Header Navigasi:** Menampilkan identitas **JuruIF**, lencana peran pengguna (*Mode Tamu*, *Mahasiswa*, atau *Admin*), tombol **Percakapan Baru**, pengalih **Dark/Light Mode**, serta tombol akses ke **Panel Admin** (khusus admin) dan **Masuk/Keluar**.
- **Sidebar Riwayat Percakapan (Pengguna Terautentikasi):** Berada di sisi kiri (berubah menjadi *slide-over drawer* di layar mobile) untuk membuat percakapan baru, mencari riwayat percakapan, mengubah judul percakapan (*rename*), dan menghapus percakapan.
- **Mode Tamu (*Guest Mode*):** Pengunjung tetap dapat langsung bertanya tanpa login, disertai banner informasi bahwa riwayat tidak disimpan di server dan memiliki batas permintaan (*rate limit*) lebih ketat.
- **Layar Sambutan & *Starter Prompts*:** Menampilkan panduan singkat dan kartu **Contoh Pertanyaan** yang dikelola admin agar mahasiswa dapat langsung memulai percakapan dengan satu klik.
- **Ruang Percakapan & Streaming Jawaban:** Jawaban JuruIF tampil secara *real-time* (SSE) dengan perenderan Markdown yang aman, indikator waktu proses (ms), serta lencana peringatan **Di luar cakupan dokumen** apabila pertanyaan tidak tercakup dalam pedoman akademik.
- **Chip Sumber Rujukan & Panel Sitasi (`CitationPanel`):** Di bawah setiap jawaban tervalidasi, tampil *chip* dokumen sumber beserta nomor halaman. Saat diklik, **Panel Rujukan Dokumen** terbuka di sisi kanan layar (atau *drawer* di mobile) untuk menampilkan judul dokumen resmi, rentang halaman, kode *chunk*, skor *similarity*, bagian/pasal, dan kutipan langsung isi dokumen.
- **Kotak Input (*Sticky Composer*):** Dilengkapi penghitung batas karakter, tombol kirim, dan pengingat verifikasi terhadap dokumen resmi program studi.

**Tampilan Halaman Chat (Mode Tamu):**

![Halaman Utama Chat Mode Tamu](screenshots/01-home-guest.png)

**Tampilan Halaman Chat (Pengguna Login dengan Sidebar Riwayat):**

![Halaman Utama Chat Pengguna Login](screenshots/02-chat-logged-in.png)

### 2. Halaman Masuk (`/login`)
- Kartu autentikasi yang ringkas dan fokus untuk masuk menggunakan **NIM atau Email** serta **Kata Sandi** yang didaftarkan oleh administrator.
- Menyediakan tautan kembali ke ruang chat untuk melanjutkan menggunakan **Mode Tamu** serta pengalih tema di bagian atas.

![Halaman Masuk JuruIF](screenshots/03-login.png)

### 3. Panel Administrator (`/admin/*`)
Dilindungi kontrol akses berbasis peran (*RBAC*) dengan sidebar navigasi khusus yang mencakup lima halaman utama:

- **Dashboard Operasional (`/admin`):** Menampilkan 6 kartu metrik utama secara *real-time* (**Dokumen Aktif/Total**, **Chunk Aktif**, **Percakapan Tersimpan**, **Total Pertanyaan**, **Rasio Out-of-Scope**, dan **Rata-rata Latensi**) beserta daftar aktivitas *ingestion job* terbaru.

  ![Dashboard Operasional Admin](screenshots/04-admin-dashboard.png)

- **Manajemen Dokumen (`/admin/documents`):** Formulir unggah PDF, tombol **Sinkronkan `data/documents/`**, tabel daftar dokumen dengan pencarian dan paginasi, pemantauan status proses otomatis (`queued` → `running` → `completed` / `failed`), tombol aktif/nonaktif dokumen, *re-index* atomik, modal inspeksi **Chunk** per dokumen, dan penghapusan dokumen.

  ![Manajemen Dokumen Akademik](screenshots/05-admin-documents.png)

- **Pengujian Chatbot / RAG Inspector (`/admin/testing`):** Sarana diagnostik bagi admin untuk menguji pertanyaan dengan *override* sementara nilai `top_k` dan `similarity_threshold`, lalu melihat detail *chunk* yang terambil, skor *similarity*, konteks akhir yang dikirim ke LLM, jawaban akhir, dan sitasi.

  ![Pengujian Chatbot RAG Inspector](screenshots/06-admin-testing.png)

- **Evaluasi Model (`/admin/evaluation`):** Terbagi menjadi dua tab:
  - **Test Set:** Pengelolaan dataset uji *ground truth* secara manual maupun melalui **Impor CSV**.
  - **Evaluation Runs:** Menjalankan dan membandingkan eksperimen evaluasi lengkap dengan metrik **Retrieval** (`Hit@k`, `Recall@k`, `MRR`), **Ketepatan Sitasi**, **Out-of-Scope** (*Precision*, *Recall*, *False Accept*, *False Reject*), **Kualitas Jawaban** (*Faithfulness* & *Relevance* berbasis *LLM-Judge*), latensi rata-rata/`p95`, serta modal **Review Manual** per kasus uji.

  ![Evaluasi Model RAG](screenshots/07-admin-evaluation.png)

- **Prompt & Akun (`/admin/settings`):** Mengelola daftar **Contoh Pertanyaan (*Starter Prompts*)** yang muncul di halaman utama chat serta membuat akun pengguna baru untuk peran **Mahasiswa** maupun **Admin**.

  ![Pengaturan Prompt dan Akun](screenshots/08-admin-settings.png)

---

## 🚀 Cara Menjalankan Projek

### Prasyarat
- **Docker** dan **Docker Compose** (direkomendasikan agar PostgreSQL `pgvector`, Tesseract OCR `ind`, dan seluruh dependensi langsung siap pakai).
- **Google Gemini API Key** yang aktif dari Google AI Studio.
- *(Opsional, jika tanpa Docker)* Python 3.12+, Node.js 20+, PostgreSQL 17 dengan ekstensi `pgvector`, dan Tesseract OCR (`tesseract-ocr-ind`).

---

### Opsi 1: Menjalankan dengan Docker Compose (Direkomendasikan)

1. **Clone repositori ini:**
   ```bash
   git clone https://github.com/Irsyadadfiansha/UAS_NLP_JURUIF.git
   cd UAS_NLP_JURUIF
   ```

2. **Salin file konfigurasi lingkungan (`.env`):**
   ```bash
   # Linux / macOS / Git Bash
   cp .env.example .env

   # Windows PowerShell
   Copy-Item .env.example .env
   ```

3. **Atur variabel wajib di dalam file `.env`:**
   - `GEMINI_API_KEY`: API key Google Gemini Anda (hanya digunakan di backend, jangan pernah di-commit ke Git).
   - `GEMINI_MODEL`: default `gemini-2.5-flash`.
   - `JWT_SECRET`: string rahasia acak minimal 32 karakter.
   - `ADMIN_EMAIL` & `ADMIN_PASSWORD`: kredensial akun administrator awal yang otomatis dibuat saat startup.

4. **Bangun dan jalankan seluruh container:**
   ```bash
   docker compose up --build -d
   ```
   > **Catatan:** Pada saat pertama kali dijalankan, backend akan mengunduh bobot model embedding lokal `BAAI/bge-m3` ke volume `hf_cache`, menjalankan migrasi database Alembic (`alembic upgrade head`), dan membuat akun admin awal secara otomatis.

5. **Akses aplikasi melalui browser:**
   - **Frontend (Web App):** `http://localhost:3000`
   - **Backend Health Check:** `http://localhost:8000/api/v1/health`
   - **Dokumentasi API (Swagger UI):** `http://localhost:8000/api/v1/docs`

---

### Memasukkan 6 Dokumen Pedoman Akademik (PDF)

Folder `data/documents/` dikecualikan di `.gitignore` untuk penyimpanan kerja lokal. Anda dapat memasukkan 6 dokumen PDF pedoman akademik dari folder `dokumen pedoman akademik/` dengan salah satu dari dua cara berikut:

#### Cara A — Melalui Panel Admin (Antarmuka Web)
1. Salin seluruh file PDF ke folder `data/documents/`:
   ```powershell
   # Windows PowerShell
   Copy-Item ".\dokumen pedoman akademik\*.pdf" ".\data\documents\"
   ```
   *(Atau di Linux/macOS: `cp "dokumen pedoman akademik"/*.pdf "dokumen pedoman akademik"/*.PDF data/documents/ 2>/dev/null || true`)*
2. Buka `http://localhost:3000/login` dan masuk menggunakan akun Admin dari `.env`.
3. Masuk ke menu **Panel Admin → Dokumen**, lalu klik **Sinkronkan `data/documents/`** (atau unggah satu per satu lewat form **Unggah Dokumen PDF**).
4. Tunggu status job berubah dari `queued` → `running` → `completed`, lalu klik **Chunk** untuk memverifikasi potongan teks dan nomor halaman.

#### Cara B — Melalui CLI Backend
Setelah menyalin file PDF ke `data/documents/`, jalankan:
```bash
docker compose exec backend python -m scripts.ingest_folder
```

---

### Membuat Akun Mahasiswa (*Student*)

Admin dapat mendaftarkan akun mahasiswa lewat **Panel Admin → Prompt & Akun**, atau melalui perintah CLI berikut:
```bash
docker compose exec backend python -m scripts.seed \
  --create-student \
  --student-email mahasiswa@example.ac.id \
  --student-nim 12345678 \
  --student-password PasswordAman123! \
  --student-name "Nama Mahasiswa"
```

---

### Kalibrasi Threshold & Evaluasi Model (Opsional)

Untuk mengkalibrasi `SIMILARITY_THRESHOLD` menggunakan dataset *ground truth* CSV atau tabel `eval_cases`:
```bash
# Kalibrasi dari file CSV
docker compose exec backend python -m scripts.calibrate_threshold --csv /app/data/eval_set.csv --top-k 7

# Atau dari dataset evaluasi di database
docker compose exec backend python -m scripts.calibrate_threshold --from-db --top-k 7
```
Evaluasi lengkap antar konfigurasi RAG dapat dijalankan langsung dari menu **Panel Admin → Evaluasi Model** (`http://localhost:3000/admin/evaluation`).

---

### Opsi 2: Pengembangan & Pengujian Lokal (Tanpa Docker)

#### Backend (`backend/`)
```bash
cd backend
python -m venv .venv

# Aktivasi virtual environment (Windows PowerShell)
.venv\Scripts\Activate.ps1
# Atau Linux/macOS: source .venv/bin/activate

pip install -r requirements.txt

# Jalankan migrasi & server FastAPI (pastikan PostgreSQL + pgvector dan .env sudah siap)
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# Menjalankan tes otomatis & linting
pytest -vv
ruff check app tests scripts
```

#### Frontend (`frontend/`)
```bash
cd frontend
npm install

# Menjalankan server development Next.js
npm run dev

# Pemeriksaan kualitas kode & build produksi
npm run lint
npm run typecheck
npm run build
```

---

## 🏁 Penutup

Demikian dokumentasi proyek **JuruIF — Chatbot Pedoman Akademik Teknik Informatika Berbasis RAG** yang dikembangkan untuk memenuhi tugas **Ujian Akhir Semester (UAS) mata kuliah Natural Language Processing (NLP)**.

Semoga aplikasi ini dapat memberikan manfaat nyata dalam mempermudah mahasiswa menemukan informasi pedoman akademik secara cepat dan terpercaya, sekaligus menjadi referensi implementasi sistem RAG *end-to-end* yang dilengkapi verifikasi sitasi, proteksi *out-of-scope*, manajemen dokumen, dan evaluasi model yang terukur.

Kritik, saran, serta kontribusi pengembangan lebih lanjut sangat terbuka dan diharapkan agar JuruIF dapat terus disempurnakan di masa mendatang. Terima kasih!
