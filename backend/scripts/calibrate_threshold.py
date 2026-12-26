"""
Calibration script for SIMILARITY_THRESHOLD on BAAI/bge-m3.

Tests candidate threshold values against a human-authored test set (from CSV or eval_cases table)
containing both in-scope and out-of-scope questions, and prints precision, recall, F1,
false accept, false reject, and recommended threshold.

Usage:
    python -m scripts.calibrate_threshold --csv path/to/eval_set.csv
    python -m scripts.calibrate_threshold --from-db --top-k 5
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import EvalCase
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.retriever import retrieve_top_k_chunks


@dataclass
class CalibrationItem:
    question: str
    is_in_scope: bool


@dataclass
class ThresholdReportRow:
    threshold: float
    oos_precision: float
    oos_recall: float
    oos_f1: float
    in_scope_recall: float
    accuracy: float
    false_accept: int
    false_reject: int


def parse_bool(raw: str) -> bool:
    return raw.strip().lower() in {"1", "true", "yes", "ya", "in_scope"}


def load_items_from_csv(csv_path: Path) -> list[CalibrationItem]:
    items: list[CalibrationItem] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "question" not in reader.fieldnames or "is_in_scope" not in reader.fieldnames:
            raise ValueError("CSV harus memiliki minimal kolom 'question' dan 'is_in_scope'.")
        for row in reader:
            q = (row.get("question") or "").strip()
            if not q:
                continue
            items.append(CalibrationItem(question=q, is_in_scope=parse_bool(row.get("is_in_scope", "true"))))
    return items


def load_items_from_db(db) -> list[CalibrationItem]:
    cases = db.scalars(select(EvalCase).order_by(EvalCase.created_at.asc())).all()
    return [CalibrationItem(question=c.question, is_in_scope=c.is_in_scope) for c in cases]


def evaluate_thresholds(
    scored_pairs: list[tuple[CalibrationItem, float]],
    thresholds: list[float],
) -> list[ThresholdReportRow]:
    rows: list[ThresholdReportRow] = []
    total = len(scored_pairs)
    for t in thresholds:
        tp_oos = fp_oos = fn_oos = tn_oos = 0
        for item, max_sim in scored_pairs:
            predicted_in = max_sim >= t
            if item.is_in_scope and predicted_in:
                tn_oos += 1
            elif item.is_in_scope and not predicted_in:
                fp_oos += 1  # false reject
            elif not item.is_in_scope and not predicted_in:
                tp_oos += 1
            else:
                fn_oos += 1  # false accept

        prec = tp_oos / (tp_oos + fp_oos) if (tp_oos + fp_oos) > 0 else 0.0
        rec = tp_oos / (tp_oos + fn_oos) if (tp_oos + fn_oos) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        in_rec = tn_oos / (tn_oos + fp_oos) if (tn_oos + fp_oos) > 0 else 0.0
        acc = (tp_oos + tn_oos) / total if total > 0 else 0.0

        rows.append(
            ThresholdReportRow(
                threshold=round(t, 3),
                oos_precision=round(prec, 4),
                oos_recall=round(rec, 4),
                oos_f1=round(f1, 4),
                in_scope_recall=round(in_rec, 4),
                accuracy=round(acc, 4),
                false_accept=fn_oos,
                false_reject=fp_oos,
            )
        )
    return rows


def run_calibration(
    db,
    items: list[CalibrationItem],
    thresholds: list[float],
    top_k: int = 5,
    embedding_provider: EmbeddingProvider | None = None,
) -> tuple[list[ThresholdReportRow], ThresholdReportRow | None, list[tuple[CalibrationItem, float]]]:
    provider = embedding_provider or get_embedding_provider()
    scored_pairs: list[tuple[CalibrationItem, float]] = []
    for item in items:
        q_vec = provider.embed_query(item.question)
        retrieved = retrieve_top_k_chunks(db, q_vec, top_k=top_k, query_text=item.question)
        max_sim = max((c.similarity_score for c in retrieved), default=0.0)
        scored_pairs.append((item, max_sim))

    report = evaluate_thresholds(scored_pairs, thresholds)
    best = max(report, key=lambda r: (r.oos_f1, r.accuracy, -r.false_accept)) if report else None
    return report, best, scored_pairs


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate SIMILARITY_THRESHOLD for BGE-M3")
    parser.add_argument("--csv", type=Path, help="Path to CSV test set")
    parser.add_argument("--from-db", action="store_true", help="Load test cases from eval_cases table")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--thresholds",
        default="0.40,0.45,0.50,0.55,0.60,0.65,0.70,0.75,0.80",
        help="Comma-separated candidate thresholds",
    )
    args = parser.parse_args()

    thresholds = [float(x.strip()) for x in args.thresholds.split(",") if x.strip()]
    db = SessionLocal()
    try:
        if args.csv:
            items = load_items_from_csv(args.csv)
        elif args.from_db:
            items = load_items_from_db(db)
        else:
            print("Gunakan --csv <file> atau --from-db.")
            return 1

        if not items:
            print("Test set kosong. Tidak ada data untuk dikalibrasi.")
            return 1

        report, best, scored = run_calibration(db, items, thresholds, top_k=args.top_k)
        in_scores = [s for it, s in scored if it.is_in_scope]
        oos_scores = [s for it, s in scored if not it.is_in_scope]
        print(f"Total kasus: {len(items)} (in-scope: {len(in_scores)}, out-of-scope: {len(oos_scores)})")
        if in_scores:
            print(f"Skor in-scope   -> min={min(in_scores):.4f}, mean={sum(in_scores)/len(in_scores):.4f}, max={max(in_scores):.4f}")
        if oos_scores:
            print(f"Skor out-of-scope -> min={min(oos_scores):.4f}, mean={sum(oos_scores)/len(oos_scores):.4f}, max={max(oos_scores):.4f}")

        print("\nThreshold | OOS Prec | OOS Rec | OOS F1 | In-Scope Rec | Acc    | FalseAccept | FalseReject")
        print("-" * 92)
        for r in report:
            print(
                f"{r.threshold:9.2f} | {r.oos_precision:8.4f} | {r.oos_recall:7.4f} | "
                f"{r.oos_f1:6.4f} | {r.in_scope_recall:12.4f} | {r.accuracy:6.4f} | "
                f"{r.false_accept:11d} | {r.false_reject:11d}"
            )
        if best:
            print(
                f"\nRekomendasi threshold terbaik berdasarkan test set ini: {best.threshold:.2f} "
                f"(OOS F1={best.oos_f1:.4f}, Accuracy={best.accuracy:.4f}, FalseAccept={best.false_accept}, FalseReject={best.false_reject})"
            )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
