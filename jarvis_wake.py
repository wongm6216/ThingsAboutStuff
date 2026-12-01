"""Local wake phrase shared by the Realtime and offline controllers."""

import re
import time


FOLLOW_UP_SECONDS = 8
WAKE_WORD = re.compile(
    r"^(?:(?:uh|um)\s+)*"
    r"(?:(?:hey|hi|okay|ok|hay)\s+)?(?:jar\s?(?:vis|viss|ves|vice)|jervis)\b[\s,]*"
)


class WakeGate:
    def __init__(self):
        self.deadline = 0.0

    def armed(self):
        return time.monotonic() < self.deadline

    def arm(self):
        self.deadline = time.monotonic() + FOLLOW_UP_SECONDS

    def command(self, transcript, started_while_armed=False):
        """Return command text, an empty string for wake alone, or None for chatter."""
        heard = transcript.lower().strip()
        if not heard:
            return None

        match = WAKE_WORD.match(heard)
        if match:
            command = heard[match.end():].strip()
            if command and command != "please":
                self.deadline = 0.0
                return command
            self.arm()
            return ""

        if self.armed() or started_while_armed:
            self.deadline = 0.0
            return heard
        return None
