"""Procedural sky, optical shadow and accretion-flow layers. Stylized lensing, not a GR solver."""

import os
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

work = Path(os.environ["W"])
rng = np.random.default_rng(9017)


def noise(shape, bins):
    y, x = shape
    grid = rng.normal(size=(bins, int(bins * x / y))).astype("f")
    return ndi.zoom(grid, (y / bins, x / grid.shape[1]), order=3)


def clamp(x):
    return np.clip(x, 0, 1)


def rgba(a):
    return np.uint8(np.clip(a + 0.5, 0, 255))


def sky():
    h, w = 1488, 2640
    y, x = np.mgrid[:h, :w].astype("f")
    x /= w
    y /= h
    f = sum(noise(x.shape, 5 * 2**i) * (0.75**i) for i in range(8))
    m = sum(noise(x.shape, 9 * 2**i) * (0.76**i) for i in range(7))
    belt = y + 0.59 * x - 0.70 + 0.082 * np.sin(x * 6) + f * 0.04
    mist = np.exp(-5.8 * abs(belt)) * (0.57 + 0.33 * m + 0.11 * f)
    mist = clamp(mist)
    hue = clamp(x * 1.9 - 0.48 + 0.17 * m)
    a = np.zeros((h, w, 3), "f")
    a[:] = [3, 7, 19]
    a += np.exp(-((y + x * 0.5 - 0.64) ** 2) / 0.13)[:, :, None] * [4, 9, 19]
    a += mist[:, :, None] * (
        (1 - hue[:, :, None]) * [12, 67, 91] + hue[:, :, None] * [99, 43, 69]
    )
    a += np.power(mist[:, :, None], 5) * [33, 31, 14]
    a += np.exp(-8 * abs(y - 0.45 - x * 0.4))[:, :, None] * [6, 8, 17]
    a *= 1.0 - 0.36 * clamp((x - 0.5) ** 2 * 2 + (y - 0.54) ** 2 * 1.9)[:, :, None]
    dust = np.zeros_like(a)
    N = 19550
    sy, sx = rng.integers(6, h - 6, N), rng.integers(6, w - 6, N)
    brightness = np.exp(rng.uniform(2.7, 5.58, N)) * (0.45 + mist[sy, sx])
    colors = np.float32(
        [[0.58, 0.8, 1], [1, 0.77, 0.47], [0.84, 0.95, 1], [0.62, 0.87, 1]]
    )[rng.integers(4, size=N)]
    dust[sy, sx] = colors * brightness[:, None]
    a += dust * 0.65 + ndi.gaussian_filter(dust, (0.72, 0.72, 0)) * 1.6
    dust.fill(0)
    for i in range(314):
        j, k = rng.integers(10, h - 10), rng.integers(10, w - 10)
        dust[j, k] = rng.uniform(350, 2200) * colors[i]
    a += (
        ndi.gaussian_filter(dust, (0.9, 0.9, 0))
        + ndi.gaussian_filter(dust, (4, 4, 0)) * 1.4
    )
    a += rng.normal(size=x.shape)[:, :, None] * 0.85
    Image.fromarray(rgba(a)).save(work / "sky.png")


def disk():
    h, w = 1690, 3000
    y, x = np.mgrid[:h, :w].astype("f")
    x = (x - w / 2) / 398
    y = (y - h / 2) / 398
    r = np.hypot(x, y)
    angle = np.arctan2(y, x)
    # Behind the hole the far side of the disk rises into a lensed arch.
    f = np.zeros_like(x)
    for orient in (-1, 1):
        Y = y * orient
        c = 0.33 if orient < 0 else 0.135
        R = np.sqrt((x * 0.79) ** 2 + Y**2)
        q = R - 1.04
        density = np.exp(-np.abs(q - 0.11) / c) * (q > -0.075) * clamp(Y / 0.27)
        density *= clamp((r - 0.96) * 17) * (0.95 if orient == -1 else 0.49)
        u = (
            q * 110
            + 0.6 * np.sin(angle * 7 + q * 53)
            + 0.5 * np.cos(angle * 13 - q * 80)
        )
        f += density * (
            0.77
            + 0.16 * np.sin(u * 1.65)
            + 0.09 * np.cos(u * 3.74)
            + 0.06 * np.sin(u * 7.91)
        )
    # Foreshortened inner front rim. Flow filaments are correlated in radius and azimuth.
    v = y - 0.085 * np.exp(-(x**2) * 0.72)
    q = np.hypot(x, v * 5.15)
    ph = np.arctan2(v * 5.15, x)
    tx = q * 90 + 1.2 * np.sin(3 * ph + q * 9) + 0.75 * np.sin(ph * 5 - q * 16)
    pattern = (
        0.84
        + 0.16 * np.sin(tx)
        + 0.17 * np.cos(tx * 0.24)
        + 0.09 * np.sin(2.65 * tx)
        + 0.07 * np.cos(5.83 * tx)
    )
    cloud = noise(x.shape, 46) + 0.68 * noise(x.shape, 124) + 0.46 * noise(x.shape, 300)
    plane = (
        clamp((q - 1.08) * 6) * np.exp(-0.89 * abs(q - 1.55)) * clamp((3.83 - q) * 1.25)
    )
    plane *= (0.10 * clamp((r - 1) * 8) + 0.90 * clamp(v * 38 + 0.5)) * (
        0.94 + 0.1 * cloud
    )
    f += plane * pattern * 1.5
    f += 0.6 * np.exp(-abs(v - 0.32) * 14 - abs(x) * 0.64)
    f *= clamp((3.76 - abs(x)) * 0.95) * clamp((2.11 - abs(y)) * 2)
    f *= 1 - 0.47 * np.sin(x * 1.05)
    f += np.exp(-abs(r - 1.0) * 28) * (0.93 + 0.33 * np.sin(angle * 4))
    f += np.exp(-abs(r - 1.0) * 231) * 2.0
    f += np.exp(-abs(y - 0.095) * 14) * np.exp(-abs(x) * 0.78) * clamp(r - 0.73) * 0.66
    f = np.maximum(f, 0)
    # Bloom in linear space and roll the highlights toward white.
    tiny = ndi.gaussian_filter(f, 3)
    bloom = ndi.zoom(ndi.gaussian_filter(f[::5, ::5], 10), 5, order=1)
    wide = ndi.zoom(ndi.gaussian_filter(f[::10, ::10], 13), 10, order=1)
    base = f + 0.13 * tiny + 0.22 * bloom + 0.13 * wide
    rgb = np.stack(
        [
            1 - np.exp(-base * 3.38),
            1 - np.exp(-(base**1.26) * 1.24),
            1 - np.exp(-(base**1.65) * 0.49),
        ],
        2,
    )
    rgb[..., 2] += 0.065 * bloom
    alpha = np.maximum(rgb.max(axis=2), clamp(1.7 - r * 0.72))
    alpha = np.maximum(alpha, clamp((1.006 - r) * 165))
    alpha *= clamp((3.765 - abs(x)) * 1.5) * clamp((2.11 - abs(y)) * 2.2)
    rgba2 = np.dstack((rgb / np.maximum(alpha[..., None], 0.001), alpha))
    Image.fromarray(rgba(rgba2 * 255)).save(work / "hole.png")


if __name__ == "__main__":
    sky()
    disk()
