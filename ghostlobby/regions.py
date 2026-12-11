"""Server location list, for players in every region.

GhostLobby builds its list only from the official IP lists of the three cloud providers that
Call of Duty uses: Google Cloud, Microsoft Azure and Vultr. Each provider region is assigned
to a city below, so every region is covered and "Block all" doesn't leak.
"""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re

GCP_URL = "https://www.gstatic.com/ipranges/cloud.json"
VULTR_URL = "https://geofeed.constant.com/?json"
# Microsoft publishes the Azure list each week under a new file name (the date).
AZURE_URL = "https://download.microsoft.com/download/7/1/D/71D86715-5596-4529-9B13-DA13A5DE5B63/ServiceTags_Public_{date}.json"

REGIONS = [
    ('us-east', 'US East'),
    ('us-central', 'US Central'),
    ('us-west', 'US West'),
    ('south-america', 'South America'),
    ('eu-west', 'Europe West'),
    ('eu-central', 'Europe Central'),
    ('eu-north', 'Europe North'),
    ('middle-east', 'Middle East'),
    ('africa', 'Africa'),
    ('asia', 'Asia'),
    ('oceania', 'Oceania'),
    ('other', 'Other'),
]

# Location id -> (region id, name, country)
LOCATIONS = {
    # Other
    'new-regions': ('other', 'New provider regions', ''),
    # US East
    'us-virginia': ('us-east', 'Virginia', 'US'),
    'us-new-jersey': ('us-east', 'New Jersey', 'US'),
    'us-ohio': ('us-east', 'Ohio', 'US'),
    'us-atlanta': ('us-east', 'Atlanta', 'US'),
    'us-miami': ('us-east', 'Miami', 'US'),
    'ca-quebec': ('us-east', 'Quebec City', 'CA'),
    'ca-montreal': ('us-east', 'Montreal', 'CA'),
    'us-south-carolina': ('us-east', 'South Carolina', 'US'),
    'us-east7': ('us-east', 'US East (us-east7)', 'US'),
    # US Central
    'us-chicago': ('us-central', 'Chicago', 'US'),
    'us-iowa': ('us-central', 'Iowa', 'US'),
    'us-st-louis': ('us-central', 'St. Louis', 'US'),
    'us-dallas': ('us-central', 'Dallas', 'US'),
    'ca-toronto': ('us-central', 'Toronto', 'CA'),
    'us-azure-other': ('us-central', 'US (other Azure regions)', 'US'),
    'mx-queretaro': ('us-central', 'Queretaro', 'MX'),
    'us-san-antonio': ('us-central', 'San Antonio', 'US'),
    'us-central2': ('us-central', 'US Central (us-central2)', 'US'),
    'us-minneapolis': ('us-central', 'Minneapolis', 'US'),
    'us-kansas-city': ('us-central', 'Kansas City', 'US'),
    # US West
    'us-seattle': ('us-west', 'Washington State', 'US'),
    'us-bay-area': ('us-west', 'San Francisco Bay Area', 'US'),
    'us-los-angeles': ('us-west', 'Los Angeles', 'US'),
    'us-phoenix': ('us-west', 'Phoenix', 'US'),
    'us-salt-lake-city': ('us-west', 'Salt Lake City', 'US'),
    'us-wyoming': ('us-west', 'Wyoming', 'US'),
    'us-oregon': ('us-west', 'Oregon', 'US'),
    'us-las-vegas': ('us-west', 'Las Vegas', 'US'),
    'us-west8': ('us-west', 'US West (us-west8)', 'US'),
    'us-honolulu': ('us-west', 'Honolulu', 'US'),
    # South America
    'br-sao-paulo': ('south-america', 'Sao Paulo', 'BR'),
    'cl-santiago': ('south-america', 'Santiago', 'CL'),
    'br-northeast': ('south-america', 'Brazil Northeast', 'BR'),
    'br-rio': ('south-america', 'Rio de Janeiro', 'BR'),
    # Europe West
    'gb-london': ('eu-west', 'London', 'GB'),
    'fr-paris': ('eu-west', 'Paris', 'FR'),
    'be-belgium': ('eu-west', 'Belgium', 'BE'),
    'nl-amsterdam': ('eu-west', 'Amsterdam', 'NL'),
    'es-madrid': ('eu-west', 'Madrid', 'ES'),
    'ie-ireland': ('eu-west', 'Ireland', 'IE'),
    'fr-marseille': ('eu-west', 'Marseille', 'FR'),
    'gb-cardiff': ('eu-west', 'Cardiff', 'GB'),
    'gb-manchester': ('eu-west', 'Manchester', 'GB'),
    # Europe Central
    'de-frankfurt': ('eu-central', 'Frankfurt', 'DE'),
    'ch-zurich': ('eu-central', 'Zurich', 'CH'),
    'it-milan': ('eu-central', 'Milan', 'IT'),
    'pl-warsaw': ('eu-central', 'Warsaw', 'PL'),
    'at-vienna': ('eu-central', 'Vienna', 'AT'),
    'de-berlin': ('eu-central', 'Berlin', 'DE'),
    'ch-geneva': ('eu-central', 'Geneva', 'CH'),
    'it-turin': ('eu-central', 'Turin', 'IT'),
    'eu-west15': ('eu-central', 'Europe (europe-west15)', 'EU'),
    # Europe North
    'fi-finland': ('eu-north', 'Finland', 'FI'),
    'se-sweden': ('eu-north', 'Sweden', 'SE'),
    'dk-copenhagen': ('eu-north', 'Copenhagen', 'DK'),
    'no-oslo': ('eu-north', 'Oslo', 'NO'),
    'no-stavanger': ('eu-north', 'Stavanger', 'NO'),
    # Middle East
    'qa-doha': ('middle-east', 'Doha', 'QA'),
    'sa-dammam': ('middle-east', 'Dammam', 'SA'),
    'il-tel-aviv': ('middle-east', 'Tel Aviv', 'IL'),
    'ae-abu-dhabi': ('middle-east', 'Abu Dhabi', 'AE'),
    'ae-dubai': ('middle-east', 'Dubai', 'AE'),
    # Africa
    'za-johannesburg': ('africa', 'Johannesburg', 'ZA'),
    'za-cape-town': ('africa', 'Cape Town', 'ZA'),
    # Asia
    'jp-tokyo': ('asia', 'Tokyo', 'JP'),
    'kr-seoul': ('asia', 'Seoul', 'KR'),
    'hk-hong-kong': ('asia', 'Hong Kong', 'HK'),
    'sg-singapore': ('asia', 'Singapore', 'SG'),
    'in-pune': ('asia', 'Pune', 'IN'),
    'in-hyderabad': ('asia', 'Hyderabad', 'IN'),
    'id-jakarta': ('asia', 'Jakarta', 'ID'),
    'jp-osaka': ('asia', 'Osaka', 'JP'),
    'in-nagpur': ('asia', 'Nagpur', 'IN'),
    'in-jamnagar': ('asia', 'Jamnagar', 'IN'),
    'kr-busan': ('asia', 'Busan', 'KR'),
    'my-kuala-lumpur': ('asia', 'Kuala Lumpur', 'MY'),
    'in-chennai': ('asia', 'Chennai', 'IN'),
    'tw-taiwan': ('asia', 'Taiwan', 'TW'),
    'in-mumbai': ('asia', 'Mumbai', 'IN'),
    'in-delhi': ('asia', 'Delhi', 'IN'),
    'th-bangkok': ('asia', 'Bangkok', 'TH'),
    'in-bangalore': ('asia', 'Bangalore', 'IN'),
    # Oceania
    'au-sydney': ('oceania', 'Sydney', 'AU'),
    'au-canberra': ('oceania', 'Canberra', 'AU'),
    'au-melbourne': ('oceania', 'Melbourne', 'AU'),
    'nz-auckland': ('oceania', 'Auckland', 'NZ'),
}

# Provider region -> location id. Azure regions not listed here go to AZURE_OTHER.
PROVIDERS = {
    # Google Cloud
    'gcp:africa-south1': 'za-johannesburg',
    'gcp:asia-east1': 'tw-taiwan',
    'gcp:asia-east2': 'hk-hong-kong',
    'gcp:asia-northeast1': 'jp-tokyo',
    'gcp:asia-northeast2': 'jp-osaka',
    'gcp:asia-northeast3': 'kr-seoul',
    'gcp:asia-south1': 'in-mumbai',
    'gcp:asia-south2': 'in-delhi',
    'gcp:asia-southeast1': 'sg-singapore',
    'gcp:asia-southeast2': 'id-jakarta',
    'gcp:asia-southeast3': 'th-bangkok',
    'gcp:australia-southeast1': 'au-sydney',
    'gcp:australia-southeast2': 'au-melbourne',
    'gcp:europe-central2': 'pl-warsaw',
    'gcp:europe-north1': 'fi-finland',
    'gcp:europe-north2': 'se-sweden',
    'gcp:europe-southwest1': 'es-madrid',
    'gcp:europe-west1': 'be-belgium',
    'gcp:europe-west10': 'de-berlin',
    'gcp:europe-west12': 'it-turin',
    'gcp:europe-west15': 'eu-west15',
    'gcp:europe-west2': 'gb-london',
    'gcp:europe-west3': 'de-frankfurt',
    'gcp:europe-west4': 'nl-amsterdam',
    'gcp:europe-west6': 'ch-zurich',
    'gcp:europe-west8': 'it-milan',
    'gcp:europe-west9': 'fr-paris',
    'gcp:me-central1': 'qa-doha',
    'gcp:me-central2': 'sa-dammam',
    'gcp:me-west1': 'il-tel-aviv',
    'gcp:northamerica-northeast1': 'ca-montreal',
    'gcp:northamerica-northeast2': 'ca-toronto',
    'gcp:northamerica-south1': 'mx-queretaro',
    'gcp:southamerica-east1': 'br-sao-paulo',
    'gcp:southamerica-west1': 'cl-santiago',
    'gcp:us-central1': 'us-iowa',
    'gcp:us-central2': 'us-central2',
    'gcp:us-east1': 'us-south-carolina',
    'gcp:us-east4': 'us-virginia',
    'gcp:us-east5': 'us-ohio',
    'gcp:us-east7': 'us-east7',
    'gcp:us-south1': 'us-dallas',
    'gcp:us-west1': 'us-oregon',
    'gcp:us-west2': 'us-los-angeles',
    'gcp:us-west3': 'us-salt-lake-city',
    'gcp:us-west4': 'us-las-vegas',
    'gcp:us-west8': 'us-west8',
    # Microsoft Azure
    'azure:australiacentral': 'au-canberra',
    'azure:australiacentral2': 'au-canberra',
    'azure:australiaeast': 'au-sydney',
    'azure:australiasoutheast': 'au-melbourne',
    'azure:austriaeast': 'at-vienna',
    'azure:belgiumcentral': 'be-belgium',
    'azure:brazilne': 'br-northeast',
    'azure:brazilse': 'br-rio',
    'azure:brazilsouth': 'br-sao-paulo',
    'azure:canadacentral': 'ca-toronto',
    'azure:canadaeast': 'ca-quebec',
    'azure:centralfrance': 'fr-paris',
    'azure:centralindia': 'in-pune',
    'azure:centralus': 'us-iowa',
    'azure:chilec': 'cl-santiago',
    'azure:denmarkeast': 'dk-copenhagen',
    'azure:eastasia': 'hk-hong-kong',
    'azure:eastus': 'us-virginia',
    'azure:eastus2': 'us-virginia',
    'azure:germanyn': 'de-berlin',
    'azure:germanywc': 'de-frankfurt',
    'azure:indiasouthcentral': 'in-hyderabad',
    'azure:indonesiacentral': 'id-jakarta',
    'azure:israelcentral': 'il-tel-aviv',
    'azure:israelnorthwest': 'il-tel-aviv',
    'azure:italynorth': 'it-milan',
    'azure:japaneast': 'jp-tokyo',
    'azure:japanwest': 'jp-osaka',
    'azure:jioindiacentral': 'in-nagpur',
    'azure:jioindiawest': 'in-jamnagar',
    'azure:koreacentral': 'kr-seoul',
    'azure:koreasouth': 'kr-busan',
    'azure:malaysiasouth': 'my-kuala-lumpur',
    'azure:malaysiawest': 'my-kuala-lumpur',
    'azure:mexicocentral': 'mx-queretaro',
    'azure:newzealandnorth': 'nz-auckland',
    'azure:northcentralus': 'us-chicago',
    'azure:northeurope': 'ie-ireland',
    'azure:northeurope2': 'ie-ireland',
    'azure:norwaye': 'no-oslo',
    'azure:norwayw': 'no-stavanger',
    'azure:polandcentral': 'pl-warsaw',
    'azure:qatarcentral': 'qa-doha',
    'azure:saudiarabiaeast': 'sa-dammam',
    'azure:southafricanorth': 'za-johannesburg',
    'azure:southafricawest': 'za-cape-town',
    'azure:southcentralus': 'us-san-antonio',
    'azure:southcentralus2': 'us-san-antonio',
    'azure:southeastasia': 'sg-singapore',
    'azure:southeastasia3': 'sg-singapore',
    'azure:southfrance': 'fr-marseille',
    'azure:southindia': 'in-chennai',
    'azure:spaincentral': 'es-madrid',
    'azure:swedencentral': 'se-sweden',
    'azure:swedensouth': 'se-sweden',
    'azure:switzerlandn': 'ch-zurich',
    'azure:switzerlandw': 'ch-geneva',
    'azure:taiwannorth': 'tw-taiwan',
    'azure:taiwannorthwest': 'tw-taiwan',
    'azure:uaecentral': 'ae-abu-dhabi',
    'azure:uaenorth': 'ae-dubai',
    'azure:uksouth': 'gb-london',
    'azure:ukwest': 'gb-cardiff',
    'azure:westcentralus': 'us-wyoming',
    'azure:westeurope': 'nl-amsterdam',
    'azure:westindia': 'in-mumbai',
    'azure:westus': 'us-bay-area',
    'azure:westus2': 'us-seattle',
    'azure:westus3': 'us-phoenix',
    # Vultr (country-city from its geofeed)
    'vultr:au-alexandria': 'au-sydney',
    'vultr:au-port-melbourne': 'au-melbourne',
    'vultr:br-osasco': 'br-sao-paulo',
    'vultr:ca-toronto': 'ca-toronto',
    'vultr:cl-santiago': 'cl-santiago',
    'vultr:de-frankfurt': 'de-frankfurt',
    'vultr:es-madrid': 'es-madrid',
    'vultr:fr-aubervilliers': 'fr-paris',
    'vultr:gb-london': 'gb-london',
    'vultr:gb-swinton': 'gb-manchester',
    'vultr:il-rosh-haayin': 'il-tel-aviv',
    'vultr:in-bangalore': 'in-bangalore',
    'vultr:in-mumbai': 'in-mumbai',
    'vultr:in-noida': 'in-delhi',
    'vultr:it-milan': 'it-milan',
    'vultr:jp-osaka': 'jp-osaka',
    'vultr:jp-shinagawa-ku': 'jp-tokyo',
    'vultr:kr-seoul': 'kr-seoul',
    'vultr:mx-santiago-de-queretaro': 'mx-queretaro',
    'vultr:nl-amsterdam': 'nl-amsterdam',
    'vultr:pl-warsaw': 'pl-warsaw',
    'vultr:se-spanga': 'se-sweden',
    'vultr:sg-singapore': 'sg-singapore',
    'vultr:us-atlanta': 'us-atlanta',
    'vultr:us-dallas': 'us-dallas',
    'vultr:us-eagan': 'us-minneapolis',
    'vultr:us-chicago': 'us-chicago',
    'vultr:us-elk-grove-village': 'us-chicago',
    'vultr:us-honolulu': 'us-honolulu',
    'vultr:us-kansas-city': 'us-kansas-city',
    'vultr:us-kent': 'us-seattle',
    'vultr:us-los-angeles': 'us-los-angeles',
    'vultr:us-maryland-heights': 'us-st-louis',
    'vultr:us-miami': 'us-miami',
    'vultr:us-piscataway': 'us-new-jersey',
    'vultr:us-santa-clara': 'us-bay-area',
    'vultr:us-springfield': 'us-ohio',
    'vultr:za-isando-gauteng': 'za-johannesburg',
}


# Azure regions with no public city (new, test or staging): grouped in one location.
AZURE_OTHER = "us-azure-other"
# Google Cloud or Vultr regions that are newer than this version of the list.
NEW_REGIONS = "new-regions"

# Vultr's official speed test servers, used by Test ping. Google Cloud and Azure have none.
PING = {
    "us-new-jersey": "nj-us", "us-chicago": "il-us", "us-atlanta": "ga-us", "us-miami": "fl-us",
    "us-dallas": "tx-us", "us-seattle": "wa-us", "us-los-angeles": "lax-ca-us", "us-bay-area": "sjo-ca-us",
    "us-honolulu": "hon-hi-us", "ca-toronto": "tor-ca", "mx-queretaro": "mex-mx", "br-sao-paulo": "sao-br",
    "cl-santiago": "scl-cl", "gb-london": "lon-gb", "gb-manchester": "man-uk", "fr-paris": "par-fr",
    "nl-amsterdam": "ams-nl", "de-frankfurt": "fra-de", "es-madrid": "mad-es", "pl-warsaw": "waw-pl",
    "se-sweden": "sto-se", "il-tel-aviv": "tlv-il", "za-johannesburg": "jnb-za", "in-mumbai": "bom-in",
    "in-delhi": "del-in", "in-bangalore": "blr-in", "sg-singapore": "sgp", "jp-tokyo": "hnd-jp",
    "jp-osaka": "osk-jp", "kr-seoul": "sel-kor", "au-sydney": "syd-au", "au-melbourne": "mel-au",
}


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


def provider_scopes(gcp: dict | None, azure: dict | None, vultr: dict | None) -> dict[str, list[str]]:
    """Every provider region -> its IP ranges (IPv4 and IPv6)."""
    out: dict[str, set[str]] = {}
    for p in (gcp or {}).get("prefixes", []):
        prefix = p.get("ipv4Prefix") or p.get("ipv6Prefix")
        if prefix:
            out.setdefault("gcp:" + p.get("scope", "global"), set()).add(prefix)
    for v in (azure or {}).get("values", []):
        if v.get("name", "").startswith("AzureCloud.") and v["name"] != "AzureCloud":
            out.setdefault("azure:" + v["name"][11:], set()).update(v["properties"]["addressPrefixes"])
    for sn in (vultr or {}).get("subnets", []):
        if not sn.get("ip_prefix"):
            continue
        city = re.sub(r"[^a-z0-9]+", "-", sn.get("city", "").lower()).strip("-")
        out.setdefault(f"vultr:{sn.get('alpha2code', '').lower()}-{city}", set()).add(sn["ip_prefix"])
    return {k: sorted(v) for k, v in out.items() if v}


def build(scopes: dict[str, list[str]]) -> dict:
    """Puts every provider region into its location. Returns the saved list format."""
    locs: dict[str, dict] = {}
    for key in sorted(scopes):
        target = PROVIDERS.get(key)
        if target is None and key.startswith("azure:"):
            target = AZURE_OTHER
        if target is None:
            if key == "gcp:global":
                continue  # Google's worldwide services, not game servers
            target = NEW_REGIONS  # a region newer than this version: still blocked by "Block all"
        loc = locs.setdefault(target, {"providers": [], "ranges": set()})
        loc["providers"].append(key)
        loc["ranges"].update(scopes[key])
    regions = []
    for region_id, region_name in REGIONS:
        items = []
        for loc_id, (rid, name, country) in LOCATIONS.items():
            if rid != region_id or loc_id not in locs:
                continue
            items.append({"id": loc_id, "name": name, "country": country,
                          "providers": locs[loc_id]["providers"], "ranges": sorted(locs[loc_id]["ranges"]),
                          "pingIps": [f"{PING[loc_id]}-ping.vultr.com"] if loc_id in PING else []})
        regions.append({"id": region_id, "name": region_name, "locations": items})
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "regions": regions,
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
    gcp = json.loads(_fetch(GCP_URL))
    try:
        vultr = json.loads(_fetch(VULTR_URL))
    except (OSError, ValueError):
        vultr = None
    try:
        azure = _fetch_azure()
    except (OSError, ValueError):
        azure = None
    merged = build(provider_scopes(gcp, azure, vultr))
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
            d = json.load(f)
        if "base_generated" in d:
            return None  # list saved by GhostLobby 1.3 or older: build a new one
        return parse(d)
    except (OSError, ValueError, KeyError):
        return None


def parse(d: dict) -> RegionList:
    regions = []
    for r in d["regions"]:
        locs = [Location(l["id"], l["name"], l.get("country", ""), r["id"], l["ranges"],
                         l.get("providers", []), l.get("pingIps", []))
                for l in r["locations"] if l.get("ranges")]
        if locs:  # "Other" is empty unless a provider added a region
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
