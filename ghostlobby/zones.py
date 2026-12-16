"""Local time at each server location, without extra packages.

Windows Python has no time zone database by default, so this module keeps the standard
UTC offset of each location and the daylight saving rule that applies to it.
Empty lobbies are most likely in the local night, so the app uses this to show which
locations are "quiet now".
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

QUIET_START, QUIET_END = 2, 7  # local hours with the fewest players

# location id prefix or id -> (standard UTC offset in hours, DST rule)
ZONES: dict[str, tuple[float, str]] = {
    "us-virginia": (-5, "us"), "us-new-jersey": (-5, "us"), "us-ohio": (-5, "us"),
    "us-atlanta": (-5, "us"), "us-miami": (-5, "us"), "us-south-carolina": (-5, "us"),
    "us-east7": (-6, "us"), "ca-montreal": (-5, "us"), "ca-toronto": (-5, "us"),
    "us-chicago": (-6, "us"), "us-iowa": (-6, "us"), "us-st-louis": (-6, "us"),
    "us-dallas": (-6, "us"), "us-central2": (-6, "us"), "mx-queretaro": (-6, ""),
    "us-seattle": (-8, "us"), "us-bay-area": (-8, "us"), "us-los-angeles": (-8, "us"),
    "us-oregon": (-8, "us"), "us-las-vegas": (-8, "us"), "us-west8": (-7, ""),
    "us-phoenix": (-7, ""), "us-salt-lake-city": (-7, "us"), "us-wyoming": (-7, "us"),
    "br-sao-paulo": (-3, ""), "cl-santiago": (-4, "cl"),
    "gb-london": (0, "eu"), "fr-paris": (1, "eu"), "be-belgium": (1, "eu"),
    "nl-amsterdam": (1, "eu"), "es-madrid": (1, "eu"), "de-frankfurt": (1, "eu"),
    "de-berlin": (1, "eu"), "ch-zurich": (1, "eu"), "it-milan": (1, "eu"),
    "it-turin": (1, "eu"), "eu-west15": (1, "eu"), "pl-warsaw": (1, "eu"),
    "fi-finland": (2, "eu"), "se-sweden": (1, "eu"),
    "qa-doha": (3, ""), "sa-dammam": (3, ""), "il-tel-aviv": (2, "il"),
    "za-johannesburg": (2, ""),
    "jp-tokyo": (9, ""), "jp-osaka": (9, ""), "kr-seoul": (9, ""), "tw-taiwan": (8, ""),
    "hk-hong-kong": (8, ""), "sg-singapore": (8, ""), "id-jakarta": (7, ""),
    "th-bangkok": (7, ""), "in-mumbai": (5.5, ""), "in-delhi": (5.5, ""),
    "au-sydney": (10, "au"), "au-melbourne": (10, "au"), "au-canberra": (10, "au"),
    "nz-auckland": (12, "nz"),
    "in-pune": (5.5, ""), "in-chennai": (5.5, ""), "in-hyderabad": (5.5, ""),
    "in-bangalore": (5.5, ""), "in-nagpur": (5.5, ""), "in-jamnagar": (5.5, ""),
    "my-kuala-lumpur": (8, ""), "kr-busan": (9, ""),
    "ae-dubai": (4, ""), "ae-abu-dhabi": (4, ""), "za-cape-town": (2, ""),
    "ie-ireland": (0, "eu"), "gb-cardiff": (0, "eu"), "gb-manchester": (0, "eu"),
    "fr-marseille": (1, "eu"), "ch-geneva": (1, "eu"), "at-vienna": (1, "eu"),
    "dk-copenhagen": (1, "eu"), "no-oslo": (1, "eu"), "no-stavanger": (1, "eu"),
    "br-rio": (-3, ""), "br-northeast": (-3, ""),
    "ca-quebec": (-5, "us"), "us-san-antonio": (-6, "us"), "us-minneapolis": (-6, "us"),
    "us-kansas-city": (-6, "us"), "us-azure-other": (-6, "us"), "us-honolulu": (-10, ""),
    "ca-calgary": (-7, "us"), "us-denver": (-7, "us"), "ar-buenos-aires": (-3, ""),
    "lu-luxembourg": (1, "eu"), "ro-bucharest": (2, "eu"), "bg-sofia": (2, "eu"),
    "ua-kyiv": (2, "eu"), "bh-bahrain": (3, ""),
}


def _nth_sunday(year: int, month: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_sunday(year: int, month: int) -> date:
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def _dst(rule: str, now_utc: datetime, std: float) -> bool:
    local = (now_utc + timedelta(hours=std)).date()
    y = local.year
    if rule == "us":
        return _nth_sunday(y, 3, 2) <= local < _nth_sunday(y, 11, 1)
    if rule == "eu":
        return _last_sunday(y, 3) <= local < _last_sunday(y, 10)
    if rule == "il":
        return _last_sunday(y, 3) - timedelta(days=2) <= local < _last_sunday(y, 10)
    if rule == "au":  # southern hemisphere: on from October to April
        return not (_nth_sunday(y, 4, 1) <= local < _nth_sunday(y, 10, 1))
    if rule == "nz":  # New Zealand: on from late September to April
        return not (_nth_sunday(y, 4, 1) <= local < _last_sunday(y, 9))
    if rule == "cl":  # Chile: on from September to April
        return not (_nth_sunday(y, 4, 1) <= local < _nth_sunday(y, 9, 1))
    return False


def local_time(loc_id: str, now_utc: datetime | None = None) -> datetime | None:
    z = ZONES.get(loc_id)
    if z is None:
        return None
    now_utc = now_utc or datetime.now(timezone.utc)
    std, rule = z
    off = std + (1 if rule and _dst(rule, now_utc, std) else 0)
    return now_utc + timedelta(hours=off)


def is_quiet(loc_id: str, now_utc: datetime | None = None) -> bool | None:
    t = local_time(loc_id, now_utc)
    if t is None:
        return None
    return QUIET_START <= t.hour < QUIET_END
