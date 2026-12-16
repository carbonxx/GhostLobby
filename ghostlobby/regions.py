"""Server location list, for players in every region.

GhostLobby builds its list straight from the networks that host Call of Duty servers:
- Google Cloud, Microsoft Azure, Amazon AWS and Vultr, from the IP lists they publish.
- i3D.net and Servers.com, from public routing data (RIPEstat). Only the country is known there,
  so they go to that country's main city.
Each provider region is assigned to a city below, so "Block all" doesn't leak.
"""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re

GCP_URL = "https://www.gstatic.com/ipranges/cloud.json"
VULTR_URL = "https://geofeed.constant.com/?json"
# Microsoft publishes the Azure list each week under a new file name (the date).
AZURE_URL = "https://download.microsoft.com/download/7/1/D/71D86715-5596-4529-9B13-DA13A5DE5B63/ServiceTags_Public_{date}.json"

AWS_URL = "https://ip-ranges.amazonaws.com/ip-ranges.json"
RIPE_URL = "https://stat.ripe.net/data/{call}/data.json?resource=AS{asn}"
HOSTS = {"i3d": 49544, "servers": 7979}  # game server hosts without a published list
SOURCES = {"gcp": "Google Cloud", "azure": "Azure", "vultr": "Vultr", "aws": "Amazon AWS",
           "i3d": "i3D.net", "servers": "Servers.com"}
FORMAT = 2  # raise when SOURCES or the locations change, so the app rebuilds a saved list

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
    'new-regions': ('other', 'New or unknown places', ''),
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
    'us-unknown': ('us-central', 'US (city not known)', 'US'),
    'ca-unknown': ('us-central', 'Canada (city not known)', 'CA'),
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
    'ca-calgary': ('us-west', 'Calgary', 'CA'),
    'us-denver': ('us-west', 'Denver', 'US'),
    'us-oregon': ('us-west', 'Oregon', 'US'),
    'us-las-vegas': ('us-west', 'Las Vegas', 'US'),
    'us-west8': ('us-west', 'US West (us-west8)', 'US'),
    'us-honolulu': ('us-west', 'Honolulu', 'US'),
    # South America
    'br-sao-paulo': ('south-america', 'Sao Paulo', 'BR'),
    'cl-santiago': ('south-america', 'Santiago', 'CL'),
    'br-northeast': ('south-america', 'Brazil Northeast', 'BR'),
    'br-rio': ('south-america', 'Rio de Janeiro', 'BR'),
    'ar-buenos-aires': ('south-america', 'Buenos Aires', 'AR'),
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
    'lu-luxembourg': ('eu-central', 'Luxembourg', 'LU'),
    'ro-bucharest': ('eu-central', 'Bucharest', 'RO'),
    'bg-sofia': ('eu-central', 'Sofia', 'BG'),
    'ua-kyiv': ('eu-central', 'Kyiv', 'UA'),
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
    'bh-bahrain': ('middle-east', 'Bahrain', 'BH'),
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
    # Amazon AWS
    'aws:us-east-1': 'us-virginia',
    'aws:us-east-2': 'us-ohio',
    'aws:us-west-1': 'us-bay-area',
    'aws:us-west-2': 'us-oregon',
    'aws:us-south-1': 'us-dallas',
    'aws:ca-central-1': 'ca-montreal',
    'aws:ca-west-1': 'ca-calgary',
    'aws:mx-central-1': 'mx-queretaro',
    'aws:sa-east-1': 'br-sao-paulo',
    'aws:sa-west-1': 'cl-santiago',
    'aws:eu-west-1': 'ie-ireland',
    'aws:eu-west-2': 'gb-london',
    'aws:eu-west-3': 'fr-paris',
    'aws:eu-central-1': 'de-frankfurt',
    'aws:eu-central-2': 'ch-zurich',
    'aws:eu-south-1': 'it-milan',
    'aws:eu-south-2': 'es-madrid',
    'aws:eu-north-1': 'se-sweden',
    'aws:eusc-de-east-1': 'de-berlin',
    'aws:il-central-1': 'il-tel-aviv',
    'aws:me-west-1': 'il-tel-aviv',
    'aws:me-south-1': 'bh-bahrain',
    'aws:me-central-1': 'ae-dubai',
    'aws:af-south-1': 'za-cape-town',
    'aws:ap-northeast-1': 'jp-tokyo',
    'aws:ap-northeast-2': 'kr-seoul',
    'aws:ap-northeast-3': 'jp-osaka',
    'aws:ap-east-1': 'hk-hong-kong',
    'aws:ap-east-2': 'tw-taiwan',
    'aws:ap-south-1': 'in-mumbai',
    'aws:ap-south-2': 'in-hyderabad',
    'aws:ap-southeast-1': 'sg-singapore',
    'aws:ap-southeast-2': 'au-sydney',
    'aws:ap-southeast-3': 'id-jakarta',
    'aws:ap-southeast-4': 'au-melbourne',
    'aws:ap-southeast-5': 'my-kuala-lumpur',
    'aws:ap-southeast-6': 'nz-auckland',
    'aws:ap-southeast-7': 'th-bangkok',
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


# Amazon's small sites in other cities: airport code in the group name (us-west-2-lax-1) -> location.
AWS_CITIES = {
    'atl': 'us-atlanta', 'chi': 'us-chicago', 'dfw': 'us-dallas',
    'mci': 'us-kansas-city', 'mia': 'us-miami', 'msp': 'us-minneapolis',
    'nyc': 'us-new-jersey', 'qro': 'mx-queretaro', 'scl': 'cl-santiago',
    'bue': 'ar-buenos-aires', 'den': 'us-denver', 'hnl': 'us-honolulu',
    'las': 'us-las-vegas', 'lax': 'us-los-angeles', 'phx': 'us-phoenix',
    'sea': 'us-seattle', 'sfo': 'us-bay-area', 'waw': 'pl-warsaw',
    'ber': 'de-berlin', 'cph': 'dk-copenhagen', 'hel': 'fi-finland',
    'man': 'gb-manchester', 'akl': 'nz-auckland', 'bkk': 'th-bangkok',
    'tpe': 'tw-taiwan', 'del': 'in-delhi',
}

# Country -> location, for hosts where only the country is known.
COUNTRY_CITY = {
    'US': 'us-unknown', 'CA': 'ca-unknown', 'NL': 'nl-amsterdam', 'DE': 'de-frankfurt',
    'FR': 'fr-paris', 'GB': 'gb-london', 'LU': 'lu-luxembourg', 'ES': 'es-madrid',
    'IT': 'it-milan', 'PL': 'pl-warsaw', 'SE': 'se-sweden', 'FI': 'fi-finland',
    'RO': 'ro-bucharest', 'BG': 'bg-sofia', 'UA': 'ua-kyiv', 'BE': 'be-belgium',
    'CH': 'ch-zurich', 'AT': 'at-vienna', 'IE': 'ie-ireland', 'DK': 'dk-copenhagen',
    'NO': 'no-oslo', 'BR': 'br-sao-paulo', 'CL': 'cl-santiago', 'AR': 'ar-buenos-aires',
    'MX': 'mx-queretaro', 'AE': 'ae-dubai', 'IL': 'il-tel-aviv', 'ZA': 'za-johannesburg',
    'JP': 'jp-tokyo', 'KR': 'kr-seoul', 'HK': 'hk-hong-kong', 'SG': 'sg-singapore',
    'TW': 'tw-taiwan', 'IN': 'in-mumbai', 'ID': 'id-jakarta', 'TH': 'th-bangkok',
    'MY': 'my-kuala-lumpur', 'AU': 'au-sydney', 'NZ': 'nz-auckland',
}


# Azure regions with no public city (new, test or staging): grouped in one location.
AZURE_OTHER = "us-azure-other"
# Regions that are newer than this version of the list, and hosts with no known country.
NEW_REGIONS = "new-regions"

# Test servers for Test ping: Vultr's official speed test servers (ping), and for other places
# Amazon's public service address there (time to open a connection). Google and Azure have none.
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


PING_AWS = {
    "us-virginia": "us-east-1", "us-ohio": "us-east-2", "us-oregon": "us-west-2", "ca-montreal": "ca-central-1",
    "ca-calgary": "ca-west-1", "ie-ireland": "eu-west-1", "ch-zurich": "eu-central-2", "it-milan": "eu-south-1",
    "bh-bahrain": "me-south-1", "ae-dubai": "me-central-1", "za-cape-town": "af-south-1",
    "hk-hong-kong": "ap-east-1", "tw-taiwan": "ap-east-2", "in-hyderabad": "ap-south-2",
    "id-jakarta": "ap-southeast-3", "my-kuala-lumpur": "ap-southeast-5", "nz-auckland": "ap-southeast-6",
    "th-bangkok": "ap-southeast-7",
}


def ping_hosts(loc_id: str) -> list[str]:
    """Test servers of a location. "tcp:" means: time a connection instead of a ping."""
    if loc_id in PING:
        return [f"{PING[loc_id]}-ping.vultr.com"]
    return [f"tcp:ec2.{PING_AWS[loc_id]}.amazonaws.com"] if loc_id in PING_AWS else []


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
    missing: list[str] = field(default_factory=list)  # providers that couldn't be downloaded
    outdated: bool = False  # saved by an older GhostLobby: download it again

    def locations(self) -> list[Location]:
        return [l for r in self.regions for l in r.locations]

    def location(self, loc_id: str) -> Location | None:
        return next((l for l in self.locations() if l.id == loc_id), None)


def _fetch(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "GhostLobby"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _host_scopes(name: str) -> dict[str, list[str]]:
    """Ranges of a game server host by country, from public routing data."""
    asn = HOSTS[name]
    announced = [p["prefix"] for p in json.loads(
        _fetch(RIPE_URL.format(call="announced-prefixes", asn=asn), 60))["data"]["prefixes"]]
    out: dict[str, set[str]] = {}
    placed = []
    for res in json.loads(_fetch(RIPE_URL.format(call="maxmind-geo-lite-announced-by-as", asn=asn), 60)
                          )["data"]["located_resources"]:
        for loc in res["locations"]:
            if loc["country"] in COUNTRY_CITY:
                out.setdefault(f"{name}:{loc['country'].lower()}", set()).update(loc["resources"])
                placed += loc["resources"]
    rest = _subtract(announced, placed)  # no known country: still blocked by "Block all"
    if rest:
        out[f"{name}:unknown"] = set(rest)
    if not announced:
        raise ValueError(f"no ranges for {name}")
    return {k: sorted(v) for k, v in out.items()}


def _subtract(ranges: list[str], remove: list[str]) -> list[str]:
    """The addresses in ranges that are not in remove."""
    out = []
    for v in (4, 6):
        spans = [[(int(n.network_address), int(n.broadcast_address)) for n in ipaddress.collapse_addresses(
            x for x in (ipaddress.ip_network(r, strict=False) for r in lst) if x.version == v)]
            for lst in (ranges, remove)]
        addr = ipaddress.IPv4Address if v == 4 else ipaddress.IPv6Address
        for lo, hi in spans[0]:
            for a, b in spans[1]:
                if b < lo or a > hi:
                    continue
                if a > lo:
                    out += ipaddress.summarize_address_range(addr(lo), addr(a - 1))
                lo = b + 1
                if lo > hi:
                    break
            if lo <= hi:
                out += ipaddress.summarize_address_range(addr(lo), addr(hi))
    return [str(n) for n in out]


def _aws_scopes(aws: dict) -> dict[str, list[str]]:
    """Amazon's rentable servers (EC2) by region. US government and China regions are left out."""
    out: dict[str, set[str]] = {}
    for p in aws.get("prefixes", []) + aws.get("ipv6_prefixes", []):
        region = p["region"]
        if p["service"] != "EC2" or region == "GLOBAL" or region.startswith(("us-gov", "cn-")):
            continue
        city = next((c for c in p["network_border_group"][len(region):].split("-") if c in AWS_CITIES), "")
        key = f"aws:{region}" + (f"-{city}" if city else "")
        out.setdefault(key, set()).add(p.get("ip_prefix") or p["ipv6_prefix"])
    return {k: sorted(v) for k, v in out.items()}


def _target(key: str) -> str:
    """The location id of a provider region."""
    if key in PROVIDERS:
        return PROVIDERS[key]
    prov, _, region = key.partition(":")
    if prov == "azure":
        return AZURE_OTHER
    if prov == "aws":
        return AWS_CITIES.get(region.rsplit("-", 1)[-1], NEW_REGIONS)
    if prov in HOSTS:
        return COUNTRY_CITY.get(region.upper(), NEW_REGIONS)
    return NEW_REGIONS  # a region newer than this version: still blocked by "Block all"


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
        if key == "gcp:global":
            continue  # Google's worldwide services, not game servers
        target = _target(key)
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
                          "pingIps": ping_hosts(loc_id)})
        regions.append({"id": region_id, "name": region_name, "locations": items})
    return {
        "format": FORMAT,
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
    """Downloads all lists at the same time, merges them and saves the result in data_dir.

    If a provider can't be reached, its ranges from the saved list stay in use."""
    path = os.path.join(data_dir, "regions.json")
    jobs = {
        "gcp": lambda: provider_scopes(json.loads(_fetch(GCP_URL)), None, None),
        "azure": lambda: provider_scopes(None, _fetch_azure(), None),
        "vultr": lambda: provider_scopes(None, None, json.loads(_fetch(VULTR_URL))),
        "aws": lambda: _aws_scopes(json.loads(_fetch(AWS_URL, 60))),
        **{h: lambda h=h: _host_scopes(h) for h in HOSTS},
    }

    def run(name: str) -> dict[str, list[str]]:
        for _ in range(2):
            try:
                return jobs[name]()
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return {}

    with ThreadPoolExecutor(len(jobs)) as ex:
        results = dict(zip(jobs, ex.map(run, jobs)))
    if not any(results.values()):
        raise OSError("The server list can't be downloaded. Check your internet connection.")
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f).get("scopes", {})
    except (OSError, ValueError):
        old = {}
    scopes: dict[str, list[str]] = {}
    missing = []
    for name, found in results.items():
        if not found:
            found = {k: v for k, v in old.items() if k.startswith(name + ":")}
            if not found:
                missing.append(SOURCES[name])
        scopes.update(found)
    merged = build(scopes)
    merged["missing"] = missing
    os.makedirs(data_dir, exist_ok=True)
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
    return RegionList(d.get("generated", ""), regions, d.get("scopes", {}), d.get("missing", []),
                      d.get("format") != FORMAT)


class Lookup:
    """Finds the location (or the provider region) of an IPv4 address."""

    def __init__(self, rl: RegionList):
        entries = []
        for loc in rl.locations():
            for r in loc.ranges:
                n = ipaddress.ip_network(r, strict=False)
                if n.version == 4:
                    entries.append((int(n.network_address), int(n.broadcast_address), loc.name))
        n_locs = len(entries)
        for scope, ranges in rl.scopes.items():
            prov, _, reg = scope.partition(":")
            label = "Google global service" if scope == "gcp:global" else f"{SOURCES.get(prov, prov)} {reg}"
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
