"""
CLI Runner for Same-Dataset 2-Model Multi-Domain Benchmark:
Baseline Gốc (Standard Fixed-Chunk BM25 RAG) vs Mô hình Cải tiến (WaveCMS-R³ + SA-CMS + Mondrian).

Usage:
    python scripts/benchmark_multidomain_2models.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    except Exception:
        pass

from src.evaluation.same_dataset_2model_benchmark import (
    DEFAULT_OUTPUT_PATH,
    run_same_dataset_2model_benchmark,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 2-Model Same-Dataset Multi-Domain Benchmark")
    parser.add_argument("--dataset", default="all", help="all | squad_v2 | qasper | sciq | pubmedqa | arxiv | wikipedia_vi")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    args = parser.parse_args()

    res = run_same_dataset_2model_benchmark(
        dataset=args.dataset,
        save_path=Path(args.output),
    )
    if not res.get("success"):
        print("[ERROR]", res.get("error"))
        return 1

    m1 = res["model_1_baseline"]
    m2 = res["model_2_upgraded"]
    st = res["statistical_tests"]
    print(f"Executed in {res['total_runtime_ms']} ms on {res['dataset_info']['test_queries']} held-out test queries.")
    print(f"Model 1 (Baseline): Overall={m1['overall_accuracy_pct']}% | Ans={m1['answerable_accuracy_pct']}% | Refusal={m1['unanswerable_refusal_pct']}% | FAR={m1['hallucination_rate_pct']}% | F1={m1['mean_token_f1_pct']}%")
    print(f"Model 2 (Upgraded): Overall={m2['overall_accuracy_pct']}% | Ans={m2['answerable_accuracy_pct']}% | Refusal={m2['unanswerable_refusal_pct']}% | FAR={m2['hallucination_rate_pct']}% | F1={m2['mean_token_f1_pct']}%")
    print(f"Improvement: {st['improvement_abs_pct']:+.2f}% ({st['p_value_formatted']}, Cohen d={st['cohen_d']})")
    print("\nBreakdown by Dataset:")
    for src, row in res["by_dataset"].items():
        s1 = row["model_1_baseline"]["overall_accuracy_pct"]
        s2 = row["model_2_upgraded"]["overall_accuracy_pct"]
        print(f"  - {src:14s} ({row['test_queries']:3d} q): Base={s1:6.2f}% -> Upgraded={s2:6.2f}% (Delta={row['accuracy_delta_pct']:+.2f}%, {row['p_value_formatted']})")
    print(f"\nSaved JSON to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
