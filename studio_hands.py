"""Track two independent air pens across camera frames."""

from dataclasses import dataclass
from itertools import permutations
import math


class AirPen:
    """Turn MediaPipe's thumb/index geometry into a stable pen signal."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.point = None
        self.down = False
        self.contact_frames = 0
        self.release_frames = 0

    def update(self, hand, width, height):
        thumb, tip, wrist, palm = hand[4], hand[8], hand[0], hand[9]
        palm_size = math.hypot((palm.x-wrist.x)*width, (palm.y-wrist.y)*height)
        gap = math.hypot((tip.x-thumb.x)*width, (tip.y-thumb.y)*height,
                         (tip.z-thumb.z)*width)
        ratio = gap / max(1, palm_size)
        was_down = self.down
        if self.down:
            self.release_frames = self.release_frames + 1 if ratio >= .30 or palm_size < 15 else 0
            if self.release_frames == 1:
                return (*self.point, True)
            if self.release_frames >= 2:
                self.down = False
                self.contact_frames = 0
        else:
            self.release_frames = 0
            self.contact_frames = self.contact_frames + 1 if ratio <= .19 and palm_size >= 15 else 0
            self.down = self.contact_frames >= 2

        target = (tip.x, tip.y)
        if self.point is None or (self.down and not was_down):
            self.point = target
        else:
            old_x, old_y = self.point
            dx, dy = target[0]-old_x, target[1]-old_y
            # Smooth tiny movements and catch up quickly on longer strokes.
            speed = math.hypot(dx, dy)
            if speed > .20:
                self.down = False
                self.contact_frames = 0
                self.point = target
            else:
                gain = min(.85, .22 + 12*speed)
                self.point = (old_x+gain*dx, old_y+gain*dy)
        return (*self.point, self.down)


@dataclass(frozen=True)
class HandSample:
    x: int = 0
    y: int = 0
    state: str = "UP"
    palm_y: float = 0
    visible: bool = False


class HandTrack:
    def __init__(self):
        self.pen = AirPen()
        self.center = (0, 0)
        self.velocity = (0, 0)
        self.label = None
        self.last_seen = -math.inf

    def cost(self, center, label, now):
        age = now - self.last_seen
        if age > .75:
            return .45  # A free pen is preferable to an implausible match.
        horizon = min(age, .15)
        dx = center[0] - self.center[0] - self.velocity[0] * horizon
        dy = center[1] - self.center[1] - self.velocity[1] * horizon
        mismatch = .18 if label and self.label and label != self.label else 0
        return math.hypot(dx, dy) + mismatch

    def observe(self, hand, center, label, poses, width, height, now):
        age = now - self.last_seen
        if age > .25 or math.dist(self.center, center) > .30:
            self.pen.reset()
            self.velocity = (0, 0)
            self.label = None
        elif age > 0:
            self.velocity = tuple(.5 * v + .5 * (new - old) / age
                                  for v, new, old in zip(self.velocity, center, self.center))
        self.center = center
        self.last_seen = now
        self.label = label or self.label
        x, y, down = self.pen.update(hand, width, height)
        state = "UP"
        if down:
            state = "DOWN"
        elif poses and poses[0].category_name == "Open_Palm" and poses[0].score >= .6:
            state = "PALM"
        return HandSample(round(1000 * max(0, min(1, x))), round(1000 * max(0, min(1, y))),
                          state, center[1], True)


class HandTracker:
    def __init__(self):
        self.tracks = (HandTrack(), HandTrack())

    def update(self, result, width, height, now):
        detections = []
        for i, hand in enumerate(result.hand_landmarks[:2]):
            center = (sum(hand[j].x for j in (5, 9, 13, 17)) / 4,
                      sum(hand[j].y for j in (5, 9, 13, 17)) / 4)
            labels = result.handedness[i] if i < len(result.handedness) else []
            label = labels[0].category_name if labels and labels[0].score >= .7 else None
            poses = result.gestures[i] if i < len(result.gestures) else []
            detections.append((center, label, hand, poses))
        # Sorting only breaks ties when pens are new. Motion and handedness
        # match existing tracks even when MediaPipe reverses detection order.
        detections.sort(key=lambda item: item[0][0])

        def cost(slots):
            return sum(self.tracks[slot].cost(center, label, now)
                       for slot, (center, label, _, _) in zip(slots, detections))

        slots = min(permutations(range(2), len(detections)), key=cost)
        samples = [HandSample(), HandSample()]
        for slot, (center, label, hand, poses) in zip(slots, detections):
            samples[slot] = self.tracks[slot].observe(hand, center, label, poses, width, height, now)
        for slot, track in enumerate(self.tracks):
            if not samples[slot].visible:
                track.pen.reset()  # Keep identity briefly, but lift ink immediately.
        return samples

    @staticmethod
    def packet(hands, pitch, brightness, level):
        first, second = hands
        # Older boards read the first five numbers and the final pen state.
        return (f"H,{pitch},{brightness},{first.x},{first.y},{level},"
                f"{second.x},{second.y},{second.state[0]},{first.state}\n").encode("ascii")


def preview_color(rgb565):
    return ((rgb565 & 31) * 255 // 31, ((rgb565 >> 5) & 63) * 255 // 63,
            (rgb565 >> 11) * 255 // 31)
