"""Standalone, bounded numerical experiment. Receives data only, never evaluated code."""

import json
import math
import statistics
import sys


def evaluate(values, windows):
    start = max(windows)
    test = values[start:]
    baseline = [values[i - 1] for i in range(start, len(values))]
    errors = [abs(y - x) for y, x in zip(test, baseline, strict=True)]
    comparisons = []
    for window in windows:
        predictions = [statistics.fmean(values[i - window : i]) for i in range(start, len(values))]
        differences = [abs(y - x) - error for y, x, error in zip(test, predictions, errors, strict=True)]
        delta = statistics.fmean(differences)
        margin = 1.96 * statistics.stdev(differences) / math.sqrt(len(test))
        comparisons.append(
            {
                "window": window,
                "mae": statistics.fmean(errors) + delta,
                "delta": delta,
                "approximate_interval": [delta - margin, delta + margin],
            }
        )
    return {
        "baseline_mae": statistics.fmean(errors),
        "test_count": len(test),
        "comparisons": comparisons,
        "interpretation": "Lower mean absolute error is better. Negative differences favor the moving average. "
        "Intervals assume independent errors and may be optimistic for time series.",
    }


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (16, 16))
    request = json.load(sys.stdin)
    print(json.dumps(evaluate(request["values"], request["windows"]), allow_nan=False))
