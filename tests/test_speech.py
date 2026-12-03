import unittest

import numpy as np

from speech import BLOCK, SpeechSegmenter


def block(level: float) -> np.ndarray:
    rng = np.random.default_rng(0)
    return (rng.standard_normal(BLOCK) * level).astype(np.float32)


class SpeechSegmenterTests(unittest.TestCase):
    def feed(self, segmenter, level, seconds):
        results = []
        for _ in range(int(round(seconds * 10))):
            out = segmenter.push(block(level))
            if out is not None:
                results.append(out)
        return results

    def test_sentence_is_returned_after_silence(self):
        seg = SpeechSegmenter()
        self.assertEqual(self.feed(seg, 0.002, 1.0), [])
        self.assertEqual(self.feed(seg, 0.1, 1.5), [])
        self.assertTrue(seg.in_speech)
        results = self.feed(seg, 0.002, 1.0)
        self.assertEqual(len(results), 1)
        # pre-roll + speech + the silence that ended it
        self.assertGreaterEqual(results[0].size / 16_000, 1.5 + 0.8)

    def test_short_click_is_ignored(self):
        seg = SpeechSegmenter()
        self.feed(seg, 0.002, 1.0)
        self.feed(seg, 0.1, 0.1)
        self.assertEqual(self.feed(seg, 0.002, 1.0), [])

    def test_long_speech_is_split(self):
        seg = SpeechSegmenter(max_utterance=3.0)
        self.feed(seg, 0.002, 1.0)
        self.assertEqual(len(self.feed(seg, 0.1, 7.0)), 2)

    def test_background_noise_raises_threshold(self):
        seg = SpeechSegmenter()
        self.feed(seg, 0.02, 5.0)  # a noisy room (fan, traffic)
        self.assertGreater(seg.threshold(), 0.02)
        self.assertEqual(self.feed(seg, 0.025, 2.0), [])
        self.assertFalse(seg.in_speech)


if __name__ == "__main__":
    unittest.main()
