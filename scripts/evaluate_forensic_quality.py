"""Compare rótulos externos e predições exportadas por identificador de caso."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path


def evaluate(labels, predictions):
    if not labels:
        raise ValueError("O conjunto rotulado deve conter casos.")
    unexpected = sorted(set(predictions) - set(labels))
    statuses = {"match", "mismatch", "observed_mismatch", "inconclusive", "not_applicable"}
    if set(labels.values()) - statuses or set(predictions.values()) - statuses:
        raise ValueError("Há estados financeiros fora do domínio.")
    outcomes = Counter()
    matrix = Counter()
    errors = []
    for case_id, expected in sorted(labels.items()):
        actual = predictions.get(case_id, "missing")
        outcomes[actual] += 1
        matrix[expected == "observed_mismatch", actual == "observed_mismatch"] += 1
        if actual != expected:
            errors.append({"case": case_id, "expected": expected, "actual": actual})
    tp, fp, fn, tn = (matrix[key] for key in ((True, True), (False, True), (True, False), (False, False)))
    return {
        "cases": len(labels),
        "true_positives": tp, "false_positives": fp, "false_negatives": fn, "true_negatives": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "decision_coverage": sum(outcomes[state] for state in ("match", "mismatch", "observed_mismatch")) / len(labels),
        "missing_predictions": outcomes["missing"], "unlabeled_predictions": unexpected,
        "outcomes": dict(outcomes), "status_errors": errors,
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path, help="Objeto JSON com ID do caso e estado de referência.")
    parser.add_argument("predictions", type=Path, help="Objeto JSON com ID do caso e estado produzido.")
    args = parser.parse_args()
    result = evaluate(json.loads(args.labels.read_text(encoding="utf-8")),
                      json.loads(args.predictions.read_text(encoding="utf-8")))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(bool(result["status_errors"] or result["unlabeled_predictions"]))
