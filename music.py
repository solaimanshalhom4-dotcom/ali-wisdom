"""Generate a calm ambient pad (no external files, no copyright)."""
import numpy as np, wave

SR = 44100


def _tone(freq, dur, amp=1.0):
    t = np.arange(int(SR * dur)) / SR
    # soft pad: fundamental + gentle harmonics, slight detune for warmth
    sig = (np.sin(2 * np.pi * freq * t) + 0.5 * np.sin(2 * np.pi * 2 * freq * t * 1.001)
           + 0.25 * np.sin(2 * np.pi * 3 * freq * t * 0.999) + 0.12 * np.sin(2 * np.pi * 4 * freq * t))
    # slow vibrato-like swell
    sig *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.2 * t + freq)
    return amp * sig


def _env(n, attack, release):
    e = np.ones(n)
    a, r = int(SR * attack), int(SR * release)
    e[:a] = np.linspace(0, 1, a) ** 2
    e[-r:] = np.linspace(1, 0, r) ** 2
    return e


def make(path, seconds=11.0):
    # Dm - Bb - F - C style progression (Hz), slow, 2.75 s per chord with overlap
    chords = [(146.83, 220.00, 293.66), (116.54, 233.08, 293.66),
              (174.61, 220.00, 261.63), (130.81, 196.00, 261.63)]
    n = int(SR * seconds)
    out = np.zeros(n)
    step = seconds / len(chords)
    for i, ch in enumerate(chords):
        dur = step + 1.5
        seg = sum(_tone(f, dur, 1.0) for f in ch) / len(ch)
        seg *= _env(len(seg), 1.2, 1.5)
        s0 = int(i * step * SR)
        e0 = min(n, s0 + len(seg))
        out[s0:e0] += seg[: e0 - s0]
    # deep drone
    drone = _tone(73.42, seconds, 0.6)
    out += drone * 0.5
    # simple reverb: a few decaying echoes
    rev = out.copy()
    for d, g in ((0.23, 0.45), (0.41, 0.35), (0.67, 0.25), (0.97, 0.15)):
        k = int(d * SR)
        rev[k:] += out[:-k] * g
    out = rev
    out *= _env(n, 1.5, 2.0)
    out = out / np.max(np.abs(out)) * 0.6
    pcm = (out * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())


if __name__ == "__main__":
    make("music.wav")
