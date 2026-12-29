#!/usr/bin/env python3
"""Synthetic SDIP data for the analytics databases: the unified beneficiary registry (ClickHouse `ubi`)
and the four department databases it links to. Every value is invented; no real person, Aadhaar,
PAN, mobile or account appears.

  ClickHouse  ubi.citizen                      50,000 people, uniform over Punjab's 23 districts
              ubi.link                         one row per department record, all exact links
  Postgres    sswcd.raw.mmmdsy_full_enriched   15,000 MMMDSY beneficiaries (women only)
              oap.raw.old_age_pension           3,000 old age pensioners
              oap.raw.widow_pension             3,000 widow pensioners (women only)
              oap.raw.disability_pension        3,000 disability pensioners
              oap.raw.orphan_pension            3,000 dependent children (orphan pension)
  SQL Server  ihrms.dbo.employee_detail         3,000 employees (iHRMS)
  Oracle      PENSION_DATA, PSP_PENSIONERS      1,000 pension payment orders (Treasury)

Every department record belongs to one registry person and has one link. 1,500 people appear in two
schemes (400 MMMDSY + iHRMS, 200 iHRMS + pension, 400 pension + old age pension, 300 MMMDSY + widow
pension, 200 MMMDSY + disability pension); nobody is in three.

The same person always gets the same values: values come from SHA-256 of the person's number, not from
random(), so every database gets matching rows on any Python 3 and the output never changes between
runs. SEED_VERSION changes with this file; the seed jobs recreate a table only when its recorded
version differs (they drop and refill it then).

usage: python3 ubi_seed.py <target> <out_dir>
  target: clickhouse | sswcd | oap | widow_pension | disability_pension | orphan_pension | ihrms | treasury | all
Writes <target>.sql and <target>.version into out_dir (`all` writes every target).
Runs with the standard library only.
"""
import hashlib
import sys
from datetime import date, timedelta
from pathlib import Path

AS_OF = date(2026, 12, 1)
PEOPLE = 50_000

DISTRICTS = [  # Punjab's 23 districts
    "Amritsar", "Barnala", "Bathinda", "Faridkot", "Fatehgarh Sahib", "Fazilka", "Ferozepur", "Gurdaspur",
    "Hoshiarpur", "Jalandhar", "Kapurthala", "Ludhiana", "Malerkotla", "Mansa", "Moga", "Pathankot", "Patiala",
    "Rupnagar", "Sahibzada Ajit Singh Nagar", "Sangrur", "Shahid Bhagat Singh Nagar", "Sri Muktsar Sahib", "Tarn Taran",
]
BLOCK_SUFFIX = ["I", "II", "III"]  # synthetic blocks: "<District>-I" ...
FEMALE = ["Amandeep", "Baljit", "Gurpreet", "Harpreet", "Jaswinder", "Kamaljit", "Kiranjit", "Manjit", "Navneet",
          "Paramjit", "Pooja", "Rajwinder", "Ramandeep", "Rupinder", "Sandeep", "Seema", "Simranjit", "Sukhwinder",
          "Sunita", "Neelam", "Inderjit", "Jasmeet", "Kulwinder", "Mandeep", "Parminder", "Rajni", "Veena", "Anita"]
MALE = ["Amarjit", "Baldev", "Bhupinder", "Charanjit", "Darshan", "Gurdev", "Gurmeet", "Harbhajan", "Harjit",
        "Jagtar", "Jasbir", "Kuldeep", "Lakhwinder", "Mohinder", "Narinder", "Pargat", "Rajesh", "Ravinder",
        "Sarabjit", "Sukhdev", "Sunil", "Tarsem", "Vijay", "Ajay", "Balwinder", "Gurnam", "Hardeep", "Manpreet"]
SURNAMES = ["Sandhu", "Gill", "Sharma", "Dhillon", "Brar", "Grewal", "Sidhu", "Bajwa", "Verma", "Arora", "Saini",
            "Bains", "Randhawa", "Chopra", "Bhatia", "Malhotra", "Kumar", "Singh", "Kaur", "Rani", "Devi"]
FEMALE_LAST = ["Kaur", "Devi", "Rani"] + SURNAMES[:16]
MALE_LAST = ["Singh", "Kumar"] + SURNAMES[:16]
CASTES = ["SC"] * 32 + ["OBC"] * 31 + ["General"] * 35 + ["ST"] * 2

# Who is in which scheme, by person number (0-based). People are numbered in blocks of 46: the first
# 23 are women, the next 23 men, one per district, so every district gets the same share of every range.
MMMDSY_WOMEN = 15_000                       # the first 15,000 women
EMP_FROM_MMMDSY = (14_600, 15_000)          # 400 of those women are also employees
EMP_RANGE = (31_000, 33_600)                # 2,600 more employees
PEN_FROM_EMP = (33_400, 33_600)             # the last 200 of them also draw a pension (re-employed)
PEN_RANGE = (34_000, 34_800)                # 800 more pension orders
OAP_FROM_PEN = (34_400, 34_800)             # the last 400 of them also get old age pension
OAP_RANGE = (35_000, 37_600)                # 2,600 more old age pensioners
WP_FROM_MMMDSY = (14_000, 14_300)           # women's numbers: 300 MMMDSY women also get widow pension
WP_WOMEN = (19_000, 21_700)                 # women's numbers: 2,700 more widows
DP_FROM_MMMDSY = (13_800, 14_000)           # women's numbers: 200 MMMDSY women also get disability pension
DP_RANGE = (43_700, 46_500)                 # 2,800 more disability pensioners
OP_RANGE = (46_700, 49_700)                 # 3,000 dependent children

PARTICIPANT = {"MMMDSY": "SSWCD", "OAP": "SSWCD", "WP": "SSWCD", "DP": "SSWCD", "OP": "SSWCD",
               "IHRMS": "PERSONNEL", "PENSION": "FIN-001"}
SOURCE = {  # where each scheme's records live, as Trino names them
    "MMMDSY": ("postgres", "raw", "mmmdsy_full_enriched"),
    "OAP": ("oap", "raw", "old_age_pension"),
    "WP": ("oap", "raw", "widow_pension"),
    "DP": ("oap", "raw", "disability_pension"),
    "OP": ("oap", "raw", "orphan_pension"),
    "IHRMS": ("sqlserver", "dbo", "employee_detail"),
    "PENSION": ("oracle", "sdip", "pension_data"),
}
LINKED_ON = {"MMMDSY": date(2026, 12, 2), "IHRMS": date(2026, 12, 3), "PENSION": date(2026, 12, 4), "OAP": date(2026, 12, 5),
             "WP": date(2026, 12, 6), "DP": date(2026, 12, 6), "OP": date(2026, 12, 6)}


def h(i, tag):
    """A stable 64-bit number for person (or record) i and a purpose."""
    return int.from_bytes(hashlib.sha256(f"{tag}:{i}".encode()).digest()[:8], "big")


def pick(seq, i, tag):
    return seq[h(i, tag) % len(seq)]


def is_female(i):
    return (i % 46) < 23


def woman_number(i):
    return (i // 46) * 23 + (i % 46) if is_female(i) else None


def in_range(i, r):
    return r[0] <= i < r[1]


def schemes_of(i):
    out = []
    w = woman_number(i)
    if w is not None and w < MMMDSY_WOMEN:
        out.append("MMMDSY")
    if (w is not None and EMP_FROM_MMMDSY[0] <= w < EMP_FROM_MMMDSY[1]) or in_range(i, EMP_RANGE):
        out.append("IHRMS")
    if in_range(i, PEN_FROM_EMP) or in_range(i, PEN_RANGE):
        out.append("PENSION")
    if in_range(i, OAP_FROM_PEN) or in_range(i, OAP_RANGE):
        out.append("OAP")
    if w is not None and (in_range(w, WP_FROM_MMMDSY) or in_range(w, WP_WOMEN)):
        out.append("WP")
    if (w is not None and in_range(w, DP_FROM_MMMDSY)) or in_range(i, DP_RANGE):
        out.append("DP")
    if in_range(i, OP_RANGE):
        out.append("OP")
    return out


def age_range(i):
    s = schemes_of(i)
    if "OAP" in s:
        return (65, 92) if "PENSION" in s else (60, 95)
    if "PENSION" in s:
        return (60, 64) if "IHRMS" in s else (60, 88)
    if "IHRMS" in s:
        return (24, 57)
    if "MMMDSY" in s:
        return (21, 58)
    if "WP" in s:
        return (25, 59)
    if "DP" in s:
        return (18, 75)
    if "OP" in s:
        return (3, 20)
    return (18, 90)


class Person:
    __slots__ = ("n", "ubi", "first", "last", "gender", "birth", "relation_type", "relation_name", "district",
                 "district_no", "block", "village", "pincode", "mobile", "caste", "income", "schemes")

    def __init__(self, i):
        self.n = i
        self.ubi = f"UBI{i + 1:08d}"
        female = is_female(i)
        self.gender = "F" if female else "M"
        self.first = pick(FEMALE if female else MALE, i, "first")
        self.last = pick(FEMALE_LAST if female else MALE_LAST, i, "last")
        lo, hi = age_range(i)
        age = lo + h(i, "age") % (hi - lo + 1)
        self.birth = date(AS_OF.year - age, 1 + h(i, "month") % 12, 1 + h(i, "day") % 28)
        if self.birth > date(AS_OF.year - age, AS_OF.month, AS_OF.day):  # keep the age exact on AS_OF
            self.birth = date(self.birth.year - 1, self.birth.month, self.birth.day)
        father = f"{pick(MALE, i, 'father')} {pick(['Singh', 'Kumar'], i, 'father_last')}"
        schemes = schemes_of(i)
        if "WP" in schemes or (female and age >= 24 and h(i, "married") % 4):
            self.relation_type, self.relation_name = "W/O", f"{pick(MALE, i, 'husband')} {pick(['Singh', 'Kumar'], i, 'husband_last')}"
        else:
            self.relation_type, self.relation_name = ("D/O" if female else "S/O"), father
        self.district_no = (i % 46) % 23
        self.district = DISTRICTS[self.district_no]
        self.block = f"{self.district}-{pick(BLOCK_SUFFIX, i, 'block')}"
        self.village = f"Village {1 + h(i, 'village') % 120:03d}"
        self.pincode = str(140001 + (self.district_no * 400) + h(i, "pin") % 300)
        self.mobile = f"99{i + 1:08d}"  # 99 + person number: plainly synthetic
        self.caste = pick(CASTES, i, "caste")
        self.income = 0 if "OP" in schemes else (h(i, "income") % 30) * 10_000
        self.schemes = schemes

    @property
    def name(self):
        return f"{self.first} {self.last}"

    def age(self):
        return AS_OF.year - self.birth.year - ((AS_OF.month, AS_OF.day) < (self.birth.month, self.birth.day))


PEOPLE_LIST = [Person(i) for i in range(PEOPLE)]


def members(scheme):
    return [p for p in PEOPLE_LIST if scheme in p.schemes]


# ---------------------------------------------------------------- department records and their keys
def mmmdsy_rows():
    rows = []
    for k, p in enumerate(members("MMMDSY"), 1):
        valid = h(p.n, "aadhaar_valid") % 100 >= 3
        rows.append(dict(
            beneficiary_id=f"MMMDSY-SYN-{k:06d}", beneficiary_name=p.name, dob=p.birth.strftime("%d-%m-%Y"),
            ref_code=f"REF{1000000 + h(p.n, 'ref') % 9000000}", block_name=p.block, location_code=str(10000 + h(p.n, "loc") % 90000),
            district=p.district, address=f"VPO {p.village}, Block {p.block}, Distt {p.district}", mobile=p.mobile,
            vault_key="vk_" + hashlib.sha256(f"vault:{p.n}".encode()).hexdigest()[:24],
            aadhar_decrypt=f"XXXXXXXX{h(p.n, 'uid') % 10000:04d}", has_valid_aadhaar="1" if valid else "0",
            _person=p, _key=f"MMMDSY-SYN-{k:06d}", _status="Active" if h(p.n, "mmmdsy_stop") % 100 >= 6 else "Stopped"))
    return rows


DEPARTMENTS = [("PBD0014", "School Education"), ("PBD0021", "Health and Family Welfare"), ("PBD0007", "Revenue"),
               ("PBD0031", "Home Affairs"), ("PBD0045", "Rural Development and Panchayats"), ("PBD0009", "Finance"),
               ("PBD0052", "Social Security and Women and Child Development"), ("PBD0018", "Agriculture"),
               ("PBD0026", "Power"), ("PBD0033", "Public Works")]
DESIGNATIONS = [("924", "Junior Assistant", 4), ("811", "Senior Assistant", 3), ("702", "Clerk", 4), ("615", "Teacher", 3),
                ("540", "Lecturer", 2), ("433", "Staff Nurse", 3), ("388", "Patwari", 3), ("301", "Constable", 4),
                ("250", "Superintendent", 2), ("120", "Deputy Director", 1), ("905", "Peon", 4), ("660", "Junior Engineer", 2)]
RELIGIONS = ["Sikh"] * 58 + ["Hindu"] * 38 + ["Muslim"] * 2 + ["Christian"] * 2
BLOOD = ["O+", "B+", "A+", "AB+", "O-", "B-", "A-", "AB-"]


def ihrms_rows():
    rows = []
    for k, p in enumerate(members("IHRMS"), 1):
        dept_id, dept = pick(DEPARTMENTS, p.n, "dept")
        code, designation, cls = pick(DESIGNATIONS, p.n, "desig")
        empcd = f"{100000 + k * 7 + h(p.n, 'emp') % 7:06d}"
        join_age = 21 + h(p.n, "join") % 9
        joined = date(p.birth.year + join_age, 1 + h(p.n, "jm") % 12, 1)
        retire = date(p.birth.year + 58, p.birth.month, p.birth.day)
        if "PENSION" in p.schemes:  # re-employed pensioner: joined again after retiring
            joined = date(retire.year + 1, 1 + h(p.n, "jm") % 12, 1)
            retire = date(p.birth.year + 65, p.birth.month, p.birth.day)
        if joined > AS_OF:  # a young employee: joined in the last three years instead
            joined = date(AS_OF.year - 1 - h(p.n, "jy") % 3, 1 + h(p.n, "jm") % 12, 1)
        dist_code = f"{40 + p.district_no:03d}"
        married = h(p.n, "marital") % 10 < 7
        dt = lambda d: d.strftime("%Y-%m-%d 00:00:00.000")
        rows.append(dict(
            StateID="3", empcd=empcd, deptid=dept_id, department=dept, officeid=2000 + h(p.n, "office") % 900,
            office=f"{dept} Office, {p.district}"[:70], designation_code=code, designation=designation,
            employee_name=p.name, name_local=None, father_husband_name=p.relation_name, dob=dt(p.birth), gender=p.gender,
            caste={"SC": "SC", "ST": "ST", "OBC": "BC", "General": "General"}[p.caste], religion=pick(RELIGIONS, p.n, "religion"),
            blood_group=pick(BLOOD, p.n, "blood"), marital_status_code="2" if married else "1",
            marital_status="Married" if married else "Unmarried", date_of_joining=dt(joined), date_of_retirement=dt(retire),
            **{"class": cls}, pan=f"XXXXX{h(p.n, 'pan') % 10000:04d}X", address=f"H.No {1 + h(p.n, 'house') % 400}, {p.village}"[:50],
            house_no=str(1 + h(p.n, "house") % 400), street_no=None, village=p.village, town=None, block=p.block,
            district_code=dist_code, district=p.district[:50], state="Punjab", pincode=p.pincode, mobile=p.mobile, phone=None,
            email=f"emp{empcd}@example.invalid", permanent_address=f"VPO {p.village}, {p.district}"[:54],
            permanent_pincode=p.pincode, home_state_code="03", home_state="Punjab", home_district_code=dist_code,
            home_district=p.district[:50], home_town=p.village,
            _person=p, _key=f"{dept_id}-{empcd}", _status="Serving"))
    return rows


def pension_rows():
    rows = []
    for k, p in enumerate(members("PENSION"), 1):
        dept_id, dept = pick(DEPARTMENTS, p.n, "pdept")
        _, designation, _ = pick(DESIGNATIONS, p.n, "pdesig")
        ppo = f"PPO/SYN/{k:05d}"
        rows.append(dict(
            PPO_NO=ppo, NAME=p.name, EMP_CODE=None, CONTACT_NO=p.mobile, EMAIL=None,
            RESIDENTIAL_ADDRESS=f"{p.village}, {p.district}, Punjab"[:64], TREASURY_NAME=f"{p.district} Treasury"[:68],
            GENDER=p.gender, FATHER_HUSBAND_NAME=p.relation_name, DATE_OF_BIRTH=p.birth.strftime("%d-%m-%Y"),
            DESIGNATION_NAME=designation, DEPARTMENT_NAME=dept, OFFICE_NAME=f"{p.district} Office"[:60],
            IFSC_CODE=f"SYNB0{h(p.n, 'ifsc') % 1000000:06d}", IS_KYC_COMPLETED="Y" if h(p.n, "kyc") % 10 else "N",
            PEN_IS_NRI="Y" if h(p.n, "nri") % 100 == 0 else "N",
            _person=p, _key=ppo, _status="Live" if h(p.n, "pen_stop") % 100 >= 4 else "Stopped"))
    return rows


def psp_rows(pensions):
    out = []
    for r in pensions:
        p = r["_person"]
        out.append(dict(
            FILE_NAME="psp_extract_synthetic.xlsx", LOGIN_ID=f"PSP{100000 + h(p.n, 'login') % 900000}", PPO_NO=r["PPO_NO"],
            NAME=p.name, VERIFY_UID_NAME=p.name.upper(), GENDER=p.gender, DATE_OF_BIRTH=r["DATE_OF_BIRTH"],
            FATHER_HUSBAND_NAME=p.relation_name, TREASURY=r["TREASURY_NAME"], BANK_IFSC_CODE=r["IFSC_CODE"],
            BANK_ACCOUNT_NO=f"XXXXXXXX{h(p.n, 'acct') % 10000:04d}", MOBILE_NO=p.mobile, UID_NUMBER=f"XXXXXXXX{h(p.n, 'uid') % 10000:04d}"))
    return out


# Social Security's pensions (old age, widow, disability, orphan): the column list of the department's
# beneficiary table. One table per scheme, all with these columns, so access can be given scheme by scheme.
OAP_COLUMNS = """Beneficiary_ID Scheme_Id PLA_Number Name FH_Name DOB Age Gender Village_ID Block_ID Distt_ID Region_Type Bank_ID
IFSC_Code IFSC_Not_In_DB Branch_ID Bank_Account NPCI_Status NPCI_Activation_Date Demo_Auth_Status Manual_Auth_Status
Manual_Auth_Updated_By Duplicate_UID_Status UID_Status IFSC_Status Bank_Status Bank_Acc_Status Bank_Acc_CBS_Status PLA_Status
PLA_Duplicate_Status Allow_Duplication Delete_Status_Flag No_of_Beneficiaries nsap_ben_flag Delete_Reason_Id Delete_Remarks Remarks
Entered_On Entered_By Updated_On Updated_By Village_ID_Old DOB_Child1 DOB_Child2 Cast_ID Mobile_No Name_As_Aadhaar Sanction_Date
Pension_Start_Date Full_Addrss Restore_Remarks StdCode PhoneNo NSAP_Inserted NSAP_Updated NSAP_Deleted NSAP_Inserted_On
NSAP_Updated_On NSAP_Deleted_On NSAP_SYNC NSAP_Error NSAP_Sanction_No Verify_ID Verify_Status Verify_Date Locality Source
NSAP_Sanction_Date Verify_Remarks HashValue NSAP_PensionStartDate Is_DBT_Consent DBT_Consent_Date IsMGSVY CDPO_Letter_No
CDPO_Letter_Date Is_Aadhaar_Consent Old_No_of_Beneficiaries_forPayment Pension_DisContinue_Date UniqueCode_eDistrict Hold_Status IP
Beneficiary_Code_PFMS Beneficiary_Code_NSAP_PFMS Update_For_PFMS UDID TypeOfDisability PercentageOfDisability IFSC_Update_Source
Duplicate_UID_Status_SameScheme Duplicate_Bank_IFSC_Status Disablity_Category Disability_StartDate Disability_ExpiryDate
SentForPFMSReg TypeOfSubDisability TypeOfCopyDisability Restore_Id IsCovid19Affected SelfFlag Check_Status_2021
Temporary_disabledFlag RefId AadhaarNumber Update_For_PFMS_NSAP SentForPFMSReg_NSAP SentForPFMSUpdate SentForPFMSUpdate_NSAP
Stop_flag NSAP_Id ReadyForUpdateOnNSAP NPCI_LastStatusDate Delete_DeathDate Thread_Status""".split()
# Column types (Postgres). Not listed: text.
OAP_TYPES = {
    **{c: "bigint" for c in ["Beneficiary_ID", "Village_ID", "Block_ID", "Bank_ID", "Branch_ID", "Village_ID_Old", "Verify_ID",
                              "Restore_Id", "RefId", "NSAP_Id"]},
    **{c: "integer" for c in ["Scheme_Id", "Age", "Distt_ID", "Region_Type", "No_of_Beneficiaries", "Delete_Reason_Id", "Cast_ID",
                               "Old_No_of_Beneficiaries_forPayment", "PercentageOfDisability", "TypeOfDisability",
                               "TypeOfSubDisability", "TypeOfCopyDisability", "Disablity_Category"]},
    **{c: "smallint" for c in ["IFSC_Not_In_DB", "NPCI_Status", "Demo_Auth_Status", "Manual_Auth_Status", "Duplicate_UID_Status",
                                "UID_Status", "IFSC_Status", "Bank_Status", "Bank_Acc_Status", "Bank_Acc_CBS_Status", "PLA_Status",
                                "PLA_Duplicate_Status", "Allow_Duplication", "Delete_Status_Flag", "nsap_ben_flag", "NSAP_Inserted",
                                "NSAP_Updated", "NSAP_Deleted", "NSAP_SYNC", "Verify_Status", "Is_DBT_Consent", "IsMGSVY",
                                "Is_Aadhaar_Consent", "Hold_Status", "Update_For_PFMS", "Duplicate_UID_Status_SameScheme",
                                "Duplicate_Bank_IFSC_Status", "SentForPFMSReg", "IsCovid19Affected", "SelfFlag", "Check_Status_2021",
                                "Temporary_disabledFlag", "Update_For_PFMS_NSAP", "SentForPFMSReg_NSAP", "SentForPFMSUpdate",
                                "SentForPFMSUpdate_NSAP", "Stop_flag", "ReadyForUpdateOnNSAP", "Thread_Status"]},
    **{c: "date" for c in ["DOB", "DOB_Child1", "DOB_Child2", "Sanction_Date", "Pension_Start_Date", "NSAP_Sanction_Date",
                            "NSAP_PensionStartDate", "DBT_Consent_Date", "CDPO_Letter_Date", "Pension_DisContinue_Date",
                            "Disability_StartDate", "Disability_ExpiryDate", "Delete_DeathDate"]},
    **{c: "timestamp" for c in ["NPCI_Activation_Date", "Entered_On", "Updated_On", "NSAP_Inserted_On", "NSAP_Updated_On",
                                 "NSAP_Deleted_On", "Verify_Date", "NPCI_LastStatusDate"]},
    **{c: "varchar(255)" for c in ["Full_Addrss", "Delete_Remarks", "Remarks", "Restore_Remarks", "NSAP_Error", "Verify_Remarks"]},
    "HashValue": "varchar(64)", "AadhaarNumber": "varchar(12)", "IP": "varchar(45)",
}
OAP_CASTE_ID = {"SC": 1, "ST": 2, "OBC": 3, "General": 4}
# Per scheme: Scheme_Id and the first Beneficiary_ID (both invented; real data needs the department's own
# Scheme_Id codes), the PLA number prefix, the age from which a pension can start, and the prefix of the
# hash tags (none for old age pension, whose rows must stay as first published).
SOCIAL = {"OAP": (1, 30_000_000, "PLA", 60, ""), "WP": (2, 31_000_000, "PLA-WP", 19, "wp_"),
          "DP": (3, 32_000_000, "PLA-DP", 5, "dp_"), "OP": (4, 33_000_000, "PLA-OP", 1, "op_")}


def social_rows(scheme):
    scheme_id, first_id, pla, from_age, t = SOCIAL[scheme]
    rows = []
    for k, p in enumerate(members(scheme), 1):
        # Sanctioned after the birthday the scheme starts from (60th for old age; and from 2015), at least two
        # months before AS_OF where possible.
        first = max(date(2015, 1, 1), date(p.birth.year + from_age, p.birth.month, p.birth.day) + timedelta(days=1))
        sanction = first + timedelta(days=h(p.n, t + "sanc") % max(1, (AS_OF - timedelta(days=60) - first).days))
        start = date(sanction.year + (sanction.month == 12), sanction.month % 12 + 1, 1)
        stopped = h(p.n, t + "oap_stop") % 100 < 7
        died = stopped and h(p.n, t + "oap_died") % 2 == 0
        entered = sanction - timedelta(days=10 + h(p.n, t + "entered") % 40)
        bid = first_id + k
        discontinued = max(start, AS_OF - timedelta(days=30 + h(p.n, t + "disc") % 300)) if stopped else None
        r = {c: None for c in OAP_COLUMNS}
        r.update(
            Beneficiary_ID=bid, Scheme_Id=scheme_id, PLA_Number=f"{pla}/{p.district_no + 1:02d}/{k:06d}", Name=p.name, FH_Name=p.relation_name,
            DOB=p.birth, Age=p.age(), Gender=p.gender, Village_ID=(p.district_no + 1) * 100000 + int(p.village[-3:]),
            Block_ID=(p.district_no + 1) * 10 + BLOCK_SUFFIX.index(p.block.rsplit("-", 1)[1]) + 1, Distt_ID=p.district_no + 1,
            Region_Type=1 if h(p.n, t + "rural") % 10 < 7 else 2, Bank_ID=1 + h(p.n, t + "bank") % 25,
            IFSC_Code=f"SYNB0{h(p.n, t + 'oifsc') % 1000000:06d}", IFSC_Not_In_DB=0, Branch_ID=1000 + h(p.n, t + "branch") % 9000,
            Bank_Account=f"XXXXXXXX{h(p.n, t + 'oacct') % 10000:04d}", NPCI_Status=1 if h(p.n, t + "npci") % 10 else 0,
            NPCI_Activation_Date=f"{start.isoformat()} 10:00:00", Demo_Auth_Status=1, Manual_Auth_Status=0,
            Duplicate_UID_Status=0, UID_Status=1, IFSC_Status=1, Bank_Status=1, Bank_Acc_Status=1, Bank_Acc_CBS_Status=1,
            PLA_Status=1, PLA_Duplicate_Status=0, Allow_Duplication=0, Delete_Status_Flag=1 if died else 0,
            No_of_Beneficiaries=1, nsap_ben_flag=1 if h(p.n, t + "nsap") % 3 == 0 else 0,
            Delete_Reason_Id=1 if died else None, Delete_Remarks="Death reported (synthetic)" if died else None,
            Entered_On=f"{entered.isoformat()} 11:30:00", Entered_By=f"op_{p.district_no + 1:02d}",
            Updated_On=f"{start.isoformat()} 09:15:00", Updated_By=f"op_{p.district_no + 1:02d}",
            Cast_ID=OAP_CASTE_ID[p.caste], Mobile_No=p.mobile, Name_As_Aadhaar=p.name.upper(), Sanction_Date=sanction,
            Pension_Start_Date=start, Full_Addrss=f"VPO {p.village}, Block {p.block}, Distt {p.district}, Punjab",
            NSAP_Inserted=0, NSAP_Updated=0, NSAP_Deleted=0, NSAP_SYNC=0, Verify_Status=1, Verify_Date=f"{sanction.isoformat()} 12:00:00",
            Locality=p.village, Source="Synthetic", HashValue=hashlib.sha256(f"{scheme.lower()}:{p.n}".encode()).hexdigest(),
            Is_DBT_Consent=1, DBT_Consent_Date=sanction, IsMGSVY=0, Is_Aadhaar_Consent=1,
            Pension_DisContinue_Date=discontinued,
            Hold_Status=1 if stopped and not died else 0, Beneficiary_Code_PFMS=f"PFMS{bid}", Update_For_PFMS=0,
            Duplicate_UID_Status_SameScheme=0, Duplicate_Bank_IFSC_Status=0, SentForPFMSReg=1, IsCovid19Affected=0, SelfFlag=0,
            Check_Status_2021=1, Temporary_disabledFlag=0, AadhaarNumber=f"XXXXXXXX{h(p.n, 'uid') % 10000:04d}",
            Stop_flag=1 if stopped else 0, ReadyForUpdateOnNSAP=0, Delete_DeathDate=max(sanction, discontinued - timedelta(days=h(p.n, t + "death") % 20)) if died else None,
            Thread_Status=0)
        if scheme == "DP":
            r.update(UDID=f"UDID-SYN-{k:06d}", TypeOfDisability=1 + h(p.n, "dp_type") % 7, PercentageOfDisability=40 + 5 * (h(p.n, "dp_pct") % 13),
                     Disablity_Category=1 + h(p.n, "dp_cat") % 3, Disability_StartDate=sanction)
        r["_person"], r["_key"], r["_status"] = p, str(bid), "Stopped" if stopped else "Active"
        rows.append(r)
    return rows


# ---------------------------------------------------------------- SQL writers
def sql_text(v, kind):
    if v is None:
        return "NULL"
    if isinstance(v, (int,)) and not isinstance(v, bool):
        return str(v)
    s = str(v.isoformat() if isinstance(v, date) else v).replace("'", "''")
    if kind == "clickhouse":
        s = s.replace("\\", "\\\\")
    return ("N'" + s + "'") if kind == "mssql" else ("'" + s + "'")


def batches(rows, size):
    for k in range(0, len(rows), size):
        yield rows[k:k + size]


def values(rows, cols, kind):
    return ",\n".join("(" + ", ".join(sql_text(r.get(c), kind) for c in cols) + ")" for r in rows)


def link_rows():
    out = []
    for scheme, rows in (("MMMDSY", MMMDSY), ("IHRMS", IHRMS), ("PENSION", PENSION), ("OAP", OAP), ("WP", WP), ("DP", DP), ("OP", OP)):
        catalog, schema, table = SOURCE[scheme]
        for r in rows:
            out.append(dict(unified_beneficiary_id=r["_person"].ubi, participant_code=PARTICIPANT[scheme], scheme_code=scheme,
                            source_catalog=catalog, source_schema=schema, source_table=table, source_record_key=r["_key"],
                            enrolment_status=r["_status"], linked_on=LINKED_ON[scheme], link_status="Active"))
    out.sort(key=lambda r: (r["unified_beneficiary_id"], r["scheme_code"]))
    for k, r in enumerate(out, 1):
        r["link_id"] = f"LNK{k:08d}"
    return out


CITIZEN_COLS = [("unified_beneficiary_id", "String"), ("name_first", "String"), ("name_last", "String"), ("gender", "LowCardinality(String)"),
                ("birth_date", "Date32"), ("birth_year", "UInt16"), ("relation_type", "LowCardinality(String)"), ("relation_name", "String"),
                ("district", "LowCardinality(String)"), ("block", "LowCardinality(String)"), ("village", "String"), ("pincode", "String"),
                ("mobile", "String"), ("caste", "LowCardinality(String)"), ("annual_income", "UInt32"), ("record_status", "LowCardinality(String)"),
                ("created_on", "Date")]
LINK_COLS = [("link_id", "String"), ("unified_beneficiary_id", "String"), ("participant_code", "LowCardinality(String)"),
             ("scheme_code", "LowCardinality(String)"), ("source_catalog", "LowCardinality(String)"), ("source_schema", "LowCardinality(String)"),
             ("source_table", "LowCardinality(String)"), ("source_record_key", "String"), ("enrolment_status", "LowCardinality(String)"),
             ("linked_on", "Date"), ("link_status", "LowCardinality(String)")]


def clickhouse_sql(version):
    citizens = [dict(unified_beneficiary_id=p.ubi, name_first=p.first, name_last=p.last, gender=p.gender, birth_date=p.birth,
                     birth_year=p.birth.year, relation_type=p.relation_type, relation_name=p.relation_name, district=p.district,
                     block=p.block, village=p.village, pincode=p.pincode, mobile=p.mobile, caste=p.caste, annual_income=p.income,
                     record_status="Active", created_on=date(2026, 12, 1)) for p in PEOPLE_LIST]
    out = []
    for table, cols, rows, comment in (
            ("citizen", CITIZEN_COLS, citizens, "the unified beneficiary registry: one row per person"),
            ("link", LINK_COLS, link_rows(), "one row per department record, linking it to its registry person (exact links only)")):
        names = [c for c, _ in cols]
        # The comment is written before the rows; rows= lets the setup job tell a complete table from one a
        # failed run left part-filled (it refills unless total_rows matches).
        out.append(f"DROP TABLE IF EXISTS ubi.{table};")
        out.append(f"CREATE TABLE ubi.{table} (\n  " + ",\n  ".join(f"`{c}` {t}" for c, t in cols)
                   + f"\n) ENGINE = MergeTree ORDER BY {names[1] if table == 'link' else names[0]}\n"
                   f"COMMENT 'SYNTHETIC test data (sdip-clickhouse-setup seedSyntheticRegistry) {version} rows={len(rows)}: {comment}';")
        for b in batches(rows, 5000):
            out.append(f"INSERT INTO ubi.{table} ({', '.join(names)}) VALUES\n{values(b, names, 'clickhouse')};")
    return "\n".join(out) + "\n"


def pg_table(fq, cols, types, rows, version, comment):
    out = [f"DROP TABLE IF EXISTS {fq};", f"CREATE TABLE {fq} (\n  " + ",\n  ".join(f"{c.lower()} {types.get(c, 'text')}" for c in cols) + "\n);"]
    for b in batches(rows, 1000):
        out.append(f"INSERT INTO {fq} ({', '.join(c.lower() for c in cols)}) VALUES\n{values(b, cols, 'pg')};")
    out.append(f"COMMENT ON TABLE {fq} IS 'SYNTHETIC test data (sdip-postgres seedSynthetic) {version}: {comment}';")
    out.append(f"GRANT SELECT ON {fq} TO sdip_read;")
    return out


MMMDSY_COLS = ["beneficiary_id", "beneficiary_name", "dob", "ref_code", "block_name", "location_code", "district", "address", "mobile",
               "vault_key", "aadhar_decrypt", "has_valid_aadhaar"]


def postgres_sql(db, version):
    out = ["\\set ON_ERROR_STOP on", "SET client_min_messages TO warning;", "BEGIN;", "CREATE SCHEMA IF NOT EXISTS raw;",
           "GRANT USAGE ON SCHEMA raw TO sdip_read;"]
    if db == "sswcd":
        out += pg_table("raw.mmmdsy_full_enriched", MMMDSY_COLS, {}, MMMDSY, version, "MMMDSY beneficiaries (women)")
    else:
        table, rows, what = {"oap": ("old_age_pension", OAP, "old age pension beneficiaries"), "widow_pension": ("widow_pension", WP, "widow pension beneficiaries (women)"),
                             "disability_pension": ("disability_pension", DP, "disability pension beneficiaries"),
                             "orphan_pension": ("orphan_pension", OP, "orphan pension beneficiaries (dependent children)")}[db]
        out += pg_table(f"raw.{table}", OAP_COLUMNS, OAP_TYPES, rows, version, what)
    out.append("COMMIT;")
    return "\n".join(out) + "\n"


IHRMS_COLS = ["StateID", "empcd", "deptid", "department", "officeid", "office", "designation_code", "designation", "employee_name",
              "name_local", "father_husband_name", "dob", "gender", "caste", "religion", "blood_group", "marital_status_code",
              "marital_status", "date_of_joining", "date_of_retirement", "class", "pan", "address", "house_no", "street_no", "village",
              "town", "block", "district_code", "district", "state", "pincode", "mobile", "phone", "email", "permanent_address",
              "permanent_pincode", "home_state_code", "home_state", "home_district_code", "home_district", "home_town"]
IHRMS_WIDE = {"office": 70, "permanent_address": 54}


def sqlserver_sql(version):
    cols = ",\n  ".join(f"[{c}] " + ("BIGINT" if c in ("officeid", "class") else f"NVARCHAR({IHRMS_WIDE.get(c, 50)})") + " NULL" for c in IHRMS_COLS)
    out = ["SET NOCOUNT ON;", "IF DB_ID('ihrms') IS NULL CREATE DATABASE ihrms;", "GO", "USE ihrms;", "GO",
           "IF OBJECT_ID(N'dbo.[employee_detail]', N'U') IS NOT NULL DROP TABLE dbo.[employee_detail];", "GO",
           f"CREATE TABLE dbo.[employee_detail] (\n  {cols}\n);", "GO"]
    for b in batches(IHRMS, 500):
        out.append(f"INSERT INTO dbo.[employee_detail] ({', '.join(f'[{c}]' for c in IHRMS_COLS)}) VALUES\n{values(b, IHRMS_COLS, 'mssql')};\nGO")
    out.append(f"EXEC sys.sp_addextendedproperty @name = N'sdip_seed', @value = N'{version}', @level0type = N'SCHEMA', @level0name = N'dbo',"
               " @level1type = N'TABLE', @level1name = N'employee_detail';\nGO")
    return "\n".join(out) + "\n"


PENSION_COLS = ["PPO_NO", "NAME", "EMP_CODE", "CONTACT_NO", "EMAIL", "RESIDENTIAL_ADDRESS", "TREASURY_NAME", "GENDER", "FATHER_HUSBAND_NAME",
                "DATE_OF_BIRTH", "DESIGNATION_NAME", "DEPARTMENT_NAME", "OFFICE_NAME", "IFSC_CODE", "IS_KYC_COMPLETED", "PEN_IS_NRI"]
PENSION_WIDE = {"PPO_NO": 52, "NAME": 60, "RESIDENTIAL_ADDRESS": 64, "TREASURY_NAME": 68, "FATHER_HUSBAND_NAME": 64,
                "DESIGNATION_NAME": 76, "DEPARTMENT_NAME": 68, "OFFICE_NAME": 60}
PSP_COLS = ["FILE_NAME", "LOGIN_ID", "PPO_NO", "NAME", "VERIFY_UID_NAME", "GENDER", "DATE_OF_BIRTH", "FATHER_HUSBAND_NAME", "TREASURY",
            "BANK_IFSC_CODE", "BANK_ACCOUNT_NO", "MOBILE_NO", "UID_NUMBER"]
PSP_WIDE = {"FILE_NAME": 104, "PPO_NO": 52, "NAME": 60, "VERIFY_UID_NAME": 60, "FATHER_HUSBAND_NAME": 64, "TREASURY": 68}


def oracle_sql(version):
    out = ["WHENEVER SQLERROR EXIT FAILURE", "SET FEEDBACK OFF DEFINE OFF SQLBLANKLINES ON"]
    for table, cols, wide, rows in (("PENSION_DATA", PENSION_COLS, PENSION_WIDE, PENSION), ("PSP_PENSIONERS", PSP_COLS, PSP_WIDE, psp_rows(PENSION))):
        ddl = ",\n  ".join(f"{c} VARCHAR2({wide.get(c, 50)} CHAR)" for c in cols)
        out.append("DECLARE n NUMBER;\nBEGIN\n"
                   f"  SELECT COUNT(*) INTO n FROM user_tables WHERE table_name = '{table}';\n"
                   f"  IF n > 0 THEN EXECUTE IMMEDIATE 'DROP TABLE {table} PURGE'; END IF;\n"
                   f"  EXECUTE IMMEDIATE q'[CREATE TABLE {table} (\n  {ddl}\n)]';\nEND;\n/")
        for b in batches(rows, 200):
            body = "\n".join(f"  INTO {table} ({', '.join(cols)}) VALUES (" + ", ".join(sql_text(r.get(c), 'oracle') for c in cols) + ")" for r in b)
            out.append(f"INSERT ALL\n{body}\nSELECT 1 FROM dual;")
        out.append(f"COMMENT ON TABLE {table} IS 'SYNTHETIC test data (sdip-oracle seedSynthetic) {version}';")
        out.append("COMMIT;")
    out.append("EXIT")
    return "\n".join(out) + "\n"


MMMDSY, IHRMS, PENSION = mmmdsy_rows(), ihrms_rows(), pension_rows()
OAP, WP, DP, OP = (social_rows(x) for x in SOCIAL)
SEED_VERSION = "ubi-seed-" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
TARGETS = {
    "clickhouse": lambda: clickhouse_sql(SEED_VERSION),
    "sswcd": lambda: postgres_sql("sswcd", SEED_VERSION),
    "oap": lambda: postgres_sql("oap", SEED_VERSION),
    "widow_pension": lambda: postgres_sql("widow_pension", SEED_VERSION),
    "disability_pension": lambda: postgres_sql("disability_pension", SEED_VERSION),
    "orphan_pension": lambda: postgres_sql("orphan_pension", SEED_VERSION),
    "ihrms": lambda: sqlserver_sql(SEED_VERSION),
    "treasury": lambda: oracle_sql(SEED_VERSION),
}


def main(argv):
    if len(argv) != 3 or argv[1] not in [*TARGETS, "all"]:
        sys.exit(__doc__)
    out = Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for name in TARGETS if argv[1] == "all" else [argv[1]]:
        (out / f"{name}.sql").write_text(TARGETS[name](), encoding="utf-8")
        (out / f"{name}.version").write_text(SEED_VERSION + "\n")
        print(f"{name}: {out / (name + '.sql')} ({SEED_VERSION})")


if __name__ == "__main__":
    main(sys.argv)
