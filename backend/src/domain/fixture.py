"""Produce synthetic completion times from six ordinary ramp observation areas."""
import numpy as np


def sample_rows():
    rng = np.random.default_rng(56273)
    rows = []
    for i in range(180):
        sector = i % 6
        exposure = ("shade", "partial-cover", "open")[(sector + i // 6) % 3]
        uniform = float(rng.uniform())
        phase = ((1 - uniform) ** -0.21 - 1.0) / 0.21
        elapsed = 29.0 + 28.0 * phase + (4.0 if exposure == "shade" else 0)
        rows.append({
            "id": f"jh-melt-{i + 1:03d}", "ramp_sector": f"JH-{sector + 1}", "exposure": exposure,
            "elapsed_minutes": round(elapsed, 3), "starting_snow_cm": round(float(rng.uniform(2.0, 11.0)), 3),
        })
    return rows
