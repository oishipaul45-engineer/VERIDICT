"""Shared chronological validation helpers for offline research models."""

import numpy as np
from sklearn.metrics import accuracy_score


def chronological_partitions(rows, fractions, dates=None):
    """Purge labels whose outcomes cross the next partition boundary."""
    if dates is None:
        dates = sorted({row["date"] for row in rows})
    a, b, c, d = [dates[min(len(dates) - 1, int(len(dates) * f))] for f in fractions]
    train = [r for r in rows if r["outcome"] < a]
    calibration = [r for r in rows if r["date"] >= a and r["outcome"] < b]
    validation = [r for r in rows if r["date"] >= b and r["outcome"] < c]
    test = [r for r in rows if r["date"] >= c and r["outcome"] <= d]
    return (a, b, c, d), (train, calibration, validation, test)


def chronological_tuple_partitions(rows, a, b, c, test_end=None):
    """Split tuple-based samples while purging labels crossing boundaries."""
    train = [row for row in rows if row[1] < a]
    calibration = [row for row in rows if row[0] >= a and row[1] < b]
    validation = [row for row in rows if row[0] >= b and row[1] < c]
    if test_end is None:
        test = [row for row in rows if row[0] >= c]
    else:
        test = [row for row in rows if row[0] >= c and row[1] <= test_end]
    return train, calibration, validation, test


def choose_confidence_threshold(y, probabilities):
    """Select a threshold from validation data with at least 25% coverage."""
    threshold, best = 0.5, -1
    for candidate in (0.5, 0.52, 0.55, 0.58, 0.6, 0.65):
        mask = np.maximum(probabilities, 1 - probabilities) >= candidate
        if np.mean(mask) < 0.25:
            continue
        accuracy = accuracy_score(y[mask], probabilities[mask] >= 0.5)
        if accuracy > best:
            best, threshold = accuracy, candidate
    return threshold
