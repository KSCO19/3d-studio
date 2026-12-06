"""Printer profiles and rough print estimates.

The default profile is the Creality Ender 3 V2 (the shop's four FDM printers).
Estimates are deliberately simple, for planning: always slice for real numbers.
"""
from __future__ import annotations

PROFILES = {
    "ender3v2": {
        "label": "Creality Ender 3 V2",
        "bed": (220.0, 220.0, 250.0),     # build volume, mm
        "margin": 5.0,                      # keep parts this far from the bed edge (clips, skirt)
        "nozzle": 0.4,
        "min_wall": 0.8,                    # 2 perimeters at 0.4 mm
        "min_feature": 0.4,
        "layer": 0.2,
        "overhang_deg": 45.0,
        "max_bridge": 10.0,                 # mm, comfortable unsupported bridge
        "materials": {                      # g/cm^3, typical throughput g/h at default speeds
            "PLA": {"density": 1.24, "g_per_h": 12.0},
            "PETG": {"density": 1.27, "g_per_h": 10.0},
            "TPU": {"density": 1.21, "g_per_h": 5.0},   # Bowden extruder: print TPU slowly
        },
        "count": 4,                         # printers in the farm
    },
}
DEFAULT = "ender3v2"


def get(name: str | None = None) -> dict:
    name = (name or DEFAULT).lower().replace(" ", "").replace("-", "")
    if name not in PROFILES:
        raise ValueError(f"unknown printer '{name}' (have: {', '.join(PROFILES)})")
    return PROFILES[name]


def usable_bed(profile: dict) -> tuple:
    m = profile["margin"]
    x, y, z = profile["bed"]
    return (x - 2 * m, y - 2 * m, z)


def estimate(volume_cm3: float, surface_cm2: float, profile: dict, material: str = "PLA",
             infill: float = 0.15, walls_mm: float = 1.2) -> dict:
    """Very rough filament + time estimate: solid shell (walls/top/bottom) plus sparse infill."""
    mat = profile["materials"][material.upper()]
    shell = min(volume_cm3, surface_cm2 * walls_mm / 10.0)
    plastic_cm3 = shell + max(0.0, volume_cm3 - shell) * infill
    grams = plastic_cm3 * mat["density"]
    hours = grams / mat["g_per_h"] + 0.1          # + heat-up / homing
    metres = plastic_cm3 / (3.1416 * 0.0875 ** 2) / 100.0   # 1.75 mm filament
    return {"grams": round(grams, 1), "hours": round(hours, 2), "metres": round(metres, 2),
            "material": material.upper()}
