"""Convert the shield's 16 kHz mono PCM to Studio's input rate."""

import numpy as np


def studio_pcm(raw, rate):
    samples = np.frombuffer(raw, dtype='<i2').astype(np.float32)
    samples -= samples.mean()
    if rate == 24000:
        positions = np.arange(samples.size * 3 // 2) * (2 / 3)
        samples = np.interp(positions, np.arange(samples.size), samples)
    elif rate != 16000:
        raise ValueError('Studio microphone rate must be 16000 or 24000 Hz')
    return np.rint(samples).clip(-32768, 32767).astype('<i2').tobytes()
