"""
CLI script to ingest all PDFs from a directory (default: data/documents/).
Usage:
    python -m scripts.ingest_folder
    python -m scripts.ingest_folder --dir "../dokumen pedoman akademik"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.core.database import SessionLocal
from app.services.ingestion_service import (
    execute_ingestion_job,
    scan_and_register_documents_folder,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest PDFs from folder into JuruIF")
    parser.add_argument("--dir", type=Path, default=None, help="Directory containing PDF files")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        queued = scan_and_register_documents_folder(db, folder=args.dir)
        if not queued:
            print("[ingest] Tidak ada PDF baru yang perlu diproses.")
            return 0
        print(f"[ingest] Menemukan {len(queued)} PDF baru. Memulai proses ingestion...")
    finally:
        db.close()

    for doc, job in queued:
        print(f"[ingest] Memproses: {doc.title} ({doc.original_filename}) ...")
        execute_ingestion_job(job.id)
        print(f"[ingest] Selesai job {job.id} untuk '{doc.title}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
