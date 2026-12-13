"""
Toplu Video Kesici - Ana Giriş Noktası (main.py)
Arayüz (GUI) veya Komut Satırı (CLI) üzerinden çalıştırılabilir.
"""
import sys
import argparse
import os

# Windows konsol UTF-8 karakter desteği
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from version import APP_NAME, APP_VERSION
from video_engine import UnifiedVideoCutter
from batch_processor import BatchProcessor, scan_videos
from time_utils import parse_time_to_seconds


def run_cli(args):
    cutter = UnifiedVideoCutter(
        engine_mode=args.engine,
        avidemux_path=args.avidemux,
    )
    if not cutter.is_available():
        print("HATA / ERROR: Aktif kesim motoru (FFmpeg veya Avidemux) bulunamadi!")
        sys.exit(1)

    print(f"Motor / Engine: {cutter.get_active_engine_name()} ({cutter.get_active_engine_path()})")

    videos = []
    if args.input:
        for inp in args.input:
            if os.path.isdir(inp):
                videos.extend(scan_videos(inp, recursive=args.recursive))
            elif os.path.isfile(inp):
                videos.append(os.path.abspath(inp))

    if not videos:
        print("HATA / ERROR: Kesilecek video dosyasi bulunamadi!")
        sys.exit(1)

    start_sec = parse_time_to_seconds(args.start)
    if args.end is not None:
        end_sec = parse_time_to_seconds(args.end)
    elif args.duration is not None:
        end_sec = start_sec + float(args.duration)
    else:
        end_sec = start_sec + 4.0

    if end_sec <= start_sec:
        print("HATA / ERROR: Bitis suresi baslangic suresinden buyuk olmalidir!")
        sys.exit(1)

    print(f"Toplam {len(videos)} video islenecek.")
    print(f"Kesim araligi: {start_sec:.2f} sn -> {end_sec:.2f} sn (Sure: {end_sec - start_sec:.2f} sn)")
    print("Kayipsiz kesim baslatiliyor...\n")

    processor = BatchProcessor(cutter)

    def on_progress(idx, total, fname, pct):
        print(f"[{idx}/{total}] ({pct:.0f}%) Kesiliyor: {fname}")

    def on_file_done(idx, total, inp, out, ok, msg, elapsed):
        status = "OK" if ok else "HATA"
        print(f" -> [{status}] {msg} -> {out}")

    def on_finish(total, sc, ec, ttime):
        print("\n" + "=" * 50)
        print("ISLEM TAMAMLANDI!")
        print(f"Toplam: {total} | Basarili: {sc} | Hatali: {ec} | Toplam Sure: {ttime:.2f} sn")
        print("=" * 50)

    processor.process(
        video_files=videos,
        output_dir=args.output,
        use_source_subfolder=(args.output is None),
        suffix=args.suffix,
        start_seconds=start_sec,
        end_seconds=end_sec,
        on_progress=on_progress,
        on_file_done=on_file_done,
        on_finish=on_finish,
    )


def main():
    if len(sys.argv) > 1:
        parser = argparse.ArgumentParser(
            description=f"{APP_NAME} v{APP_VERSION} - Lossless Batch Video Trimmer"
        )
        parser.add_argument(
            "-v", "--version", action="version",
            version=f"{APP_NAME} v{APP_VERSION}",
        )
        parser.add_argument(
            "-i", "--input", nargs="+",
            help="Kesilecek video dosyalari veya klasorler / Input video files or folders",
        )
        parser.add_argument(
            "-d", "--duration", type=float, default=None,
            help="Ilk X saniyeyi kes (varsayilan: 4.0) / Cut duration in seconds",
        )
        parser.add_argument(
            "-s", "--start", default="00:00:00",
            help="Baslangic suresi (or: 00:00:00 veya 0) / Start time",
        )
        parser.add_argument(
            "-e", "--end", default=None,
            help="Bitis suresi (or: 00:00:04 veya 4) / End time",
        )
        parser.add_argument(
            "-o", "--output", default=None,
            help="Cikti klasoru / Output directory",
        )
        parser.add_argument(
            "--suffix", default="_kesilmis",
            help="Cikti dosyasi son eki (varsayilan: _kesilmis) / Output filename suffix",
        )
        parser.add_argument(
            "-r", "--recursive", action="store_true",
            help="Alt klasorleri de tara / Scan subfolders recursively",
        )
        parser.add_argument(
            "--engine", choices=["auto", "ffmpeg", "avidemux"], default="auto",
            help="Kesim motoru secimi / Cutting engine",
        )
        parser.add_argument(
            "--avidemux", default=None,
            help="Ozel avidemux_cli.exe dosya yolu / Custom avidemux_cli.exe path",
        )
        parser.add_argument(
            "--gui", action="store_true",
            help="Grafik arayuzu baslat / Launch GUI",
        )

        args = parser.parse_args()

        if args.gui or not args.input:
            from gui import launch_gui
            launch_gui()
        else:
            run_cli(args)
    else:
        from gui import launch_gui
        launch_gui()


if __name__ == "__main__":
    main()
