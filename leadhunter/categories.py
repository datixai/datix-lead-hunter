"""Plain-word business categories mapped to OpenStreetMap tags.

Use a key from CATEGORIES (``dentist``), a group (``health``), ``all`` for
every named business, or a raw tag such as ``shop=bakery``.
"""

from __future__ import annotations

CATEGORIES: dict[str, list[str]] = {
    "dentist": ["amenity=dentist", "healthcare=dentist"],
    "doctor": ["amenity=doctors", "healthcare=doctor"],
    "clinic": ["amenity=clinic", "healthcare=clinic"],
    "hospital": ["amenity=hospital"],
    "pharmacy": ["amenity=pharmacy", "healthcare=pharmacy"],
    "veterinary": ["amenity=veterinary"],
    "restaurant": ["amenity=restaurant"],
    "cafe": ["amenity=cafe"],
    "fast_food": ["amenity=fast_food"],
    "bakery": ["shop=bakery"],
    "hotel": ["tourism=hotel", "tourism=guest_house", "tourism=motel"],
    "school": ["amenity=school", "amenity=college"],
    "university": ["amenity=university"],
    "training_centre": ["amenity=training", "office=educational_institution"],
    "gym": ["leisure=fitness_centre", "leisure=sports_centre"],
    "salon": ["shop=hairdresser", "shop=beauty"],
    "real_estate": ["office=estate_agent", "shop=estate_agent"],
    "lawyer": ["office=lawyer"],
    "accountant": ["office=accountant", "office=tax_advisor"],
    "it_company": ["office=it", "office=software", "office=telecommunication"],
    "marketing_agency": ["office=advertising_agency", "office=marketing"],
    "insurance": ["office=insurance"],
    "bank": ["amenity=bank"],
    "car_dealer": ["shop=car"],
    "car_repair": ["shop=car_repair"],
    "electronics": ["shop=electronics", "shop=mobile_phone", "shop=computer"],
    "clothes": ["shop=clothes", "shop=boutique", "shop=tailor", "craft=tailor"],
    "furniture": ["shop=furniture"],
    "hardware": ["shop=hardware", "shop=doityourself"],
    "supermarket": ["shop=supermarket", "shop=convenience"],
    "jewelry": ["shop=jewelry"],
    "travel_agency": ["shop=travel_agency", "office=travel_agent"],
    "printing": ["shop=copyshop", "craft=printer"],
    "construction": ["office=construction_company", "craft=builder"],
    "architect": ["office=architect"],
    "ngo": ["office=ngo", "office=association"],
    "factory": ["man_made=works", "industrial=factory"],
}

GROUPS: dict[str, list[str]] = {
    "health": ["dentist", "doctor", "clinic", "hospital", "pharmacy", "veterinary"],
    "food": ["restaurant", "cafe", "fast_food", "bakery"],
    "education": ["school", "university", "training_centre"],
    "professional": ["real_estate", "lawyer", "accountant", "it_company", "marketing_agency", "insurance", "architect"],
    "retail": ["electronics", "clothes", "furniture", "hardware", "supermarket", "jewelry", "car_dealer"],
}

# "all": every named shop, office, craft, healthcare place and common amenities.
ALL_KEYS = ["shop", "office", "craft", "healthcare"]
ALL_AMENITIES = (
    "restaurant|cafe|fast_food|bar|pub|bank|clinic|dentist|doctors|hospital|pharmacy|veterinary|"
    "school|college|university|kindergarten|training|driving_school|car_wash|fuel|marketplace"
)


def expand(categories: list[str]) -> list[str]:
    """Return Overpass tag selectors like ['["amenity"="dentist"]', ...]."""
    selectors: list[str] = []
    for raw in categories:
        c = raw.strip().lower().replace(" ", "_")
        if not c:
            continue
        if c == "all":
            selectors += [f'["{k}"]' for k in ALL_KEYS]
            selectors.append(f'["amenity"~"^({ALL_AMENITIES})$"]')
            selectors.append('["tourism"~"^(hotel|guest_house|motel|hostel)$"]')
            continue
        if c in GROUPS:
            selectors += expand(GROUPS[c])
            continue
        tags = CATEGORIES.get(c)
        if tags is None and "=" in c:
            tags = [c]
        if tags is None:
            raise SystemExit(
                f"Unknown category '{raw}'. Run 'leadhunter categories' or pass a raw OSM tag like shop=bakery."
            )
        for t in tags:
            k, v = t.split("=", 1)
            selectors.append(f'["{k}"="{v}"]')
    return list(dict.fromkeys(selectors))


def matcher(categories: list[str]):
    """Python version of expand() for offline .pbf files: tags -> bool."""
    import re
    pairs: set[tuple[str, str]] = set()
    keys: set[str] = set()
    regexes: list[tuple[str, "re.Pattern"]] = []
    for sel in expand(categories):
        m = re.fullmatch(r'\["([^"]+)"="([^"]+)"\]', sel)
        if m:
            pairs.add((m.group(1), m.group(2)))
            continue
        m = re.fullmatch(r'\["([^"]+)"~"([^"]+)"\]', sel)
        if m:
            regexes.append((m.group(1), re.compile(m.group(2))))
            continue
        m = re.fullmatch(r'\["([^"]+)"\]', sel)
        if m:
            keys.add(m.group(1))
    wanted_keys = keys | {k for k, _ in pairs} | {k for k, _ in regexes}

    def match(tags) -> bool:
        if "name" not in tags:
            return False
        for k in keys:
            if k in tags:
                return True
        for k, v in pairs:
            if tags.get(k) == v:
                return True
        for k, rx in regexes:
            v = tags.get(k)
            if v and rx.search(v):
                return True
        return False

    match.keys = wanted_keys  # type: ignore[attr-defined]
    return match


def label(tags: dict[str, str]) -> str | None:
    for k in ("healthcare", "amenity", "shop", "office", "craft", "tourism", "leisure", "industrial"):
        if tags.get(k) and tags[k] not in ("yes",):
            return f"{k}:{tags[k]}"
    return None
