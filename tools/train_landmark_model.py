"""Train the SignBridge landmark classifier.

Reads   landmark_data/isl_landmarks.npz   (from tools/extract_landmarks.py)
Writes  landmark_model.npz                (loaded by backend.py, NumPy only)

Split: the dataset images are numbered in capture order, and neighbouring
frames look almost identical. A random split would let the model "see" the
test images during training, so for every source/letter the last 20% of the
numbered images is held out as the test set, and the 10% before that is used
for validation.

    .venv\\Scripts\\python tools\\train_landmark_model.py
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from landmarks import FEATURE_SIZE, LandmarkClassifier, hands_to_features, mirror_hands  # noqa: E402

DATA = ROOT / "landmark_data" / "isl_landmarks.npz"
OUTPUT = ROOT / "landmark_model.npz"
AUGMENTED_COPIES = 3
RNG = np.random.default_rng(42)


def to_hands(points: np.ndarray) -> list[np.ndarray]:
    return [hand for hand in points if not np.isnan(hand).any()]


def augment(hands: list[np.ndarray]) -> list[np.ndarray]:
    """Random rotation, scale, per-axis stretch, jitter and left/right mirror."""
    everything = np.concatenate(hands)
    center = everything.mean(axis=0)
    size = max(float(np.ptp(everything[:, :2], axis=0).max()), 1.0)
    angle = np.deg2rad(RNG.uniform(-15, 15))
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    stretch = RNG.uniform(0.9, 1.1, size=2)
    result = []
    for hand in hands:
        hand = hand - center
        hand[:, :2] = (hand[:, :2] @ rotation.T) * stretch
        hand += RNG.normal(0, 0.008 * size, size=hand.shape)
        result.append(hand + center)
    if RNG.random() < 0.5:
        result = mirror_hands(result)
    return result


def split_masks(labels, sources, indices):
    train = np.zeros(len(labels), bool)
    val = np.zeros(len(labels), bool)
    test = np.zeros(len(labels), bool)
    for source in np.unique(sources):
        for label in np.unique(labels):
            group = np.where((sources == source) & (labels == label))[0]
            if len(group) == 0:
                continue
            order = group[np.argsort(indices[group])]
            n = len(order)
            test_start, val_start = int(n * 0.8), int(n * 0.7)
            train[order[:val_start]] = True
            val[order[val_start:test_start]] = True
            test[order[test_start:]] = True
    return train, val, test


def featurize(points: np.ndarray, copies: int = 0) -> np.ndarray:
    rows = []
    for sample in points:
        hands = to_hands(sample)
        rows.append(hands_to_features(hands))
        rows.append(hands_to_features(mirror_hands(hands)))
        for _ in range(copies):
            rows.append(hands_to_features(augment(hands)))
    return np.asarray(rows, dtype=np.float32)


def repeat_labels(y: np.ndarray, copies: int) -> np.ndarray:
    return np.repeat(y, 2 + copies)


def main() -> None:
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import tensorflow as tf

    tf.keras.utils.set_random_seed(42)
    data = np.load(DATA)
    points, labels = data["points"], data["labels"]
    sources, indices = data["sources"], data["indices"]
    classes = np.array(sorted(np.unique(labels)))
    y = np.searchsorted(classes, labels)
    train, val, test = split_masks(labels, sources, indices)
    print(f"Samples: {len(y)}  train {train.sum()} | val {val.sum()} | test {test.sum()}")

    started = time.time()
    x_train = featurize(points[train], AUGMENTED_COPIES)
    y_train = repeat_labels(y[train], AUGMENTED_COPIES)
    # Validation/test use the original and mirrored versions (the live camera is mirrored).
    x_val, y_val = featurize(points[val]), repeat_labels(y[val], 0)
    x_test, y_test = featurize(points[test]), repeat_labels(y[test], 0)
    print(f"Features ready in {time.time() - started:.0f}s: train {x_train.shape}")

    mean = x_train.mean(axis=0)
    std = np.maximum(x_train.std(axis=0), 1e-3)
    norm = lambda x: (x - mean) / std  # noqa: E731

    model = tf.keras.Sequential([
        tf.keras.Input(shape=(FEATURE_SIZE,)),
        tf.keras.layers.Dense(256, activation="relu"),
        tf.keras.layers.Dropout(0.3),
        tf.keras.layers.Dense(128, activation="relu"),
        tf.keras.layers.Dropout(0.2),
        tf.keras.layers.Dense(len(classes)),
    ])
    model.compile(
        optimizer=tf.keras.optimizers.Adam(1e-3),
        loss=tf.keras.losses.SparseCategoricalCrossentropy(from_logits=True),
        metrics=["accuracy"],
    )
    model.fit(
        norm(x_train), y_train,
        validation_data=(norm(x_val), y_val),
        epochs=60, batch_size=256, verbose=2,
        callbacks=[
            tf.keras.callbacks.EarlyStopping(patience=6, restore_best_weights=True),
            tf.keras.callbacks.ReduceLROnPlateau(patience=3, factor=0.5),
        ],
    )

    dense = [layer for layer in model.layers if isinstance(layer, tf.keras.layers.Dense)]
    weights = {}
    for i, layer in enumerate(dense):
        kernel, bias = layer.get_weights()
        weights[f"W{i}"], weights[f"b{i}"] = kernel, bias
    np.savez(OUTPUT, mean=mean, std=std, classes=classes, **weights)

    # Evaluate with the exported NumPy model — exactly what the backend runs.
    classifier = LandmarkClassifier(OUTPUT)
    predicted = classifier.predict_proba(x_test).argmax(axis=1)
    test_sources = np.repeat(sources[test], 2)
    print(f"\nTest accuracy (held-out, NumPy model): {(predicted == y_test).mean() * 100:.2f}%")
    for source in np.unique(test_sources):
        mask = test_sources == source
        print(f"  {source}: {(predicted[mask] == y_test[mask]).mean() * 100:.2f}%  ({mask.sum()} samples)")

    confusion: dict[tuple[str, str], int] = {}
    for truth, guess in zip(y_test, predicted):
        if truth != guess:
            key = (classes[truth], classes[guess])
            confusion[key] = confusion.get(key, 0) + 1
    print("Most common mistakes (true -> predicted):")
    for (truth, guess), count in sorted(confusion.items(), key=lambda item: -item[1])[:10]:
        print(f"  {truth} -> {guess}: {count}")

    started = time.perf_counter()
    for row in x_test[:2000]:
        classifier.predict_proba(row)
    per_call = (time.perf_counter() - started) / 2000 * 1000
    print(f"\nSingle prediction time: {per_call:.3f} ms   model size: {OUTPUT.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
