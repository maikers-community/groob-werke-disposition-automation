"""VariantPilot engine: parent/duplicate detection, 3-bucket derivation,
comparable-based planning parameters and context-aware delta pricing.

All data is synthetic. The engine only proposes; a person releases into SAP.
"""
import math
import random
from typing import Any, Dict, List, Tuple

# ---------------------------------------------------------
# MATERIALS, TOLERANCES, COST RATES
# ---------------------------------------------------------
MATERIAL_PROPS: Dict[str, Dict[str, Any]] = {
    # machinability_factor: >1 = harder to machine than AL6061
    "AL6061": {"density_g_cm3": 2.70, "eur_per_kg": 4.20, "machinability_factor": 1.0,
               "material_group": "MG-MECH-04", "vendors": ["VEND-1092", "VEND-1177"], "raw_lead_days": 7},
    "STEEL-C45": {"density_g_cm3": 7.85, "eur_per_kg": 3.10, "machinability_factor": 1.6,
                  "material_group": "MG-MECH-02", "vendors": ["VEND-2041", "VEND-2088"], "raw_lead_days": 10},
    "STEEL-42CrMo4": {"density_g_cm3": 7.85, "eur_per_kg": 3.60, "machinability_factor": 2.1,
                      "material_group": "MG-MECH-05", "vendors": ["VEND-2512"], "raw_lead_days": 14},
    "STEEL-1.4301": {"density_g_cm3": 8.00, "eur_per_kg": 6.80, "machinability_factor": 2.6,
                     "material_group": "MG-MECH-09", "vendors": ["VEND-3301", "VEND-3340"], "raw_lead_days": 15},
}

TOLERANCE_MULTIPLIER: Dict[str, float] = {
    "ISO2768-c": 0.85,  # Coarse
    "ISO2768-m": 1.00,  # Medium
    "IT7": 1.85,        # Tight (reaming / fine boring)
    "IT6": 2.75,        # Ultra-tight (grinding / honing)
}
TIGHT = ("IT7", "IT6")

MACHINE_RATE_EUR_MIN = 1.60      # machine + operator
SETUP_MIN_BASE = 40.0            # per setup
SCRAP_ALLOWANCE = 1.08           # raw blank offcut / scrap
HOLDING_RATE = 0.22              # per year, for EOQ
SERVICE_Z = 1.65                 # ~95% cycle service level
DUPLICATE_THRESHOLD = 0.985
VARIANT_THRESHOLD = 0.72
ENGINE_VERSION = "2.0"
PART_KEYS = ("length_mm", "width_mm", "height_mm", "bore_diameter_mm", "bore_depth_mm",
             "material_grade", "tolerance_class")
MAX_DIMENSION_MM = 5000

# ---------------------------------------------------------
# HISTORICAL SAP + CAD CATALOGUE (synthetic, seeded)
# ---------------------------------------------------------
_SEED_PARTS: List[Dict[str, Any]] = [
    {"material_id": "MAT-44812", "description": "FLANGE PLATE AL6061 120x80x15 BORE10", "material_grade": "AL6061",
     "procurement_type": "F", "preferred_vendor": "VEND-1092", "mrp_type": "PD", "lot_size": "EX",
     "actual_lead_time_days": 14, "safety_stock": 25, "length_mm": 120.0, "width_mm": 80.0, "height_mm": 15.0,
     "bore_diameter_mm": 10.0, "bore_depth_mm": 15.0, "tolerance_class": "ISO2768-m", "base_price_eur": 24.50,
     "annual_demand": 900, "demand_cv": 0.45},
    {"material_id": "MAT-88210", "description": "SHAFT HOUSING 1.4301 200x100x50 BORE20", "material_grade": "STEEL-1.4301",
     "procurement_type": "E", "preferred_vendor": "INTERNAL-WC03", "mrp_type": "PD", "lot_size": "MB",
     "actual_lead_time_days": 21, "safety_stock": 10, "length_mm": 200.0, "width_mm": 100.0, "height_mm": 50.0,
     "bore_diameter_mm": 20.0, "bore_depth_mm": 50.0, "tolerance_class": "IT7", "base_price_eur": 142.00,
     "annual_demand": 160, "demand_cv": 0.7},
    {"material_id": "MAT-19044", "description": "BEARING BLOCK C45 90x90x40 BORE30", "material_grade": "STEEL-C45",
     "procurement_type": "F", "preferred_vendor": "VEND-2041", "mrp_type": "VB", "lot_size": "FX",
     "actual_lead_time_days": 10, "safety_stock": 40, "length_mm": 90.0, "width_mm": 90.0, "height_mm": 40.0,
     "bore_diameter_mm": 30.0, "bore_depth_mm": 40.0, "tolerance_class": "ISO2768-c", "base_price_eur": 38.90,
     "annual_demand": 2400, "demand_cv": 0.3},
]
_FAMILY = {"MAT-44812": "FLANGE PLATE", "MAT-88210": "SHAFT HOUSING", "MAT-19044": "BEARING BLOCK"}


def _short(grade: str) -> str:
    return grade.replace("STEEL-", "")


def validate_part(part: Dict[str, Any]) -> Dict[str, Any]:
    """Return the part ready for the engine, or raise ValueError saying what to fix. Bore 0 means no bore."""
    if not isinstance(part, dict):
        raise ValueError("A part must be an object containing dimensions, material and tolerance.")
    for key, name in (("length_mm", "Length"), ("width_mm", "Width"), ("height_mm", "Height"),
                      ("bore_diameter_mm", "Bore diameter"), ("bore_depth_mm", "Bore depth")):
        value = part.get(key)
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or (isinstance(value, float) and not math.isfinite(value))):
            raise ValueError(f"{name} must be a number.")
        if value > MAX_DIMENSION_MM:
            raise ValueError(f"{name} must not exceed {MAX_DIMENSION_MM:,} mm in this model.")
        if key.startswith("bore"):
            if value < 0:
                raise ValueError(f"{name} can't be negative.")
        elif value <= 0:
            raise ValueError(f"{name} must be more than 0 mm.")
    for key, name in (("material_grade", "Material grade"), ("tolerance_class", "Tolerance class")):
        if not isinstance(part.get(key), str):
            raise ValueError(f"{name} must be text.")
    if part.get("material_grade") not in MATERIAL_PROPS:
        raise ValueError(f"Unknown material grade: {part.get('material_grade')}.")
    if part.get("tolerance_class") not in TOLERANCE_MULTIPLIER:
        raise ValueError(f"Unknown tolerance class: {part.get('tolerance_class')}.")
    if part["bore_diameter_mm"] == 0:
        return {**part, "bore_depth_mm": 0.0}
    if part["bore_depth_mm"] == 0:
        raise ValueError("Give the bore a depth, or set the bore diameter to 0.")
    if part["bore_diameter_mm"] >= min(part["length_mm"], part["width_mm"]):
        raise ValueError("The bore must be smaller than the part's length and width.")
    if part["bore_depth_mm"] > part["height_mm"]:
        raise ValueError("The bore can't be deeper than the part. Reduce the bore depth.")
    return dict(part)


def validate_catalogue(catalogue: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Validate imported history before it can influence a proposal."""
    if not isinstance(catalogue, list) or not catalogue:
        raise ValueError("The catalogue must contain at least one part.")
    seen, checked = set(), []
    for index, raw in enumerate(catalogue, 1):
        try:
            part = validate_part(raw)
            for field in ("material_id", "description", "preferred_vendor"):
                if not isinstance(part.get(field), str) or not part[field].strip():
                    raise ValueError(f"{field} must be nonempty text.")
                part[field] = part[field].strip()
            if part["material_id"] in seen:
                raise ValueError(f"Duplicate material_id: {part['material_id']}.")
            for field in ("base_price_eur", "annual_demand", "actual_lead_time_days", "demand_cv", "safety_stock"):
                value = part.get(field)
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or (isinstance(value, float) and not math.isfinite(value))):
                    raise ValueError(f"{field} must be a finite number.")
                if value > 1_000_000_000:
                    raise ValueError(f"{field} exceeds the supported model range.")
                if value < 0 or (field in ("base_price_eur", "annual_demand", "actual_lead_time_days") and value == 0):
                    raise ValueError(f"{field} is out of range.")
            for field, choices in (("procurement_type", ("E", "F", "X")), ("mrp_type", ("PD", "VB")),
                                   ("lot_size", ("EX", "FX", "MB"))):
                if part.get(field) not in choices:
                    raise ValueError(f"{field} must be one of {', '.join(choices)}.")
            seen.add(part["material_id"])
            checked.append(part)
        except ValueError as exc:
            raise ValueError(f"Catalogue row {index}: {exc}") from exc
    return checked


def _describe(family: str, p: Dict[str, Any]) -> str:
    return (f"{family} {_short(p['material_grade'])} {p['length_mm']:.0f}x{p['width_mm']:.0f}x"
            f"{p['height_mm']:.0f}" + (f" BORE{p['bore_diameter_mm']:.0f}" if p["bore_diameter_mm"] else ""))[:40]


def _build_catalogue() -> List[Dict[str, Any]]:
    rng = random.Random(20261119)
    cat = [dict(p) for p in _SEED_PARTS]
    counter = 50001
    for seed in _SEED_PARTS:
        fam = _FAMILY[seed["material_id"]]
        for _ in range(20):
            v = dict(seed)
            for k in ("length_mm", "width_mm", "height_mm"):
                v[k] = round(seed[k] * rng.choice([0.8, 0.9, 1.0, 1.0, 1.1, 1.2, 1.25]))
            v["bore_diameter_mm"] = max(4.0, seed["bore_diameter_mm"] + rng.choice([-4, -2, 0, 0, 2, 4, 6]))
            v["bore_depth_mm"] = min(v["height_mm"] * rng.choice([1.0, 1.0, 0.6]), v["height_mm"])
            if rng.random() < 0.25:
                v["material_grade"] = rng.choice(list(MATERIAL_PROPS))
            v["tolerance_class"] = rng.choice(list(TOLERANCE_MULTIPLIER))
            v["material_id"] = f"MAT-{counter}"
            counter += 1
            v["description"] = _describe(fam, v)
            m = MATERIAL_PROPS[v["material_grade"]]
            if v["procurement_type"] == "F":
                v["preferred_vendor"] = rng.choice(m["vendors"])
            v["annual_demand"] = max(12, int(seed["annual_demand"] * math.exp(rng.gauss(0, 0.6))))
            v["demand_cv"] = round(min(1.2, max(0.15, seed["demand_cv"] + rng.gauss(0, 0.15))), 2)
            cat.append(v)
    for p in cat:  # derive physics + history-consistent fields for every record
        c = cost_breakdown(p, 100)
        p["net_weight_kg"] = round(c["net_weight_kg"], 3)
        if p["material_id"] not in _FAMILY:
            p["base_price_eur"] = round(c["total"] * 1.3 * rng.uniform(0.92, 1.1), 2)
            pl = _planning(p, p["annual_demand"], p["demand_cv"], p["procurement_type"])
            p.update(mrp_type=pl["mrp_type"], lot_size=pl["lot_size"],
                     actual_lead_time_days=pl["lead_time_days"] + rng.choice([-1, 0, 0, 1, 2]),
                     safety_stock=pl["safety_stock"])
    return cat


# ---------------------------------------------------------
# GEOMETRY + COST MODEL (material x tolerance x depth interactions)
# ---------------------------------------------------------
def net_volume_cm3(part: Dict[str, Any]) -> float:
    gross = part["length_mm"] * part["width_mm"] * part["height_mm"] / 1000.0
    depth = min(part["bore_depth_mm"], part["height_mm"])
    bore = math.pi * (part["bore_diameter_mm"] / 2.0) ** 2 * depth / 1000.0
    return max(gross - bore, 0.1)


def blank_volume_cm3(part: Dict[str, Any]) -> float:
    return (part["length_mm"] + 6) * (part["width_mm"] + 6) * (part["height_mm"] + 3) / 1000.0


def bore_minutes(part: Dict[str, Any]) -> float:
    """Bore time depends on material, tolerance and depth ratio together, not additively."""
    d, t = part["bore_diameter_mm"], min(part["bore_depth_mm"], part["height_mm"])
    if d <= 0 or t <= 0:
        return 0.0
    m = MATERIAL_PROPS[part["material_grade"]]["machinability_factor"]
    tol = TOLERANCE_MULTIPLIER[part["tolerance_class"]]
    ld = t / d
    depth_f = 1.0 if ld <= 3 else (1 + 0.18 * (ld - 3) if ld <= 8 else 1.9 + 0.3 * (ld - 8))  # peck / gun drilling
    tol_f = 1 + (tol - 1) * math.sqrt(m) * (1 + 0.06 * max(0.0, ld - 3))  # tight tol hurts more in hard, deep bores
    size_f = max(1.0, d / 16) ** 0.7
    return (t / (160 / m ** 0.8)) * depth_f * tol_f * size_f + 0.3


def cost_breakdown(part: Dict[str, Any], lot_qty: int) -> Dict[str, float]:
    mp = MATERIAL_PROPS[part["material_grade"]]
    m = mp["machinability_factor"]
    tight = part["tolerance_class"] in TIGHT
    blank_kg = blank_volume_cm3(part) * mp["density_g_cm3"] / 1000
    net_kg = net_volume_cm3(part) * mp["density_g_cm3"] / 1000
    area = 2 * (part["length_mm"] * part["width_mm"] + part["height_mm"] * (part["length_mm"] + part["width_mm"]))
    mill_min = (blank_volume_cm3(part) - part["length_mm"] * part["width_mm"] * part["height_mm"] / 1000) / (25 / m) + area / (6000 / m)
    bore_min = bore_minutes(part)
    setups = 2 + (1 if tight else 0)
    setup_min = setups * (SETUP_MIN_BASE + (15 if tight else 0))
    insp_min = 0.5 + {"ISO2768-c": 0, "ISO2768-m": 0.3, "IT7": 2.0, "IT6": 4.0}[part["tolerance_class"]]
    parts = {
        "material": blank_kg * mp["eur_per_kg"] * SCRAP_ALLOWANCE,
        "milling": mill_min * MACHINE_RATE_EUR_MIN,
        "bore": bore_min * MACHINE_RATE_EUR_MIN,
        "setup_per_piece": setup_min * MACHINE_RATE_EUR_MIN / max(1, lot_qty),
        "inspection": insp_min * MACHINE_RATE_EUR_MIN,
    }
    return {**parts, "total": sum(parts.values()), "net_weight_kg": net_kg, "blank_kg": blank_kg,
            "machine_min": mill_min + bore_min, "setup_min": setup_min, "setup_cost": setup_min * MACHINE_RATE_EUR_MIN}


# ---------------------------------------------------------
# PLANNING PARAMETERS
# ---------------------------------------------------------
def _planning(part: Dict[str, Any], demand: float, cv: float, proc: str) -> Dict[str, Any]:
    c0 = cost_breakdown(part, 100)
    lot_size = "EX" if demand < 60 else "FX"
    eoq = math.sqrt(2 * demand * c0["setup_cost"] / (HOLDING_RATE * c0["total"]))
    qty = max(1, round(demand / 12)) if lot_size == "EX" else max(10, int(round(eoq / 10.0) * 10))
    c = cost_breakdown(part, qty)
    run_days = math.ceil((c["setup_min"] + qty * c["machine_min"]) / 450)
    lead = MATERIAL_PROPS[part["material_grade"]]["raw_lead_days"] + 4 + run_days
    sigma_m = demand / 12 * cv
    ss = math.ceil(SERVICE_Z * sigma_m * math.sqrt(lead / 21))
    mrp = "VB" if demand >= 600 and cv < 0.6 else "PD"
    rop = math.ceil(demand / 250 * lead + ss) if mrp == "VB" else 0
    return {"mrp_type": mrp, "lot_size": lot_size, "lot_qty": qty, "lead_time_days": lead, "run_days": run_days,
            "safety_stock": ss, "reorder_point": rop, "eoq_setup_cost": c0["setup_cost"]}


# ---------------------------------------------------------
# LINEAGE SEARCH & PARENT MATCHER (geometry only)
# ---------------------------------------------------------
def _features(p: Dict[str, Any]) -> List[float]:
    # Longest side first, so a part entered as 80 x 120 matches the same part stored as 120 x 80.
    big, small = max(p["length_mm"], p["width_mm"]), min(p["length_mm"], p["width_mm"])
    return [math.log(big), math.log(small), math.log(p["height_mm"]),
            p["bore_diameter_mm"] / big, min(p["bore_depth_mm"], p["height_mm"]) / p["height_mm"]]


_W = [3.0, 2.0, 3.0, 3.0, 1.2]


def compute_similarity(new_part: Dict[str, Any], candidate: Dict[str, Any]) -> float:
    """Geometric similarity 0..1. Material and tolerance are attributes, not shape."""
    a, b = _features(new_part), _features(candidate)
    dist = math.sqrt(sum(w * (x - y) ** 2 for w, x, y in zip(_W, a, b)))
    return round(math.exp(-0.7 * dist), 4)


def _same_attributes(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return a["material_grade"] == b["material_grade"] and a["tolerance_class"] == b["tolerance_class"]


def exact_duplicate(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Exact equality of the supported descriptors, allowing a rotation of the envelope."""
    return (_same_attributes(a, b)
            and sorted((a["length_mm"], a["width_mm"])) == sorted((b["length_mm"], b["width_mm"]))
            and all(a[key] == b[key] for key in ("height_mm", "bore_diameter_mm", "bore_depth_mm")))


def rank_candidates(new_part: Dict[str, Any], catalogue: List[Dict[str, Any]]) -> List[Tuple[float, Dict[str, Any]]]:
    if not catalogue:
        raise ValueError("The catalogue must contain at least one part.")
    return sorted(((compute_similarity(new_part, c), c) for c in catalogue), key=lambda x: x[0], reverse=True)


def find_parent(new_part: Dict[str, Any], catalogue: List[Dict[str, Any]] = None) -> Tuple[str, float, Dict[str, Any]]:
    new_part = validate_part(new_part)
    ranked = rank_candidates(new_part, CATALOGUE if catalogue is None else catalogue)
    for s, c in ranked:
        if exact_duplicate(new_part, c):
            return "DUPLICATE_BLOCKED", s, c
    best, parent = ranked[0]
    return ("VARIANT_MATCHED" if best >= VARIANT_THRESHOLD else "NEW_DESIGN_REQUIRED"), best, parent


# ---------------------------------------------------------
# 3-BUCKET DERIVATION & DELTA PRICING
# ---------------------------------------------------------
def derive_variant_record(new_part: Dict[str, Any], catalogue: List[Dict[str, Any]] = None,
                          parent_id: str = None, annual_demand: int = None) -> Dict[str, Any]:
    """parent_id picks another parent than the closest one; annual_demand is a demand a person has confirmed."""
    new_part = validate_part(new_part)
    catalogue = CATALOGUE if catalogue is None else catalogue
    status, similarity, parent = find_parent(new_part, catalogue)
    if parent_id and status != "DUPLICATE_BLOCKED" and parent_id != parent["material_id"]:
        parent = next((c for c in catalogue if c["material_id"] == parent_id), None)
        if parent is None:
            raise ValueError(f"Unknown parent: {parent_id}.")
        similarity = compute_similarity(new_part, parent)
        status = "VARIANT_MATCHED" if similarity >= VARIANT_THRESHOLD else "NEW_DESIGN_REQUIRED"

    if status == "DUPLICATE_BLOCKED":
        return {"decision": status, "similarity_score": similarity,
                "existing_material_id": parent["material_id"], "existing_description": parent["description"],
                "message": (f"STOP: the supported dimensions, material and tolerance exactly match {parent['material_id']} "
                            f"({parent['description']}). Confirm drawing/revision identity before reusing the number.")}
    if status == "NEW_DESIGN_REQUIRED":
        return {"decision": status, "similarity_score": similarity, "closest_reference_id": parent["material_id"],
                "message": (f"No close geometric parent (best {similarity * 100:.1f}% vs {parent['material_id']}). "
                            "Route to full engineering & costing workflow.")}

    reasoning: List[str] = []
    mat_new, mat_old = MATERIAL_PROPS[new_part["material_grade"]], MATERIAL_PROPS[parent["material_grade"]]
    mat_changed = new_part["material_grade"] != parent["material_grade"]
    full = {**parent, **new_part}

    # Comparable parts: 5 most similar records (any material), weighted by similarity
    comps = rank_candidates(new_part, catalogue)[:5]
    wsum = sum(s for s, _ in comps)
    by_demand = sorted(comps, key=lambda x: x[1]["annual_demand"])
    acc, demand = 0.0, by_demand[0][1]["annual_demand"]
    for s, c in by_demand:
        acc += s
        if acc >= wsum / 2:
            demand = c["annual_demand"]
            break
    cv = round(sum(s * c["demand_cv"] for s, c in comps) / wsum, 2)
    spread = by_demand[-1][1]["annual_demand"] / max(1, by_demand[0][1]["annual_demand"])
    basis = "weighted median"
    if annual_demand is not None:
        if (isinstance(annual_demand, bool) or not isinstance(annual_demand, (int, float))
                or not 0 < annual_demand <= 1_000_000_000):
            raise ValueError("Annual demand must be finite, more than 0 and at most 1,000,000,000.")
        demand, spread, basis = annual_demand, 1.0, "confirmed by a person"
    plan = _planning(full, demand, cv, parent["procurement_type"])

    # --- BUCKET 1: AUTO-INHERIT ---
    auto_inherited = {"base_unit": parent.get("base_unit", "PC"), "procurement_type": parent["procurement_type"]}
    if not mat_changed:
        auto_inherited["material_group"] = parent.get("material_group", mat_old["material_group"])
        auto_inherited["preferred_vendor"] = parent["preferred_vendor"]

    # --- BUCKET 2: DELTA-DERIVE ---
    c_new = cost_breakdown(full, plan["lot_qty"])
    c_par = cost_breakdown(parent, plan["lot_qty"])
    weight = round(c_new["net_weight_kg"], 3)
    reasoning.append(f"Net weight {weight:.3f} kg = density {mat_new['density_g_cm3']} g/cm3 x net volume "
                     f"{net_volume_cm3(full):.1f} cm3 ({weight / max(c_par['net_weight_kg'], 1e-6):.2f}x parent).")

    # lead time: parent's real GR median, adjusted by the modelled change in raw-material and run time
    par_plan = _planning(parent, demand, cv, parent["procurement_type"])
    lead = max(1, parent["actual_lead_time_days"] + (plan["lead_time_days"] - par_plan["lead_time_days"]))
    # Stock and reorder point must use the same history-adjusted lead time that is exported.
    plan["safety_stock"] = math.ceil(SERVICE_Z * demand / 12 * cv * math.sqrt(lead / 21))
    plan["reorder_point"] = math.ceil(demand / 250 * lead + plan["safety_stock"]) if plan["mrp_type"] == "VB" else 0
    reasoning.append(f"Lead time {lead} d = parent GR median {parent['actual_lead_time_days']} d "
                     f"{lead - parent['actual_lead_time_days']:+d} d (raw material {mat_old['raw_lead_days']}->"
                     f"{mat_new['raw_lead_days']} d, run time {par_plan['run_days']}->{plan['run_days']} d).")

    markup = parent["base_price_eur"] / cost_breakdown(parent, par_plan["lot_qty"])["total"]
    deltas = {k: round((c_new[k] - c_par[k]) * markup, 2) for k in ("material", "milling", "bore", "setup_per_piece", "inspection")}
    price = round(max(1.0, parent["base_price_eur"] + sum(deltas.values())), 2)
    reasoning.append(f"Price {price:.2f} EUR = parent {parent['base_price_eur']:.2f} + cost deltas x parent's realised "
                     f"markup {markup:.2f}: " + ", ".join(f"{k} {v:+.2f}" for k, v in deltas.items()) + ".")
    if full["bore_diameter_mm"]:
        reasoning.append(f"Bore: {bore_minutes(full):.2f} min vs parent {bore_minutes(parent):.2f} min "
                         f"({new_part['material_grade']} @ {new_part['tolerance_class']}, depth/D "
                         f"{min(full['bore_depth_mm'], full['height_mm']) / full['bore_diameter_mm']:.1f}).")
    else:
        reasoning.append(f"No bore: parent's {bore_minutes(parent):.2f} min of bore machining is not needed.")
    reasoning.append(f"Planning from {len(comps)} comparables: demand {demand}/yr ({basis}), CV {cv} -> "
                     f"MRP {plan['mrp_type']}, lot {plan['lot_size']} {plan['lot_qty']} (EOQ), "
                     f"safety stock {plan['safety_stock']} = 1.65 x sigma x sqrt(LT).")

    delta_derived = {
        "material_number": None,
        "description": _describe(_FAMILY.get(parent["material_id"], parent["description"].split(" ")[0]), full),
        "net_weight_kg": weight,
        "planned_delivery_time_days": lead,
        "mrp_type": plan["mrp_type"],
        "lot_size": plan["lot_size"],
        "lot_qty": plan["lot_qty"],
        "estimated_standard_price_eur": price,
    }
    if mat_changed:
        delta_derived["material_group"] = mat_new["material_group"]

    # --- BUCKET 3: HUMAN-DECIDE (only what data cannot answer) ---
    human: Dict[str, Any] = {}
    near = next(((s, c) for s, c in rank_candidates(new_part, catalogue)
                 if s >= DUPLICATE_THRESHOLD and _same_attributes(new_part, c)), None)
    if near:
        human["duplicate_review"] = {
            "candidate": near[1]["material_id"],
            "reason": f"Close to {near[1]['material_id']} ({near[0] * 100:.1f}% similarity), but dimensions differ. "
                      "Check the drawing and revision before creating a distinct material.",
        }
    if spread > 6:
        human["annual_demand"] = {"suggested": demand, "range": [by_demand[0][1]["annual_demand"], by_demand[-1][1]["annual_demand"]],
                                  "reason": f"Comparables disagree x{spread:.1f} on demand; planner to confirm."}
        human["safety_stock"] = {"suggested": plan["safety_stock"], "reason": "Depends on the confirmed demand."}
    else:
        delta_derived["safety_stock"] = plan["safety_stock"]
        if plan["mrp_type"] == "VB":
            delta_derived["reorder_point"] = plan["reorder_point"]
    capable = any(c["material_grade"] == new_part["material_grade"]
                  and TOLERANCE_MULTIPLIER[c["tolerance_class"]] >= TOLERANCE_MULTIPLIER[new_part["tolerance_class"]]
                  for c in catalogue)
    if new_part["tolerance_class"] in TIGHT and (parent["tolerance_class"] not in TIGHT or not capable):
        human["quality_inspection_plan"] = {"suggested": "QM-TIGHT-01",
                                            "reason": f"{new_part['tolerance_class']} in {new_part['material_grade']}"
                                                      + ("" if capable else " never produced before") + ": confirm CMM plan / process capability."}
    if mat_changed:
        human["vendor"] = {"options": mat_new["vendors"], "reason": f"Material {parent['material_grade']} -> "
                           f"{new_part['material_grade']}: parent vendor {parent['preferred_vendor']} may not supply this grade."}
    if abs(price / parent["base_price_eur"] - 1) > 0.35:
        human["price_review"] = {"suggested": price, "reason": f"Price moves {100 * (price / parent['base_price_eur'] - 1):+.0f}% vs parent."}

    return {
        "decision": status,
        "parent_material_id": parent["material_id"],
        "parent_description": parent["description"],
        "similarity_score": similarity,
        "comparables": [{"material_id": c["material_id"], "similarity": s, "annual_demand": c["annual_demand"],
                         "lead_time_days": c["actual_lead_time_days"], "safety_stock": c["safety_stock"]} for s, c in comps],
        "price_breakdown": {"parent_price_eur": parent["base_price_eur"], "realised_markup": round(markup, 3), **deltas},
        "bucket_1_auto_inherited": auto_inherited,
        "bucket_2_delta_derived": delta_derived,
        "bucket_3_human_signoff_required": human,
        "explainability_log": reasoning,
        "sap_bapi_payload": {"BAPI_MATERIAL_SAVEDATA": {
            "HEADDATA": {"MATERIAL": delta_derived["material_number"], "IND_SECTOR": "M", "MATL_TYPE": "HALB"},
            "CLIENTDATA": {"MATL_GROUP": auto_inherited.get("material_group", delta_derived.get("material_group")),
                           "BASE_UOM": auto_inherited["base_unit"], "NET_WEIGHT": weight, "UNIT_OF_WT": "KG"},
            "MATERIALDESCRIPTION": [{"LANGU": "EN", "MATL_DESC": delta_derived["description"]}],
            "PLANTDATA": {"PROC_TYPE": auto_inherited["procurement_type"], "PLND_DELRY": lead,
                          "MRP_TYPE": plan["mrp_type"], "LOTSIZEKEY": plan["lot_size"],
                          "FIXED_LOT": plan["lot_qty"] if plan["lot_size"] == "FX" else None,
                          "SAFETY_STK": delta_derived.get("safety_stock"), "REORDER_PT": delta_derived.get("reorder_point")},
            "VALUATIONDATA": {"STD_PRICE": price, "PRICE_CTRL": "S", "CURRENCY": "EUR"},
            "_OPEN_DECISIONS": list(human.keys()),
        }},
    }


CATALOGUE: List[Dict[str, Any]] = _build_catalogue()
