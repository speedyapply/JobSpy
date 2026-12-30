import re

from jobspy.model import CompensationInterval, Country, JobType
from jobspy.seek.model import Market

jobs_per_page = 100
km_per_mile = 1.609344
max_distance_km = 100
remote_arrangement = "3"
private_advertiser = "Private Advertiser"
rate_limited = "RATE_LIMITED"


markets = {
    country: Market(
        site_key=site_key,
        zone=zone,
        domain=domain,
        currency=currency,
        currency_symbol=currency_symbol,
    )
    for country, site_key, zone, domain, currency, currency_symbol in (
        (Country.AUSTRALIA, "AU", "anz-1", "au.seek.com", "AUD", "$"),
        (Country.NEWZEALAND, "NZ", "anz-2", "nz.seek.com", "NZD", "$"),
        (Country.HONGKONG, "HK", "asia-1", "hk.jobsdb.com", "HKD", "$"),
        (Country.THAILAND, "TH", "asia-3", "th.jobsdb.com", "THB", "฿"),
        (Country.INDONESIA, "ID", "asia-4", "id.jobstreet.com", "IDR", "Rp"),
        (Country.MALAYSIA, "MY", "asia-5", "my.jobstreet.com", "MYR", "RM"),
        (Country.PHILIPPINES, "PH", "asia-6", "ph.jobstreet.com", "PHP", "₱"),
        (Country.SINGAPORE, "SG", "asia-7", "sg.jobstreet.com", "SGD", "$"),
    )
}

job_type_codes = {
    JobType.FULL_TIME: "242",
    JobType.PART_TIME: "243",
    JobType.CONTRACT: "244",
    JobType.TEMPORARY: "244",
}

job_type_labels = {
    "Full time": [JobType.FULL_TIME],
    "Part time": [JobType.PART_TIME],
    "Contract/Temp": [JobType.CONTRACT, JobType.TEMPORARY],
}

pay_intervals = {
    "per hour": CompensationInterval.HOURLY,
    "per month": CompensationInterval.MONTHLY,
    "per year": CompensationInterval.YEARLY,
    "p.h.": CompensationInterval.HOURLY,
    "p.m.": CompensationInterval.MONTHLY,
    "p.a.": CompensationInterval.YEARLY,
}

salary_pattern = re.compile(
    r"(?P<symbol>[A-Z]{3} |[^\d\s]+)\xa0?(?P<low>\d(?:[\d.,]*\d)?k?)"
    r"(?:\s*[–-]\s*(?:(?P=symbol)\xa0?)?(?P<high>\d(?:[\d.,]*\d)?k?))?"
    r" (?P<unit>per (?:hour|month|year)|p\.[hma]\.)"
)
thousands_separator = re.compile(r"[.,](?=\d{3}(?!\d))")

search_query = """
query($params: JobSearchV6QueryInput!) {
    jobSearchV6(params: $params) {
        totalCount
        location {
            description
        }
        data {
            id
            title
            companyName
            advertiser {
                description
            }
            listingDate {
                dateTimeUtc
            }
            locations {
                label
            }
            salaryLabel
            currencyLabel
            workTypes
            workArrangements {
                data {
                    id
                }
            }
            classifications {
                classification {
                    description
                }
            }
            employer {
                companyUrl
            }
            branding {
                serpLogoUrl
            }
            solMetadata
        }
    }
}
"""

details_query = """
query($id: ID!, $zone: Zone!) {
    jobDetails(id: $id) {
        job {
            content(platform: WEB)
        }
        companyProfile(zone: $zone) {
            overview {
                description {
                    full
                }
                industry
                primaryLocation
                size {
                    description
                }
                website {
                    url
                }
            }
            reviewsSummary {
                overallRating {
                    value
                    numberOfReviews {
                        value
                    }
                }
            }
        }
    }
}
"""
