"""EcoTrack emission engine: factors, footprint calculation, recommendations.

All emission factors are documented approximations (kg CO2e per unit) drawn from
commonly published lifecycle figures. Regional variation is applied mainly through
the electricity grid factor; the region is selected by the user in the app.
"""

WEEKS_PER_MONTH = 4.345
DAYS_PER_MONTH = 30.44

# ------------------------------------------------------------------ regions

REGIONS = {
    "IN": {"label": "India", "flag": "🇮🇳", "electricity": 0.71},
    "US": {"label": "United States", "flag": "🇺🇸", "electricity": 0.37},
    "EU": {"label": "European Union", "flag": "🇪🇺", "electricity": 0.25},
    "GLOBAL": {"label": "Global average", "flag": "🌍", "electricity": 0.48},
}

# ------------------------------------------------------------------ transport
# kg CO2e per km (weekly commute modes)
TRANSPORT_FACTORS = {
    "car_petrol": 0.171,
    "car_diesel": 0.168,
    "motorcycle": 0.088,
    "bus": 0.089,
    "train": 0.021,
    "taxi": 0.171,
    "auto": 0.113,
    "cycling": 0.0,
    "walking": 0.0,
}
FLIGHT_FACTOR = 0.25  # kg CO2e per km flown (blended short/long haul)

TRANSPORT_LABELS = {
    "car_petrol": "Petrol car",
    "car_diesel": "Diesel car",
    "motorcycle": "Motorcycle / scooter",
    "bus": "Bus",
    "train": "Train",
    "taxi": "Taxi / cab",
    "auto": "Auto-rickshaw",
    "cycling": "Cycling",
    "walking": "Walking",
    "flight": "Flights",
}

WEEKLY_MODES = [
    "car_petrol_km", "car_diesel_km", "motorcycle_km", "bus_km",
    "train_km", "taxi_km", "auto_km", "cycling_km",
]
MODE_BY_KEY = {
    "car_petrol_km": "car_petrol",
    "car_diesel_km": "car_diesel",
    "motorcycle_km": "motorcycle",
    "bus_km": "bus",
    "train_km": "train",
    "taxi_km": "taxi",
    "auto_km": "auto",
    "cycling_km": "cycling",
}

# ------------------------------------------------------------------ household
LPG_FACTOR = 3.0        # kg CO2e per kg LPG
GAS_FACTOR = 2.0        # kg CO2e per m3 piped natural gas
FIREWOOD_FACTOR = 1.6   # kg CO2e per kg firewood

# ------------------------------------------------------------------ food
# kg CO2e per day by diet
DIETS = {
    "vegan": 3.0,
    "vegetarian": 3.8,
    "pescatarian": 4.6,
    "moderate": 5.8,
    "high_meat": 7.5,
}
DIET_LABELS = {
    "vegan": "Vegan",
    "vegetarian": "Vegetarian",
    "pescatarian": "Pescatarian",
    "moderate": "Moderate (meat a few times a week)",
    "high_meat": "High (meat most days)",
}
FOOD_WASTE_FACTOR = 0.6  # kg CO2e per kg of wasted food

# ------------------------------------------------------------------ waste
WASTE_LANDFILL = 0.58   # kg CO2e per kg landfilled
WASTE_RECYCLED = 0.15   # kg CO2e per kg recycled

CATEGORY_LABELS = {
    "transport": "Transport",
    "electricity": "Electricity",
    "household": "Household energy",
    "food": "Food",
    "waste": "Waste",
}


def blank_inputs(region="IN"):
    return {
        "region": region,
        "transport": {k: 0 for k in WEEKLY_MODES + ["flight_km"]},
        "electricity_kwh": 0,
        "household": {"lpg_kg": 0, "gas_m3": 0, "firewood_kg": 0},
        "food": {"diet": "moderate", "food_waste_kg": 0},
        "waste": {"kg_week": 0, "recycling_pct": 0},
    }


def _f(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return v if v > 0 else 0.0


def sanitize(inputs):
    """Normalize user inputs at the API boundary: clamp negatives/overflows,
    drop unknown keys, and fall back to safe defaults for enums."""
    out = dict(inputs or {})
    region = out.get("region")
    out["region"] = region if region in REGIONS else "IN"

    tr = out.get("transport") or {}
    out["transport"] = {k: _f(tr.get(k)) for k in WEEKLY_MODES + ["flight_km"]}
    out["electricity_kwh"] = _f(out.get("electricity_kwh"))

    hh = out.get("household") or {}
    out["household"] = {k: _f(hh.get(k)) for k in ("lpg_kg", "gas_m3", "firewood_kg")}

    food = out.get("food") or {}
    diet = food.get("diet")
    out["food"] = {
        "diet": diet if diet in DIETS else "moderate",
        "food_waste_kg": _f(food.get("food_waste_kg")),
    }

    w = out.get("waste") or {}
    out["waste"] = {
        "kg_week": _f(w.get("kg_week")),
        "recycling_pct": min(100.0, _f(w.get("recycling_pct"))),
    }
    return out


def calculate(inputs):
    """Compute a full monthly footprint breakdown from user inputs."""
    inputs = inputs or {}
    region = inputs.get("region") if inputs.get("region") in REGIONS else "IN"
    elec_factor = REGIONS[region]["electricity"]

    categories = {"transport": 0.0, "electricity": 0.0, "household": 0.0, "food": 0.0, "waste": 0.0}
    items = []

    # transport (weekly km + monthly flight km)
    tr = inputs.get("transport") or {}
    for key in WEEKLY_MODES:
        km = _f(tr.get(key))
        if km > 0:
            mode = MODE_BY_KEY[key]
            kg = km * TRANSPORT_FACTORS[mode] * WEEKS_PER_MONTH
            categories["transport"] += kg
            items.append({"label": TRANSPORT_LABELS[mode], "category": "transport", "kg": kg})
    flight_km = _f(tr.get("flight_km"))
    if flight_km > 0:
        kg = flight_km * FLIGHT_FACTOR
        categories["transport"] += kg
        items.append({"label": TRANSPORT_LABELS["flight"], "category": "transport", "kg": kg})

    # electricity
    kwh = _f(inputs.get("electricity_kwh"))
    kg = kwh * elec_factor
    categories["electricity"] += kg
    if kg > 0:
        items.append({"label": f"Electricity ({kwh:.0f} kWh)", "category": "electricity", "kg": kg})

    # household energy
    hh = inputs.get("household") or {}
    for key, factor, label in (
        ("lpg_kg", LPG_FACTOR, "LPG / cooking gas"),
        ("gas_m3", GAS_FACTOR, "Piped natural gas"),
        ("firewood_kg", FIREWOOD_FACTOR, "Firewood"),
    ):
        amount = _f(hh.get(key))
        kg = amount * factor
        if kg > 0:
            categories["household"] += kg
            items.append({"label": label, "category": "household", "kg": kg})

    # food
    food = inputs.get("food") or {}
    diet = food.get("diet") if food.get("diet") in DIETS else "moderate"
    kg = DIETS[diet] * DAYS_PER_MONTH
    categories["food"] += kg
    items.append({"label": f"Diet ({DIET_LABELS[diet].split(' (')[0]})", "category": "food", "kg": kg})
    food_waste = _f(food.get("food_waste_kg"))
    if food_waste > 0:
        kg = food_waste * WEEKS_PER_MONTH * FOOD_WASTE_FACTOR
        categories["food"] += kg
        items.append({"label": "Food waste", "category": "food", "kg": kg})

    # waste
    w = inputs.get("waste") or {}
    kg_week = _f(w.get("kg_week"))
    recycling = min(100.0, _f(w.get("recycling_pct")))
    if kg_week > 0:
        rate = WASTE_LANDFILL * (1 - recycling / 100) + WASTE_RECYCLED * (recycling / 100)
        kg = kg_week * WEEKS_PER_MONTH * rate
        categories["waste"] += kg
        label = "Household waste"
        if recycling > 0:
            label += f" ({recycling:.0f}% recycled)"
        items.append({"label": label, "category": "waste", "kg": kg})

    total = sum(categories.values())
    items.sort(key=lambda x: -x["kg"])
    return {
        "total": round(total, 1),
        "categories": {k: round(v, 1) for k, v in categories.items()},
        "items": items,
        "region": region,
    }


# ------------------------------------------------------------------ recommendations

def recommend(inputs, calc):
    """Rule-based, input-aware recommendations with estimated monthly savings."""
    inputs = inputs or {}
    cats = calc["categories"]
    recs = []

    def add(title, detail, saving, category, icon):
        if saving > 0.5:
            recs.append({
                "title": title, "detail": detail, "saving_kg": round(saving, 1),
                "category": category, "icon": icon,
            })

    # -- transport
    tr = inputs.get("transport") or {}
    petrol, diesel = _f(tr.get("car_petrol_km")), _f(tr.get("car_diesel_km"))
    car = petrol + diesel
    if car >= 40:
        car_factor = (petrol * TRANSPORT_FACTORS["car_petrol"] + diesel * TRANSPORT_FACTORS["car_diesel"]) / car
        shifted = car * 0.3
        saving = shifted * max(0.0, car_factor - 0.06) * WEEKS_PER_MONTH
        add(
            "Shift 30% of your driving to public transport",
            f"You drive about {car:.0f} km/week. Moving {shifted:.0f} km/week to bus or train "
            "removes most of the fuel penalty while keeping you mobile.",
            saving, "transport", "🚌",
        )
    flight = _f(tr.get("flight_km"))
    if flight >= 250:
        add(
            "Cut flights by 25% — take the train for trips under 500 km",
            f"You fly about {flight:.0f} km per month. Aviation is the most emissions-intensive "
            "kilometre you travel; shorter trips are where substitution works best.",
            0.25 * flight * FLIGHT_FACTOR, "transport", "✈️",
        )

    # -- electricity
    kwh = _f(inputs.get("electricity_kwh"))
    ekg = cats["electricity"]
    if kwh >= 300:
        add(
            "Switch to LED lighting and 5-star rated appliances",
            f"At {kwh:.0f} kWh/month, efficient appliances and LEDs typically cut about 8% "
            "of your electricity emissions for a one-time cost.",
            0.08 * ekg, "electricity", "💡",
        )
    if kwh >= 450:
        add(
            "Raise the AC setpoint by 1°C and use a timer",
            "Each degree of extra cooling saves roughly 6% of cooling load — the largest "
            "electricity consumer in most homes.",
            0.06 * ekg, "electricity", "🌡️",
        )
        add(
            "Install rooftop solar or switch to a green tariff",
            "On a large electricity bill, generating even part of your own power is the "
            "single biggest long-term lever.",
            0.20 * ekg, "electricity", "☀️",
        )

    # -- household energy
    hh = inputs.get("household") or {}
    lpg = _f(hh.get("lpg_kg"))
    if lpg >= 8:
        add(
            "Use a pressure cooker and keep burners serviced",
            f"Burning about {lpg:.0f} kg of LPG per month — efficient cooking and a sealed "
            "pressure cooker cut fuel use by around 10%.",
            0.10 * lpg * LPG_FACTOR, "household", "🍳",
        )
    gas = _f(hh.get("gas_m3"))
    if gas >= 8:
        add(
            "Insulate your water heater and pipes",
            "Heat lost through bare pipes and cylinders wastes roughly 10% of gas use.",
            0.10 * gas * GAS_FACTOR, "household", "🔧",
        )
    wood = _f(hh.get("firewood_kg"))
    if wood >= 10:
        add(
            "Switch to a clean, efficient cookstove",
            "Improved stoves burn substantially less wood for the same cooking and cut "
            "indoor smoke too.",
            0.25 * wood * FIREWOOD_FACTOR, "household", "🔥",
        )

    # -- food
    food = inputs.get("food") or {}
    diet = food.get("diet") if food.get("diet") in DIETS else "moderate"
    if diet == "moderate":
        add(
            "Make two days a week vegetarian",
            "Swapping two meat days for plant-based meals is the easiest food change with "
            "an immediate payoff.",
            (2 / 7) * (DIETS["moderate"] - DIETS["vegetarian"]) * DAYS_PER_MONTH, "food", "🥗",
        )
    elif diet == "high_meat":
        add(
            "Make three days a week vegetarian",
            "A daily-meat diet is the heaviest food footprint; three plant-based days a week "
            "cuts it dramatically.",
            (3 / 7) * (DIETS["high_meat"] - DIETS["vegetarian"]) * DAYS_PER_MONTH, "food", "🥗",
        )
    elif diet == "pescatarian":
        add(
            "Go fully plant-based two days a week",
            "Fish still carries a meaningful footprint — two fully plant-based days a week "
            "brings it down.",
            (2 / 7) * (DIETS["pescatarian"] - DIETS["vegan"]) * DAYS_PER_MONTH, "food", "🌱",
        )
    food_waste = _f(food.get("food_waste_kg"))
    if food_waste >= 1.5:
        add(
            "Halve your food waste with planning and leftovers",
            f"About {food_waste:.1f} kg of food is thrown away each week — shopping lists "
            "and leftovers cut it in half.",
            0.5 * food_waste * WEEKS_PER_MONTH * FOOD_WASTE_FACTOR, "food", "🗑️",
        )

    # -- waste
    w = inputs.get("waste") or {}
    kg_week = _f(w.get("kg_week"))
    recycling = min(100.0, _f(w.get("recycling_pct")))
    if kg_week > 0 and recycling < 70:
        saving = kg_week * WEEKS_PER_MONTH * (WASTE_LANDFILL - WASTE_RECYCLED) * ((70 - recycling) / 100)
        add(
            f"Raise recycling from {recycling:.0f}% to 70%",
            "Every kilogram diverted from landfill avoids methane — the most potent "
            "greenhouse gas in your trash bin.",
            saving, "waste", "♻️",
        )
    if kg_week >= 30:
        add(
            "Compost organics and buy in bulk",
            "Organic waste is the heaviest part of most bins and composting it nearly "
            "eliminates its emissions.",
            0.10 * kg_week * WEEKS_PER_MONTH * WASTE_LANDFILL, "waste", "🌱",
        )

    # -- positive reinforcement when few savings are available
    if len(recs) < 3:
        low_carbon = _f(tr.get("bus_km")) + _f(tr.get("train_km")) + _f(tr.get("cycling_km"))
        if low_carbon > 0:
            recs.append({
                "title": "Your travel mix is already low-carbon",
                "detail": f"{low_carbon:.0f} km/week of bus, train and cycling keeps transport "
                          "emissions down — keep it up.",
                "saving_kg": 0.0, "category": "transport", "icon": "🌿",
            })
        if recycling >= 70:
            recs.append({
                "title": "Excellent recycling rate",
                "detail": f"At {recycling:.0f}% recycled, your waste footprint is already "
                          "well below average.",
                "saving_kg": 0.0, "category": "waste", "icon": "♻️",
            })
        if diet in ("vegan", "vegetarian"):
            recs.append({
                "title": "Your diet is already low-carbon",
                "detail": "Plant-based eating is one of the strongest things a person can do "
                          "for their footprint.",
                "saving_kg": 0.0, "category": "food", "icon": "🌱",
            })

    recs.sort(key=lambda r: -r["saving_kg"])
    return recs[:7]
