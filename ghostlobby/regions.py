"""Server location list, for players in every region.

The base list comes from the open-source CoD Server Picker project (GPL-3.0). It was made
from recordings in North America, so it misses many provider regions that the game uses
elsewhere (for example Taiwan, Tel Aviv, Oregon and Google's Seoul site) and "Block all"
leaked. This module adds every region of the three providers the game uses, from their
official IP lists: Google Cloud, Microsoft Azure and Vultr.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

BASE_URL = "https://raw.githubusercontent.com/1ukah/cod-server-picker/master/internal/regions/regions.json"
GCP_URL = "https://www.gstatic.com/ipranges/cloud.json"
VULTR_URL = "https://geofeed.constant.com/?json"
# Microsoft publishes the Azure list each week under a new file name (the date).
AZURE_URL = "https://download.microsoft.com/download/7/1/D/71D86715-5596-4529-9B13-DA13A5DE5B63/ServiceTags_Public_{date}.json"

# New locations: id -> (region id, name, country)
NEW = {
    "tw-taiwan": ("asia", "Taiwan", "TW"), "jp-osaka": ("asia", "Osaka", "JP"),
    "in-mumbai": ("asia", "Mumbai", "IN"), "in-delhi": ("asia", "Delhi", "IN"),
    "in-pune": ("asia", "Pune", "IN"), "in-chennai": ("asia", "Chennai", "IN"),
    "in-hyderabad": ("asia", "Hyderabad", "IN"), "in-bangalore": ("asia", "Bangalore", "IN"),
    "in-nagpur": ("asia", "Nagpur", "IN"), "in-jamnagar": ("asia", "Jamnagar", "IN"),
    "id-jakarta": ("asia", "Jakarta", "ID"), "th-bangkok": ("asia", "Bangkok", "TH"),
    "my-kuala-lumpur": ("asia", "Kuala Lumpur", "MY"), "kr-busan": ("asia", "Busan", "KR"),
    "au-melbourne": ("oceania", "Melbourne", "AU"), "au-canberra": ("oceania", "Canberra", "AU"),
    "nz-auckland": ("oceania", "Auckland", "NZ"),
    "il-tel-aviv": ("middle-east", "Tel Aviv", "IL"), "ae-dubai": ("middle-east", "Dubai", "AE"),
    "ae-abu-dhabi": ("middle-east", "Abu Dhabi", "AE"),
    "za-cape-town": ("africa", "Cape Town", "ZA"),
    "ie-ireland": ("eu-west", "Ireland", "IE"), "gb-cardiff": ("eu-west", "Cardiff", "GB"),
    "gb-manchester": ("eu-west", "Manchester", "GB"), "fr-marseille": ("eu-west", "Marseille", "FR"),
    "de-berlin": ("eu-central", "Berlin", "DE"), "it-turin": ("eu-central", "Turin", "IT"),
    "ch-geneva": ("eu-central", "Geneva", "CH"), "at-vienna": ("eu-central", "Vienna", "AT"),
    "eu-west15": ("eu-central", "Europe (europe-west15)", "EU"),
    "dk-copenhagen": ("eu-north", "Copenhagen", "DK"), "no-oslo": ("eu-north", "Oslo", "NO"),
    "no-stavanger": ("eu-north", "Stavanger", "NO"),
    "br-rio": ("south-america", "Rio de Janeiro", "BR"), "br-northeast": ("south-america", "Brazil Northeast", "BR"),
    "us-south-carolina": ("us-east", "South Carolina", "US"), "us-east7": ("us-east", "US East (us-east7)", "US"),
    "ca-montreal": ("us-east", "Montreal", "CA"), "ca-quebec": ("us-east", "Quebec City", "CA"),
    "ca-toronto": ("us-central", "Toronto", "CA"), "mx-queretaro": ("us-central", "Queretaro", "MX"),
    "us-central2": ("us-central", "US Central (us-central2)", "US"), "us-san-antonio": ("us-central", "San Antonio", "US"),
    "us-minneapolis": ("us-central", "Minneapolis", "US"), "us-kansas-city": ("us-central", "Kansas City", "US"),
    "us-azure-other": ("us-central", "US (other Azure regions)", "US"),
    "us-oregon": ("us-west", "Oregon", "US"), "us-las-vegas": ("us-west", "Las Vegas", "US"),
    "us-west8": ("us-west", "US West (us-west8)", "US"), "us-honolulu": ("us-west", "Honolulu", "US"),
}

# Provider region -> location id. Provider regions that the base list already has are skipped.
MAP = {
    # Google Cloud
    "gcp:asia-northeast3": "kr-seoul", "gcp:africa-south1": "za-johannesburg",
    "gcp:europe-central2": "pl-warsaw", "gcp:europe-north2": "se-sweden",
    "gcp:europe-southwest1": "es-madrid", "gcp:europe-west4": "nl-amsterdam",
    "gcp:europe-west8": "it-milan", "gcp:europe-west9": "fr-paris", "gcp:us-south1": "us-dallas",
    "gcp:asia-east1": "tw-taiwan", "gcp:asia-northeast2": "jp-osaka", "gcp:asia-south1": "in-mumbai",
    "gcp:asia-south2": "in-delhi", "gcp:asia-southeast2": "id-jakarta", "gcp:asia-southeast3": "th-bangkok",
    "gcp:australia-southeast2": "au-melbourne", "gcp:me-west1": "il-tel-aviv",
    "gcp:europe-west10": "de-berlin", "gcp:europe-west12": "it-turin", "gcp:europe-west15": "eu-west15",
    "gcp:us-east1": "us-south-carolina", "gcp:us-east7": "us-east7",
    "gcp:northamerica-northeast1": "ca-montreal", "gcp:northamerica-northeast2": "ca-toronto",
    "gcp:northamerica-south1": "mx-queretaro", "gcp:us-central2": "us-central2",
    "gcp:us-west1": "us-oregon", "gcp:us-west4": "us-las-vegas", "gcp:us-west8": "us-west8",
    # Microsoft Azure
    "azure:centralus": "us-iowa", "azure:southcentralus": "us-san-antonio",
    "azure:southcentralus2": "us-san-antonio", "azure:canadacentral": "ca-toronto",
    "azure:canadaeast": "ca-quebec", "azure:mexicocentral": "mx-queretaro",
    "azure:brazilse": "br-rio", "azure:brazilne": "br-northeast", "azure:chilec": "cl-santiago",
    "azure:ukwest": "gb-cardiff", "azure:northeurope": "ie-ireland", "azure:northeurope2": "ie-ireland",
    "azure:westeurope": "nl-amsterdam", "azure:southfrance": "fr-marseille", "azure:germanyn": "de-berlin",
    "azure:switzerlandn": "ch-zurich", "azure:switzerlandw": "ch-geneva", "azure:austriaeast": "at-vienna",
    "azure:belgiumcentral": "be-belgium", "azure:denmarkeast": "dk-copenhagen",
    "azure:norwaye": "no-oslo", "azure:norwayw": "no-stavanger", "azure:swedensouth": "se-sweden",
    "azure:uaenorth": "ae-dubai", "azure:uaecentral": "ae-abu-dhabi", "azure:qatarcentral": "qa-doha",
    "azure:saudiarabiaeast": "sa-dammam", "azure:israelcentral": "il-tel-aviv",
    "azure:israelnorthwest": "il-tel-aviv", "azure:southafricawest": "za-cape-town",
    "azure:centralindia": "in-pune", "azure:southindia": "in-chennai", "azure:westindia": "in-mumbai",
    "azure:indiasouthcentral": "in-hyderabad", "azure:jioindiacentral": "in-nagpur",
    "azure:jioindiawest": "in-jamnagar", "azure:japanwest": "jp-osaka", "azure:koreasouth": "kr-busan",
    "azure:taiwannorth": "tw-taiwan", "azure:taiwannorthwest": "tw-taiwan",
    "azure:indonesiacentral": "id-jakarta", "azure:malaysiawest": "my-kuala-lumpur",
    "azure:malaysiasouth": "my-kuala-lumpur", "azure:southeastasia3": "sg-singapore",
    "azure:australiaeast": "au-sydney", "azure:australiasoutheast": "au-melbourne",
    "azure:australiacentral": "au-canberra", "azure:australiacentral2": "au-canberra",
    "azure:newzealandnorth": "nz-auckland",
    # Vultr (key = country-city, as in the base list)
    "vultr:au-port-melbourne": "au-melbourne", "vultr:ca-toronto": "ca-toronto",
    "vultr:gb-swinton": "gb-manchester", "vultr:il-rosh-haayin": "il-tel-aviv",
    "vultr:in-bangalore": "in-bangalore", "vultr:in-mumbai": "in-mumbai", "vultr:in-noida": "in-delhi",
    "vultr:jp-osaka": "jp-osaka", "vultr:mx-santiago-de-queretaro": "mx-queretaro",
    "vultr:se-spanga": "se-sweden", "vultr:us-chicago": "us-chicago", "vultr:us-eagan": "us-minneapolis",
    "vultr:us-honolulu": "us-honolulu", "vultr:us-kansas-city": "us-kansas-city",
    "vultr:us-springfield": "us-ohio",
}
# Azure regions with no public city (new, test or staging): grouped in one location.
AZURE_OTHER = "us-azure-other"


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
    scopes: dict[str, list[str]]  # every provider region -> ranges, for lookups

    def locations(self) -> list[Location]:
        return [l for r in self.regions for l in r.locations]

    def location(self, loc_id: str) -> Location | None:
        return next((l for l in self.locations() if l.id == loc_id), None)


def _fetch(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "GhostLobby"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _v4(prefixes) -> list[str]:
    return sorted({p for p in prefixes if ":" not in p})


def provider_scopes(gcp: dict | None, azure: dict | None, vultr: dict | None) -> dict[str, list[str]]:
    """Every provider region -> its IPv4 ranges."""
    out: dict[str, set[str]] = {}
    for p in (gcp or {}).get("prefixes", []):
        if "ipv4Prefix" in p:
            out.setdefault("gcp:" + p.get("scope", "global"), set()).add(p["ipv4Prefix"])
    for v in (azure or {}).get("values", []):
        if v.get("name", "").startswith("AzureCloud.") and v["name"] != "AzureCloud":
            out.setdefault("azure:" + v["name"][11:], set()).update(_v4(v["properties"]["addressPrefixes"]))
    for sn in (vultr or {}).get("subnets", []):
        if ":" in sn.get("ip_prefix", ":"):
            continue
        city = re.sub(r"[^a-z0-9]+", "-", sn.get("city", "").lower()).strip("-")
        out.setdefault(f"vultr:{sn.get('alpha2code', '').lower()}-{city}", set()).add(sn["ip_prefix"])
    return {k: sorted(v) for k, v in out.items() if v}


def build(base: dict, scopes: dict[str, list[str]]) -> dict:
    """Adds every provider region that the base list misses to a location."""
    regions = {r["id"]: r for r in base["regions"]}
    locs = {l["id"]: l for r in base["regions"] for l in r["locations"]}
    known = {p for l in locs.values() for p in l.get("providers", [])}
    for key in sorted(scopes):
        if key in known or key == "gcp:global":
            continue
        target = MAP.get(key)
        if target is None and key.startswith("azure:"):
            target = AZURE_OTHER
        if target is None:
            continue
        loc = locs.get(target)
        if loc is None:
            region_id, name, country = NEW[target]
            if region_id not in regions:
                continue
            loc = {"id": target, "name": name, "country": country, "beacons": [], "providers": [], "ranges": []}
            regions[region_id]["locations"].append(loc)
            locs[target] = loc
        loc["providers"].append(key)
        loc["ranges"] = sorted(set(loc["ranges"]) | set(scopes[key]))
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base_generated": base.get("generated"),
        "regions": base["regions"],
        "scopes": scopes,
    }


def _fetch_azure() -> dict | None:
    day = datetime.now(timezone.utc).date()
    for i in range(0, 42):
        d = (day - timedelta(days=i)).strftime("%Y%m%d")
        try:
            return json.loads(_fetch(AZURE_URL.format(date=d), timeout=60))
        except urllib.error.HTTPError:
            continue
    return None


def update(data_dir: str) -> RegionList:
    """Downloads all lists, merges them and saves the result in data_dir."""
    base = json.loads(_fetch(BASE_URL))
    gcp = json.loads(_fetch(GCP_URL))
    try:
        vultr = json.loads(_fetch(VULTR_URL))
    except (OSError, ValueError):
        vultr = None
    try:
        azure = _fetch_azure()
    except (OSError, ValueError):
        azure = None
    merged = build(base, provider_scopes(gcp, azure, vultr))
    merged["sources"] = {"gcp": True, "azure": azure is not None, "vultr": vultr is not None}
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
    return RegionList(d.get("generated", ""), regions, d.get("scopes", {}))


class Lookup:
    """Finds the location (or the Google Cloud region) of an IPv4 address."""

    def __init__(self, rl: RegionList):
        entries = []
        for loc in rl.locations():
            for r in loc.ranges:
                n = ipaddress.ip_network(r, strict=False)
                if n.version == 4:
                    entries.append((int(n.network_address), int(n.broadcast_address), loc.name))
        n_locs = len(entries)
        names = {"gcp": "Google Cloud", "azure": "Azure", "vultr": "Vultr"}
        for scope, ranges in rl.scopes.items():
            prov, _, reg = scope.partition(":")
            label = "Google global service" if scope == "gcp:global" else f"{names.get(prov, prov)} {reg}"
            for r in ranges:
                n = ipaddress.ip_network(r, strict=False)
                entries.append((int(n.network_address), int(n.broadcast_address), label))
        self._entries = entries
        self._generic = {e[2] for e in entries[n_locs:]}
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
                if name not in self._generic:
                    best = name  # a named location wins over a generic provider label
                    break
                best = best or name
        self._cache[ip] = best
        return best
