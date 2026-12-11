import json
from engine import derive_variant_record

SCENARIOS = {
    "1. DUPLICATE_CHECK": {
        "length_mm": 120.0,
        "width_mm": 80.0,
        "height_mm": 15.0,
        "bore_diameter_mm": 10.0,
        "bore_depth_mm": 15.0,
        "material_grade": "AL6061",
        "tolerance_class": "ISO2768-m",
    },
    "2. VARIANT_ENLARGED_BORE_TIGHT_TOLERANCE": {
        "length_mm": 120.0,
        "width_mm": 80.0,
        "height_mm": 15.0,
        "bore_diameter_mm": 14.0,
        "bore_depth_mm": 15.0,
        "material_grade": "AL6061",
        "tolerance_class": "IT7",
    },
    "3. VARIANT_MATERIAL_SWAP_STAINLESS": {
        "length_mm": 120.0,
        "width_mm": 80.0,
        "height_mm": 15.0,
        "bore_diameter_mm": 12.0,
        "bore_depth_mm": 15.0,
        "material_grade": "STEEL-1.4301",
        "tolerance_class": "ISO2768-m",
    },
}

if __name__ == "__main__":
    for name, part in SCENARIOS.items():
        print(f"\n==================== {name} ====================")
        print(json.dumps(derive_variant_record(part), indent=2))
