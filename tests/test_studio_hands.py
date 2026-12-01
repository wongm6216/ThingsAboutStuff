import unittest
from types import SimpleNamespace as Sample

from studio_hands import HandTracker


def detection(x, label, pinched=False):
    hand = [Sample(x=x, y=.45, z=0) for _ in range(21)]
    hand[0].y = .65
    hand[8].y = hand[4].y = .25
    hand[4].x = x if pinched else x - .10
    pose = "None" if pinched else "Open_Palm"
    return hand, [Sample(category_name=label, score=.95)], [Sample(category_name=pose, score=.9)]


class HandTrackerTest(unittest.TestCase):
    def setUp(self):
        self.tracker = HandTracker()
        self.now = 0

    def frame(self, *detections):
        self.now += .04
        result = Sample(hand_landmarks=[d[0] for d in detections],
                        handedness=[d[1] for d in detections],
                        gestures=[d[2] for d in detections])
        return self.tracker.update(result, 640, 480, self.now)

    def test_pens_follow_hands_across_crossing_and_reordered_detections(self):
        for frame in range(17):
            x = .26 + .03 * frame
            a, b = detection(x, "Left", True), detection(1-x, "Right")
            first, second = self.frame(*((a, b) if frame % 2 else (b, a)))
            if frame:
                self.assertEqual((first.state, second.state), ("DOWN", "PALM"))
        self.assertGreater(first.x, second.x)

    def test_missing_hand_lifts_and_returns_to_its_color(self):
        a, b = detection(.25, "Left", True), detection(.68, "Left", True)
        self.frame(a, b)
        self.assertEqual([p.state for p in self.frame(b, a)], ["DOWN", "DOWN"])
        first, second = self.frame(b)
        self.assertFalse(first.visible)
        self.assertEqual((first.state, second.state), ("UP", "DOWN"))
        first, second = self.frame(b, a)
        self.assertEqual((first.state, second.state), ("UP", "DOWN"))
        self.assertEqual([p.state for p in self.frame(a, b)], ["DOWN", "DOWN"])

    def test_second_pen_draws_after_first_leaves(self):
        a, b = detection(.3, "Left"), detection(.7, "Right", True)
        self.frame(a, b)
        hands = self.frame(b)
        self.assertEqual(self.tracker.packet(hands, 440, 128, 45),
                         b"H,440,128,0,0,45,700,250,D,UP\n")
        self.assertTrue(all(not p.visible and p.state == "UP" for p in self.frame()))
