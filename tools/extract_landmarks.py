"""Extract MediaPipe hand landmarks from the local ISL image dataset.

Reads   isl_dataset/<source>/<LABEL>/*.jpg
Writes  landmark_data/isl_landmarks.npz

Each image becomes up to two hands of 21 (x, y, z) points in pixel units.
Images where MediaPipe finds no hand are counted and skipped.

    .venv\\Scripts\\python tools\\extract_landmarks.py
"""

from __future__ import annotations

import re
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from landmarks import MAX_HANDS, POINTS_PER_HAND, landmarks_to_pixels, select_hands  # noqa: E402

DATASET = ROOT / "isl_dataset"
OUTPUT = ROOT / "landmark_data" / "isl_landmarks.npz"
PART_SIZE = 10_000
_detector = None


def _init_worker() -> None:
    global _detector
    import mediapipe as mp

    _detector = mp.solutions.hands.Hands(
        static_image_mode=True,
        max_num_hands=MAX_HANDS,
        model_complexity=1,
        min_detection_confidence=0.5,
    )


def _process(job: tuple[str, str, str]) -> tuple[str, str, str, np.ndarray | None]:
    import cv2

    path, label, source = job
    image = cv2.imread(path)
    if image is None:
        return path, label, source, None
    height, width = image.shape[:2]
    result = _detector.process(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    if not result.multi_hand_landmarks:
        return path, label, source, None
    hands = select_hands([landmarks_to_pixels(h, width, height) for h in result.multi_hand_landmarks])
    points = np.full((MAX_HANDS, POINTS_PER_HAND, 3), np.nan, dtype=np.float32)
    for slot, hand in enumerate(hands):
        points[slot] = hand
    return path, label, source, points


def _file_index(path: Path) -> int:
    numbers = re.findall(r"\d+", path.stem)
    return int(numbers[-1]) if numbers else 0


def main() -> None:
    jobs = []
    for source_dir in sorted(p for p in DATASET.iterdir() if p.is_dir()):
        for label_dir in sorted(p for p in source_dir.iterdir() if p.is_dir()):
            for image in label_dir.glob("*.jpg"):
                jobs.append((str(image), label_dir.name, source_dir.name))
    print(f"{len(jobs)} images found", flush=True)

    jobs.sort()
    # Work in parts and save each one, so an interrupted run resumes where it stopped.
    parts_dir = OUTPUT.parent / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    with Pool(initializer=_init_worker) as pool:
        for start in range(0, len(jobs), PART_SIZE):
            part_file = parts_dir / f"part_{start // PART_SIZE:03d}.npz"
            if part_file.exists():
                print(f"  part {part_file.name} already done", flush=True)
                continue
            points, labels, sources, indices, missed = [], [], [], [], []
            for path, label, source, hand_points in pool.imap_unordered(
                _process, jobs[start : start + PART_SIZE], chunksize=64
            ):
                if hand_points is None:
                    missed.append(f"{source}/{label}")
                else:
                    points.append(hand_points)
                    labels.append(label)
                    sources.append(source)
                    indices.append(_file_index(Path(path)))
            np.savez_compressed(
                part_file,
                points=np.stack(points),
                labels=np.array(labels),
                sources=np.array(sources),
                indices=np.array(indices),
                missed=np.array(missed, dtype=str),
            )
            done = min(start + PART_SIZE, len(jobs))
            print(f"  {done}/{len(jobs)}  ({time.time() - started:.0f}s)", flush=True)

    parts = [np.load(p) for p in sorted(parts_dir.glob("part_*.npz"))]
    np.savez_compressed(
        OUTPUT,
        points=np.concatenate([p["points"] for p in parts]),
        labels=np.concatenate([p["labels"] for p in parts]),
        sources=np.concatenate([p["sources"] for p in parts]),
        indices=np.concatenate([p["indices"] for p in parts]),
    )
    total = sum(len(p["labels"]) for p in parts)
    missed: dict[str, int] = {}
    for part in parts:
        for key in part["missed"]:
            missed[str(key)] = missed.get(str(key), 0) + 1
    print(f"Saved {total} samples to {OUTPUT} in {time.time() - started:.0f}s")
    print(f"No hand found in {sum(missed.values())} images")
    for key, count in sorted(missed.items(), key=lambda item: -item[1])[:15]:
        print(f"  {key}: {count}")


if __name__ == "__main__":
    main()
