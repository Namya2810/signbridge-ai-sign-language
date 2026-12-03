import unittest

import numpy as np

from landmarks import FEATURE_SIZE, hands_to_features, mirror_hands


def fake_hand(offset_x: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    hand = rng.uniform(0, 100, size=(21, 3)).astype(np.float32)
    hand[:, 0] += offset_x
    return hand


class LandmarkFeatureTests(unittest.TestCase):
    def test_feature_size_and_presence_flags(self):
        self.assertEqual(hands_to_features([]).shape, (FEATURE_SIZE,))
        self.assertTrue(np.all(hands_to_features([]) == 0))
        one = hands_to_features([fake_hand(0, 1)])
        two = hands_to_features([fake_hand(0, 1), fake_hand(300, 2)])
        self.assertEqual(one[-2:].tolist(), [1.0, 0.0])
        self.assertEqual(two[-2:].tolist(), [1.0, 1.0])

    def test_hand_order_does_not_matter(self):
        left, right = fake_hand(0, 1), fake_hand(300, 2)
        np.testing.assert_allclose(
            hands_to_features([left, right]), hands_to_features([right, left])
        )

    def test_position_and_size_do_not_matter(self):
        hands = [fake_hand(0, 1), fake_hand(300, 2)]
        moved = [hand * 2.5 + np.array([40, -25, 7], dtype=np.float32) for hand in hands]
        np.testing.assert_allclose(
            hands_to_features(hands), hands_to_features(moved), atol=1e-5
        )

    def test_mirroring_twice_returns_original(self):
        hands = [fake_hand(0, 1), fake_hand(300, 2)]
        np.testing.assert_allclose(
            hands_to_features(mirror_hands(mirror_hands(hands))), hands_to_features(hands)
        )

    def test_extra_hands_keep_the_two_largest(self):
        small = fake_hand(600, 3) * 0.1
        hands = [fake_hand(0, 1), fake_hand(300, 2)]
        np.testing.assert_allclose(hands_to_features(hands + [small]), hands_to_features(hands))


if __name__ == "__main__":
    unittest.main()
