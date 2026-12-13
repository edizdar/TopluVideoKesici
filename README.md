<p align="center">
  <img src="assets/logo.svg" alt="Toplu Video Kesici Logo" width="120" height="120" />
</p>

# Toplu Video Kesici / Batch Video Cutter (`v1.1.1`)

[![Release](https://img.shields.io/badge/release-v1.1.1-10b981.svg)](https://github.com/edizdar/TopluVideoKesici/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Geliştirici / Developer:** [Erol Dizdar](https://www.eroldizdar.tr)

---

## Ekran Görüntüleri / Screenshots

| Tekli Kesim (Ön İzleme) / Single Cut (Preview) | Toplu Kesim / Batch Cut |
| :---: | :---: |
| ![Tekli Kesim](assets/screenshot_single.png) | ![Toplu Kesim](assets/screenshot_batch.png) |

---

## Türkçe (TR)

**Toplu Video Kesici**, videoları yeniden kodlamadan (**Lossless Stream Copy / Kayıpsız Akış Kopyalama**) saniyeler içinde tekli (canlı ön izlemeli) veya toplu olarak kesen taşınabilir (portable) Windows masaüstü ve komut satırı aracıdır.

### Temel Özellikler
- **Tek Dosya Taşınabilir `.exe` (`TopluVideoKesici.exe`):** Hem **Avidemux 2.8** hem **FFmpeg** motorları `.exe` içine gömülüdür; Python, FFmpeg veya Avidemux kurulu olmayan başka Windows bilgisayarlarda doğrudan çalışır.
- **Sekmeli Arayüz (Tekli Kesim + Toplu Kesim):**
  - **Tekli Kesim (Ön İzleme):** Canlı video ön izleme, Oynat/Duraklat, zaman çizelgesi kaydırıcısı, hassas adım butonları (`-5s`, `-1s`, `-0.1s`, `+0.1s`, `+1s`, `+5s`), Avidemux tarzı `[A` / `B]` işaretçileri, görsel A–B seçim çubuğu ve **aradan birden fazla bölümü çıkarıp kalanları tek dosya olarak kayıpsız birleştirme**.
  - **Toplu Kesim:** Klasör veya çoklu dosya seçimi, alt klasör tarama, ilk X saniye / aralık / ilk X saniyeyi atlama modları, **çıktı formatı seçimi** (`Orijinal`, `MP4`, `MKV`, `MOV`, `AVI`, `TS`, `WebM`) ve dosya adı çakışma koruması.
- **Kayıpsız Kesim (Zero Re-encoding):** Orijinal video ve ses kalitesini %100 koruyarak çok hızlı kesim yapar.
- **Çift Dil Desteği (`TR` / `EN`):** Arayüz üzerinden anlık Türkçe ve İngilizce dil geçişi.
- **Otomatik Güncelleme Kontrolü:** Başlangıçta ve manuel buton ile GitHub Releases üzerinden yeni sürüm kontrolü.

### Adım Adım Kullanım (Taşınabilir EXE)
1. [GitHub Releases](https://github.com/edizdar/TopluVideoKesici/releases/latest) sayfasından `TopluVideoKesici.exe` dosyasını indirin ve çift tıklayın (kurulum gerektirmez).
2. **Tekli Kesim (Ön İzleme):**
   - **Video Seç...** ile videoyu açın, kaydırıcı veya `▶ Oynat` ile istediğiniz ana gidin.
   - **[A Başlangıç Yap** ve **B] Bitiş Yap** butonlarıyla aralığı seçip **✂️ KAYIPSIZ KES VE KAYDET** butonuna basın.
3. **Toplu Kesim:**
   - **Toplu Kesim** sekmesine geçip **Klasör Seç** veya **Dosya Seç** ile videoları ekleyin.
   - Kesim modunu (örn. *İlk 4 saniye*) ve çıktı klasörünü seçip **TOPLU KESİMİ BAŞLAT** butonuna basın.

### Kaynak Koddan Çalıştırma ve Derleme (CLI & EXE)
```powershell
# Arayüzü başlat
python main.py

# Komut satırından ilk 4 saniyeyi kes
python main.py -i "D:\Videolarim" -d 4

# Tek dosya EXE oluştur (dist\TopluVideoKesici.exe)
python build_exe.py
```

---

## English (EN)

**Batch Video Cutter** is a portable Windows desktop and CLI utility that trims single videos (with live preview) or entire batches using **Lossless Stream Copy** without re-encoding.

### Key Features
- **Standalone Portable `.exe` (`TopluVideoKesici.exe`):** Both **Avidemux 2.8** and **FFmpeg** are bundled inside the single-file executable — runs on any Windows PC with zero external dependencies.
- **Dual-Tab Interface (Single Cut + Batch Cut):**
  - **Single Cut (Preview):** Live video preview, Play/Pause, timeline scrubber, precision step controls (`-5s`, `-1s`, `-0.1s`, `+0.1s`, `+1s`, `+5s`), Avidemux-style `[A` / `B]` markers, visual A–B range bar, and **multi-section middle cut-out (remove multiple unwanted segments and save the rest as a single lossless file)**.
  - **Batch Cut:** Folder or multi-file selection, recursive subfolder scan, first X seconds / time range / skip first X seconds modes, **output format selector** (`Original`, `MP4`, `MKV`, `MOV`, `AVI`, `TS`, `WebM`), and output collision protection.
- **Lossless Stream Copy:** Preserves 100% original video and audio quality at maximum speed.
- **Bilingual UI (`TR` / `EN`):** Instant language switching between Turkish and English.
- **Update Checker:** Non-blocking startup check and manual check via GitHub Releases.

### Step-by-Step Guide (Portable EXE)
1. Download `TopluVideoKesici.exe` from [GitHub Releases](https://github.com/edizdar/TopluVideoKesici/releases/latest) and double-click to run (no installation required).
2. **Single Cut (Preview):**
   - Click **Select Video...**, scrub or press **▶ Play** to locate your timestamps.
   - Mark the range using **[A Set Start** and **B] Set End**, then click **✂️ LOSSLESS CUT & SAVE**.
3. **Batch Cut:**
   - Switch to the **Batch Cut** tab and add videos with **Add Folder** or **Add Files**.
   - Choose your trim mode and output folder, then click **START BATCH CUT**.

### Running from Source & Building EXE
```powershell
# Launch GUI
python main.py

# Trim first 4 seconds via CLI
python main.py -i "D:\Videos" -d 4

# Build standalone EXE (dist\TopluVideoKesici.exe)
python build_exe.py
```

---

## Lisans / License

Copyright (c) 2026 **Erol Dizdar** ([https://www.eroldizdar.tr](https://www.eroldizdar.tr)) — [MIT License](LICENSE)
