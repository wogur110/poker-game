"""Procedurally synthesized sound effects - no external assets needed."""
from __future__ import annotations

import array
import math
import random

import pygame

SAMPLE_RATE = 22050
_sounds: dict = {}
enabled = True


def _to_sound(samples: list[float]) -> pygame.mixer.Sound:
    buf = array.array("h", (max(-32767, min(32767, int(s * 32767))) for s in samples))
    return pygame.mixer.Sound(buffer=buf.tobytes())


def _tone(freq, dur, vol=0.4, attack=0.005, shape="sine"):
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = min(1.0, t / attack) * (1 - i / n) ** 1.6
        ph = 2 * math.pi * freq * t
        if shape == "sine":
            v = math.sin(ph)
        elif shape == "tri":
            v = 2 / math.pi * math.asin(math.sin(ph))
        else:
            v = 1.0 if math.sin(ph) > 0 else -1.0
        out.append(v * env * vol)
    return out


def _noise(dur, vol=0.3, lowpass=0.3):
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(7)
    out, prev = [], 0.0
    for i in range(n):
        prev = prev * (1 - lowpass) + rng.uniform(-1, 1) * lowpass
        env = (1 - i / n) ** 2
        out.append(prev * env * vol)
    return out


def _mix(*parts):
    out = []
    for offset, samples in parts:
        start = int(SAMPLE_RATE * offset)
        if len(out) < start + len(samples):
            out.extend([0.0] * (start + len(samples) - len(out)))
        for i, s in enumerate(samples):
            out[start + i] += s
    return out


def init():
    """Build all sounds once. Safe to call without audio device (silently disables)."""
    global enabled
    try:
        pygame.mixer.pre_init(SAMPLE_RATE, -16, 1, 512)
        pygame.mixer.init()
    except pygame.error:
        enabled = False
        return
    _sounds["click"] = _to_sound(_tone(900, 0.04, 0.25))
    _sounds["deal"] = _to_sound(_noise(0.10, 0.35, 0.55))
    _sounds["flip"] = _to_sound(_mix((0, _noise(0.06, 0.3, 0.5)),
                                     (0.03, _tone(620, 0.05, 0.15))))
    _sounds["chips"] = _to_sound(_mix((0, _tone(1500, 0.03, 0.2)),
                                      (0.05, _tone(1800, 0.04, 0.22)),
                                      (0.09, _tone(1300, 0.03, 0.15))))
    _sounds["check"] = _to_sound(_mix((0, _tone(220, 0.05, 0.4, shape="tri")),
                                      (0.07, _tone(220, 0.05, 0.3, shape="tri"))))
    _sounds["fold"] = _to_sound(_noise(0.12, 0.2, 0.25))
    _sounds["allin"] = _to_sound(_mix((0, _tone(330, 0.12, 0.3)),
                                      (0.12, _tone(440, 0.18, 0.32))))
    _sounds["win"] = _to_sound(_mix((0.00, _tone(523, 0.12, 0.3)),
                                    (0.10, _tone(659, 0.12, 0.3)),
                                    (0.20, _tone(784, 0.22, 0.32))))
    _sounds["alert"] = _to_sound(_mix((0, _tone(880, 0.07, 0.18)),
                                      (0.08, _tone(1108, 0.10, 0.18))))
    _sounds["lose"] = _to_sound(_mix((0, _tone(330, 0.15, 0.25)),
                                     (0.14, _tone(247, 0.25, 0.25))))


def play(name: str):
    if enabled and name in _sounds:
        try:
            _sounds[name].play()
        except pygame.error:
            pass
