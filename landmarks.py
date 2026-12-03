"""Hand-landmark features for the SignBridge landmark classifier.

Many ISL alphabet signs use two hands, so features describe up to two hands:

* hands are ordered left-to-right on screen, which stays stable when a camera
  feed is mirrored (MediaPipe's left/right label does not);
* a "global" block places both hands in one shared frame, so the model sees
  where the hands are relative to each other;
* a "local" block describes each hand's own shape, independent of its position
  and size in the picture;
* two presence flags say whether each hand slot is filled.

The same function is used for training and live prediction, so the features
always match. Only NumPy is needed here.
"""

from __future__ import annotations

import numpy as np

POINTS_PER_HAND = 21
MAX_HANDS = 2
FEATURE_SIZE = MAX_HANDS * POINTS_PER_HAND * 3 * 2 + MAX_HANDS  # 254


def landmarks_to_pixels(hand_landmarks, width: int, height: int) -> np.ndarray:
    """Convert one MediaPipe hand to a (21, 3) array in pixel units.

    MediaPipe normalizes x by width and y by height, which distorts shapes on a
    non-square image. z uses roughly the same scale as x.
    """
    return np.array(
        [[p.x * width, p.y * height, p.z * width] for p in hand_landmarks.landmark],
        dtype=np.float32,
    )


def select_hands(hands: list[np.ndarray]) -> list[np.ndarray]:
    """Keep at most two hands (the largest ones), ordered left-to-right."""
    hands = [np.asarray(h, dtype=np.float32) for h in hands if h is not None]
    if len(hands) > MAX_HANDS:
        hands.sort(key=lambda h: np.ptp(h[:, 0]) * np.ptp(h[:, 1]), reverse=True)
        hands = hands[:MAX_HANDS]
    hands.sort(key=lambda h: float(h[:, 0].mean()))
    return hands


def hands_to_features(hands: list[np.ndarray]) -> np.ndarray:
    """Build the fixed-length feature vector from up to two (21, 3) hands."""
    hands = select_hands(hands)
    global_block = np.zeros((MAX_HANDS, POINTS_PER_HAND, 3), dtype=np.float32)
    local_block = np.zeros((MAX_HANDS, POINTS_PER_HAND, 3), dtype=np.float32)
    present = np.zeros(MAX_HANDS, dtype=np.float32)
    if not hands:
        return np.concatenate([global_block.ravel(), local_block.ravel(), present])

    # One hand goes in the slot on its side of the screen, so a single right
    # hand is never confused with the left hand of a two-handed sign.
    if len(hands) == 1:
        slots = [0]
    else:
        slots = [0, 1]

    everything = np.concatenate(hands, axis=0)
    mins, maxs = everything[:, :2].min(axis=0), everything[:, :2].max(axis=0)
    center = np.append((mins + maxs) / 2, everything[:, 2].mean())
    scale = max(float((maxs - mins).max()), 1e-6)

    for slot, hand in zip(slots, hands):
        global_block[slot] = (hand - center) / scale
        wrist = hand[0]
        own_scale = max(float(np.ptp(hand[:, :2], axis=0).max()), 1e-6)
        local_block[slot] = (hand - wrist) / own_scale
        present[slot] = 1.0

    return np.concatenate([global_block.ravel(), local_block.ravel(), present])


def mirror_hands(hands: list[np.ndarray]) -> list[np.ndarray]:
    """Flip hands left/right (used for augmentation and mirrored cameras)."""
    flipped = []
    for hand in hands:
        hand = np.array(hand, dtype=np.float32, copy=True)
        hand[:, 0] = -hand[:, 0]
        flipped.append(hand)
    return flipped


class LandmarkClassifier:
    """Small MLP that runs with plain NumPy (no TensorFlow at prediction time).

    Weights come from ``tools/train_landmark_model.py`` as an ``.npz`` file
    holding ``mean``, ``std``, ``classes`` and the layer matrices ``W0, b0, ...``.
    """

    def __init__(self, path) -> None:
        data = np.load(path, allow_pickle=False)
        self.mean = data["mean"].astype(np.float32)
        self.std = data["std"].astype(np.float32)
        self.classes = [str(c) for c in data["classes"]]
        self.layers = []
        index = 0
        while f"W{index}" in data:
            self.layers.append((data[f"W{index}"].astype(np.float32), data[f"b{index}"].astype(np.float32)))
            index += 1
        if not self.layers or self.layers[0][0].shape[0] != FEATURE_SIZE:
            raise ValueError("Landmark model does not match the feature size")
        if self.layers[-1][0].shape[1] != len(self.classes):
            raise ValueError("Landmark model outputs do not match its classes")

    def predict_proba(self, features: np.ndarray) -> np.ndarray:
        x = (np.atleast_2d(features).astype(np.float32) - self.mean) / self.std
        for index, (weights, bias) in enumerate(self.layers):
            x = x @ weights + bias
            if index < len(self.layers) - 1:
                x = np.maximum(x, 0.0)
        x -= x.max(axis=1, keepdims=True)
        np.exp(x, out=x)
        x /= x.sum(axis=1, keepdims=True)
        return x
