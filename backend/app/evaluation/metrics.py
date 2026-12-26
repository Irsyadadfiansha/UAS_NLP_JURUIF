from __future__ import annotations

import math
from typing import Any


def normalize_doc_name(name: str | None) -> str:
    if not name:
        return ""
    cleaned = name.lower().strip()
    if cleaned.endswith(".pdf"):
        cleaned = cleaned[:-4]
    return " ".join(cleaned.replace("_", " ").replace("-", " ").split())


def doc_matches(actual_title: str, expected_doc: str | None) -> bool:
    if not expected_doc:
        return False
    a = normalize_doc_name(actual_title)
    e = normalize_doc_name(expected_doc)
    if not a or not e:
        return False
    return a == e or e in a or a in e


def page_matches(page_start: int, page_end: int, expected_page: int | None) -> bool:
    if expected_page is None:
        return True
    return page_start <= expected_page <= page_end


def evaluate_retrieval_case(
    retrieved_chunks: list[dict[str, Any]],
    expected_document: str | None,
    expected_page: int | None,
) -> tuple[bool | None, float | None, float | None]:
    """Computes (hit_at_k, recall_at_k, reciprocal_rank) for a single in-scope case."""
    if not expected_document:
        return None, None, None

    first_rank: int | None = None
    for idx, ch in enumerate(retrieved_chunks, start=1):
        if doc_matches(ch.get("document_title", ""), expected_document) and page_matches(
            int(ch.get("page_start", 0)), int(ch.get("page_end", 0)), expected_page
        ):
            first_rank = idx
            break

    if first_rank is None:
        return False, 0.0, 0.0
    return True, 1.0, round(1.0 / first_rank, 6)


def evaluate_citation_case(
    cited_sources: list[dict[str, Any]],
    expected_document: str | None,
    expected_page: int | None,
) -> tuple[bool | None, bool | None]:
    """Computes (citation_doc_match, citation_page_match)."""
    if not expected_document:
        return None, None
    doc_ok = any(doc_matches(c.get("document_title", ""), expected_document) for c in cited_sources)
    if expected_page is None:
        return doc_ok, None
    page_ok = any(
        doc_matches(c.get("document_title", ""), expected_document)
        and page_matches(int(c.get("page_start", 0)), int(c.get("page_end", 0)), expected_page)
        for c in cited_sources
    )
    return doc_ok, page_ok


def compute_p95(values: list[int | float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    idx = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return round(ordered[idx], 2)


def aggregate_run_metrics(results: list[Any]) -> dict[str, Any]:
    """Computes real aggregate metrics from a list of EvalResult ORM objects or dicts."""
    total = len(results)
    if total == 0:
        return {
            "total_cases": 0,
            "completed_cases": 0,
            "hit_at_k": None,
            "recall_at_k": None,
            "mrr": None,
            "citation_doc_accuracy": None,
            "citation_page_accuracy": None,
            "oos_precision": None,
            "oos_recall": None,
            "false_accept_count": 0,
            "false_reject_count": 0,
            "avg_faithfulness": None,
            "avg_relevance": None,
            "llm_judged_count": 0,
            "manual_reviewed_count": 0,
            "avg_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
        }

    def get_attr(obj: Any, name: str):
        return obj[name] if isinstance(obj, dict) else getattr(obj, name)

    hit_vals: list[float] = []
    recall_vals: list[float] = []
    mrr_vals: list[float] = []
    cit_doc_vals: list[float] = []
    cit_page_vals: list[float] = []

    # Out-of-scope confusion matrix (Positive = out-of-scope)
    tp_oos = 0  # expected OOS, predicted OOS
    fp_oos = 0  # expected in-scope, predicted OOS (false reject)
    fn_oos = 0  # expected OOS, predicted in-scope (false accept)

    faithfulness_vals: list[float] = []
    relevance_vals: list[float] = []
    llm_judged_count = 0
    manual_reviewed_count = 0
    latencies: list[int] = []

    for r in results:
        lat = int(get_attr(r, "latency_ms") or 0)
        latencies.append(lat)

        expected_in = bool(get_attr(r, "is_in_scope_expected"))
        predicted_in = bool(get_attr(r, "predicted_in_scope"))

        if not expected_in and not predicted_in:
            tp_oos += 1
        elif expected_in and not predicted_in:
            fp_oos += 1
        elif not expected_in and predicted_in:
            fn_oos += 1

        if expected_in:
            h = get_attr(r, "hit_at_k")
            if h is not None:
                hit_vals.append(1.0 if h else 0.0)
            rec = get_attr(r, "recall_at_k")
            if rec is not None:
                recall_vals.append(float(rec))
            rr = get_attr(r, "reciprocal_rank")
            if rr is not None:
                mrr_vals.append(float(rr))
            cd = get_attr(r, "citation_doc_match")
            if cd is not None:
                cit_doc_vals.append(1.0 if cd else 0.0)
            cp = get_attr(r, "citation_page_match")
            if cp is not None:
                cit_page_vals.append(1.0 if cp else 0.0)

        m_faith = get_attr(r, "manual_faithfulness")
        m_rel = get_attr(r, "manual_relevance")
        l_faith = get_attr(r, "llm_faithfulness")
        l_rel = get_attr(r, "llm_relevance")

        if m_faith is not None or m_rel is not None:
            manual_reviewed_count += 1
        if l_faith is not None or l_rel is not None:
            llm_judged_count += 1

        eff_faith = m_faith if m_faith is not None else l_faith
        eff_rel = m_rel if m_rel is not None else l_rel
        if eff_faith is not None:
            faithfulness_vals.append(float(eff_faith))
        if eff_rel is not None:
            relevance_vals.append(float(eff_rel))

    def avg_or_none(vals: list[float]) -> float | None:
        return round(sum(vals) / len(vals), 4) if vals else None

    oos_precision = (
        round(tp_oos / (tp_oos + fp_oos), 4) if (tp_oos + fp_oos) > 0 else None
    )
    oos_recall = (
        round(tp_oos / (tp_oos + fn_oos), 4) if (tp_oos + fn_oos) > 0 else None
    )

    return {
        "total_cases": total,
        "completed_cases": total,
        "hit_at_k": avg_or_none(hit_vals),
        "recall_at_k": avg_or_none(recall_vals),
        "mrr": avg_or_none(mrr_vals),
        "citation_doc_accuracy": avg_or_none(cit_doc_vals),
        "citation_page_accuracy": avg_or_none(cit_page_vals),
        "oos_precision": oos_precision,
        "oos_recall": oos_recall,
        "false_accept_count": fn_oos,
        "false_reject_count": fp_oos,
        "avg_faithfulness": avg_or_none(faithfulness_vals),
        "avg_relevance": avg_or_none(relevance_vals),
        "llm_judged_count": llm_judged_count,
        "manual_reviewed_count": manual_reviewed_count,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": compute_p95(latencies),
    }
