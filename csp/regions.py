"""Server location list.

The base list comes from the open-source CoD Server Picker project (GPL-3.0). On top of it,
this module adds every Google Cloud region from Google's official IP list. The base list
misses several Google Cloud regions that the game uses outside North America (for example
Taiwan, Tel Aviv, Oregon and Google's Seoul site), so "Block all" did not block everything.
"""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone

BASE_URL = "https://raw.githubusercontent.com/1ukah/cod-server-picker/master/internal/regions/regions.json"
GCP_URL = "https://www.gstatic.com/ipranges/cloud.json"

# Google Cloud regions that the base list does not have.
# Each entry: (gcp region, existing location id to extend) or (gcp region, (region id, new id, name, country)).
GCP_EXTRA = [
    ("asia-northeast3", "kr-seoul"),
    ("africa-south1", "za-johannesburg"),
    ("europe-central2", "pl-warsaw"),
    ("europe-north2", "se-sweden"),
    ("europe-southwest1", "es-madrid"),
    ("europe-west4", "nl-amsterdam"),
    ("europe-west8", "it-milan"),
    ("europe-west9", "fr-paris"),
    ("us-south1", "us-dallas"),
    ("asia-east1", ("asia", "tw-taiwan", "Taiwan", "TW")),
    ("asia-northeast2", ("asia", "jp-osaka", "Osaka", "JP")),
    ("asia-south1", ("asia", "in-mumbai", "Mumbai", "IN")),
    ("asia-south2", ("asia", "in-delhi", "Delhi", "IN")),
    ("asia-southeast2", ("asia", "id-jakarta", "Jakarta", "ID")),
    ("asia-southeast3", ("asia", "th-bangkok", "Bangkok", "TH")),
    ("australia-southeast2", ("oceania", "au-melbourne", "Melbourne", "AU")),
    ("me-west1", ("middle-east", "il-tel-aviv", "Tel Aviv", "IL")),
    ("europe-west10", ("eu-central", "de-berlin", "Berlin", "DE")),
    ("europe-west12", ("eu-central", "it-turin", "Turin", "IT")),
    ("europe-west15", ("eu-central", "eu-west15", "Europe (europe-west15)", "EU")),
    ("us-east1", ("us-east", "us-south-carolina", "South Carolina", "US")),
    ("us-east7", ("us-east", "us-east7", "US East (us-east7)", "US")),
    ("northamerica-northeast1", ("us-east", "ca-montreal", "Montreal", "CA")),
    ("northamerica-northeast2", ("us-central", "ca-toronto", "Toronto", "CA")),
    ("northamerica-south1", ("us-central", "mx-queretaro", "Queretaro", "MX")),
    ("us-central2", ("us-central", "us-central2", "US Central (us-central2)", "US")),
    ("us-west1", ("us-west", "us-oregon", "Oregon", "US")),
    ("us-west4", ("us-west", "us-las-vegas", "Las Vegas", "US")),
    ("us-west8", ("us-west", "us-west8", "US West (us-west8)", "US")),
]


@dataclass
class Location:
    id: str
    name: str
    country: str
    region_id: str
    ranges: list[str]
    providers: list[str] = field(default_factory=list)
    ping_ips: list[str] = field(default_factory=list)


@dataclass
class Region:
    id: str
    name: str
    locations: list[Location]


@dataclass
class RegionList:
    generated: str
    regions: list[Region]
    gcp_scopes: dict[str, list[str]]  # every Google Cloud region -> ranges, for lookups

    def locations(self) -> list[Location]:
        return [l for r in self.regions for l in r.locations]

    def location(self, loc_id: str) -> Location | None:
        return next((l for l in self.locations() if l.id == loc_id), None)


def _fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "csp-plus"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def _gcp_ranges(gcp: dict) -> dict[str, list[str]]:
    out: dict[str, set[str]] = {}
    for p in gcp.get("prefixes", []):
        if "ipv4Prefix" in p:
            out.setdefault(p.get("scope", "global"), set()).add(p["ipv4Prefix"])
    return {k: sorted(v) for k, v in out.items()}


def build(base: dict, gcp: dict) -> dict:
    """Merges the base list and the Google Cloud list into one JSON-ready dict."""
    scopes = _gcp_ranges(gcp)
    regions = {r["id"]: r for r in base["regions"]}
    locs = {l["id"]: l for r in base["regions"] for l in r["locations"]}
    for scope, target in GCP_EXTRA:
        ranges = scopes.get(scope)
        if not ranges:
            continue
        if isinstance(target, str):
            loc = locs.get(target)
            if loc is None or f"gcp:{scope}" in loc["providers"]:
                continue
            loc["providers"].append(f"gcp:{scope}")
            loc["ranges"] = sorted(set(loc["ranges"]) | set(ranges))
        else:
            region_id, loc_id, name, country = target
            if loc_id in locs or region_id not in regions:
                continue
            loc = {"id": loc_id, "name": name, "country": country, "beacons": [],
                   "providers": [f"gcp:{scope}"], "ranges": ranges}
            regions[region_id]["locations"].append(loc)
            locs[loc_id] = loc
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base_generated": base.get("generated"),
        "regions": base["regions"],
        "gcp_scopes": scopes,
    }


def update(data_dir: str) -> RegionList:
    """Downloads both lists, merges them and saves the result in data_dir."""
    base = json.loads(_fetch(BASE_URL))
    gcp = json.loads(_fetch(GCP_URL))
    merged = build(base, gcp)
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, "regions.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(merged, f)
    os.replace(path + ".tmp", path)
    return parse(merged)


def load(data_dir: str) -> RegionList | None:
    try:
        with open(os.path.join(data_dir, "regions.json"), encoding="utf-8") as f:
            return parse(json.load(f))
    except (OSError, ValueError, KeyError):
        return None


def parse(d: dict) -> RegionList:
    regions = []
    for r in d["regions"]:
        locs = [Location(l["id"], l["name"], l.get("country", ""), r["id"], l["ranges"],
                         l.get("providers", []), l.get("pingIps", []))
                for l in r["locations"] if l.get("ranges")]
        regions.append(Region(r["id"], r["name"], locs))
    return RegionList(d.get("generated", ""), regions, d.get("gcp_scopes", {}))


class Lookup:
    """Finds the location (or the Google Cloud region) of an IPv4 address."""

    def __init__(self, rl: RegionList):
        entries = []
        for loc in rl.locations():
            for r in loc.ranges:
                n = ipaddress.ip_network(r, strict=False)
                if n.version == 4:
                    entries.append((int(n.network_address), int(n.broadcast_address), loc.name))
        for scope, ranges in rl.gcp_scopes.items():
            label = "Google global service" if scope == "global" else f"Google Cloud {scope}"
            for r in ranges:
                n = ipaddress.ip_network(r, strict=False)
                entries.append((int(n.network_address), int(n.broadcast_address), label))
        self._entries = entries
        self._cache: dict[str, str] = {}

    def find(self, ip: str) -> str:
        if ip in self._cache:
            return self._cache[ip]
        try:
            a = int(ipaddress.IPv4Address(ip))
        except ValueError:
            return ""
        best = ""
        for lo, hi, name in self._entries:
            if lo <= a <= hi:
                if not name.startswith("Google"):
                    best = name  # a named location wins over the generic Google label
                    break
                best = best or name
        self._cache[ip] = best
        return best
