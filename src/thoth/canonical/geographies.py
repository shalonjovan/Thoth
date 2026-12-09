"""Canonical Indian geography registry for MoSPI CPI (state_code 1..37).

Single source used by the API connector (name -> code) and the IR parser
(question text -> geography). Codes match the slug convention used in the
canonical store (upper-case, spaces to underscores)."""
from __future__ import annotations

# (state_code, api_state_name, geography_code, geography_level)
GEOGRAPHIES = [
    (1, "All India", "ALL_INDIA", "country"),
    (2, "Andaman And Nicobar Islands", "ANDAMAN_AND_NICOBAR_ISLANDS", "state"),
    (3, "Andhra Pradesh", "ANDHRA_PRADESH", "state"),
    (4, "Arunachal Pradesh", "ARUNACHAL_PRADESH", "state"),
    (5, "Assam", "ASSAM", "state"),
    (6, "Bihar", "BIHAR", "state"),
    (7, "Chandigarh", "CHANDIGARH", "state"),
    (8, "Chhattisgarh", "CHHATTISGARH", "state"),
    (9, "Goa", "GOA", "state"),
    (10, "Gujarat", "GUJARAT", "state"),
    (11, "Haryana", "HARYANA", "state"),
    (12, "Himachal Pradesh", "HIMACHAL_PRADESH", "state"),
    (13, "Jammu And Kashmir", "JAMMU_AND_KASHMIR", "state"),
    (14, "Jharkhand", "JHARKHAND", "state"),
    (15, "Karnataka", "KARNATAKA", "state"),
    (16, "Kerala", "KERALA", "state"),
    (17, "Ladakh", "LADAKH", "state"),
    (18, "Lakshadweep", "LAKSHADWEEP", "state"),
    (19, "Madhya Pradesh", "MADHYA_PRADESH", "state"),
    (20, "Maharashtra", "MAHARASHTRA", "state"),
    (21, "Manipur", "MANIPUR", "state"),
    (22, "Meghalaya", "MEGHALAYA", "state"),
    (23, "Mizoram", "MIZORAM", "state"),
    (24, "Nagaland", "NAGALAND", "state"),
    (25, "NCT of Delhi", "NCT_OF_DELHI", "state"),
    (26, "Odisha", "ODISHA", "state"),
    (27, "Puducherry", "PUDUCHERRY", "state"),
    (28, "Punjab", "PUNJAB", "state"),
    (29, "Rajasthan", "RAJASTHAN", "state"),
    (30, "Sikkim", "SIKKIM", "state"),
    (31, "Tamil Nadu", "TAMIL_NADU", "state"),
    (32, "Telangana", "TELANGANA", "state"),
    (33, "The Dadra And Nagar Haveli And Daman And Diu", "THE_DADRA_AND_NAGAR_HAVELI_AND_DAMAN_AND_DIU", "state"),
    (34, "Tripura", "TRIPURA", "state"),
    (35, "Uttar Pradesh", "UTTAR_PRADESH", "state"),
    (36, "Uttarakhand", "UTTARAKHAND", "state"),
    (37, "West Bengal", "WEST_BENGAL", "state"),
]

BY_NAME = {name: code for _, name, code, _ in GEOGRAPHIES}
BY_CODE = {code: (state_code, name, level) for state_code, name, code, level in GEOGRAPHIES}
# question-text aliases (lower-case name -> code), longest-first matching handled by caller
TEXT_ALIASES = {name.lower(): code for _, name, code, _ in GEOGRAPHIES}
TEXT_ALIASES.update({
    "india": "ALL_INDIA",
    "delhi": "NCT_OF_DELHI",
    "dadra and nagar haveli": "THE_DADRA_AND_NAGAR_HAVELI_AND_DAMAN_AND_DIU",
    "j&k": "JAMMU_AND_KASHMIR",
})
