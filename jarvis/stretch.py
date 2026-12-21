"""Streaming waveform similarity overlap-add for 24 kHz mono Pocket audio."""
import numpy as np


def stretch(frames, speed):
    if speed == 1:
        yield from frames
        return
    if not .8 <= speed <= 1.2:
        raise ValueError("Unsupported voice speed")

    # Match adjacent 20 ms overlaps within +/- 10 ms of the ideal source time.
    # Emit immediately on the first frame. Keep only the next search window.
    hop, radius = 480, 240
    fade = np.arange(hop, dtype=np.float32) / hop
    samples = np.empty(0, dtype=np.float32)
    read = written = base = 0
    tail = None

    def ready(final):
        nonlocal written, tail
        limit = round(read / speed)
        while written < limit:
            center = round(written * speed) - base
            if not final and len(samples) < center + 2*hop + (radius if written else 0):
                break
            start = 0
            if tail is not None:
                lo = max(0, center - radius)
                hi = min(len(samples) - 2*hop, center + radius)
                region = samples[lo:hi + hop]
                energy = np.cumsum(np.r_[0., region.astype(float)**2])
                scores = np.correlate(region, tail, "valid") / np.sqrt(
                    (energy[hop:] - energy[:-hop] + 1e-10) * (tail @ tail + 1e-10))
                scores -= .002 * np.abs(np.arange(lo, hi+1) - center) / radius
                start = lo + int(scores.argmax())
            block = samples[start:start+hop]
            if tail is not None:
                block = tail + fade * (block - tail)
            tail = samples[start+hop:start+2*hop].copy()
            n = min(hop, limit-written)
            written += n
            yield block[:n]

    for frame in frames:
        samples = np.concatenate((samples, frame))
        read += len(frame)
        # Batch the hops from one input frame to keep pipe writes inexpensive.
        pieces = list(ready(False))
        if pieces:
            yield np.concatenate(pieces)
        keep = max(base, round(written*speed) - radius)
        samples = samples[keep-base:]
        base = keep
    if read:
        samples = np.pad(samples, (0, 2*hop + radius))
        yield from ready(True)
