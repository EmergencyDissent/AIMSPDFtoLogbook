import glob
import os
import re
import sys
from datetime import datetime
import pandas as pd
import pypdf

# ==============================================================================
# USER SETTINGS (Colleagues only need to edit these lines if desired)
# ==============================================================================
PDF_FILE = ""              # Leave blank to auto-detect the first PDF in the folder
OUTPUT_FORMAT = "ods"      # "ods" (LibreOffice) or "xlsx" (Excel)
DEFAULT_ROLE = "CoPlt"     # "CoPlt" or "PIC"
UPGRADE_DATE = ""          # Optional "DD/MM/YYYY" (e.g. "15/06/2018") -> CoPlt before, PIC on/after
CUTOFF_DATE = ""           # Optional "DD/MM/YYYY" to split rows after this date into a 2nd crosscheck tab
INCLUDE_SIMS = True        # True = include sim sessions with default duration in Column R
DEFAULT_SIM_TIME = "04:00" # Default duration assigned to simulator duty codes
# ==============================================================================

BASE_COLS = [
    "Date", "Flight", "DepPlace", "DepTime", "ArrPlace", "ArrTime",
    "ACType", "Reg", "FltTime", "PicName", "TKoffsDay", "TKoffsNight",
    "LandsDay", "LandsNight", "PIC", "CoPlt", "Instr", "SimTime", "SimType"
]
EXTRA_COLS = ["Takeoff", "Touchdown", "STD", "STA", "DutyCode", "Source"]
ALL_COLS = BASE_COLS + EXTRA_COLS

SIM_CODES = {
    "SIM", "SIML", "LOE", "LOEV", "LOEX",
    "OPC", "OPCV", "LIPC", "LPCA", "LPCB", "FBS"
}

# Standard easyJet Airbus family lookup by registration prefix (fallbacks to blank if unknown)
def infer_actype(reg: str) -> str:
    r = reg.upper().strip()
    if not r:
        return ""
    # easyJet A321neo (G-UZM* / OE-IS* etc. - common UK/EU blocks)
    if r.startswith(("G-UZMA", "G-UZMB", "G-UZMC", "G-UZMD", "G-UZME", "G-UZMF")):
        return "321"
    # easyJet A320ceo & A320neo blocks
    if r.startswith(("G-UZ", "OE-I", "HB-JX", "HB-JY", "G-EZT", "G-EZU", "G-EZW")):
        return "320"
    # Specific A320ceo exceptions inside G-EZO* / G-EZR*
    if r.startswith(("G-EZR", "G-EZO")):
        return "320"
    # Classic easyJet A319 blocks (G-EZAA..G-EZIZ, G-EJAR, G-EJJB, OE-L*, HB-J*)
    if r.startswith(("G-EZ", "G-EJ", "OE-L", "HB-J")):
        return "319"
    return ""


def find_pdf_path() -> str:
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        return sys.argv[1]
    if PDF_FILE and os.path.isfile(PDF_FILE):
        return PDF_FILE
    pdfs = sorted(glob.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError("No PDF file found in this folder. Place the AIMS PDF alongside this script.")
    if len(pdfs) > 1:
        print(f"Multiple PDFs found; using '{pdfs[0]}'. (To pick another, set PDF_FILE at top of script.)")
    return pdfs[0]


def fmt_hhmm(mins: int) -> str:
    hrs, m = divmod(int(mins), 60)
    return f"{hrs:02d}:{m:02d}"


def sum_hhmm(series) -> str:
    total_m = 0
    for val in series:
        if isinstance(val, str) and ":" in val:
            h, m = map(int, val.split(":"))
            total_m += h * 60 + m
    return fmt_hhmm(total_m)


def parse_pdf_dt(d_str: str, t_str: str) -> datetime:
    return datetime.strptime(f"{d_str} {t_str}", "%d-%m-%Y %I:%M:%p")


def main():
    pdf_path = find_pdf_path()
    print(f"Reading '{pdf_path}'...")
    reader = pypdf.PdfReader(pdf_path)

    # Normalize whitespace across all pages and stitch wrapped tokens
    full_chunks = []
    for page in reader.pages:
        txt = page.extract_text() or ""
        norm = re.sub(r"\s+", " ", txt).strip()
        norm = re.sub(r"AIMS_Po\s*stT3", "AIMS_PostT3", norm)
        norm = re.sub(r"(\d{2}-\d{2}-)\s*(\d{4})", r"\1\2", norm)
        norm = re.sub(r"(\d{2}:\d{2}:[AP])\s*M\b", r"\1M", norm)
        full_chunks.append(norm)

    full_text = " ".join(full_chunks)
    parts = re.split(r"(?=AIMS_PostT3\b)", full_text)

    dt_re = re.compile(r"\b(\d{2}-\d{2}-\d{4})\s+(\d{2}:\d{2}:[AP]M)\b")
    age_re = re.compile(r"Roster Data [<>] 18 Months Old")
    # Matches: AIMS_PostT3 <CrewID> <Crew Name...> [Optional DutyCode] <DD-MM-YYYY>
    prefix_re = re.compile(
        r"^AIMS_PostT3\s+(\d+)\s+([A-Z\s\-']+?)\s+(?:([A-Z0-9/]{2,6})\s+)?(\d{2}-\d{2}-\d{4})$"
    )

    upgrade_dt = datetime.strptime(UPGRADE_DATE, "%d/%m/%Y") if UPGRADE_DATE else None
    cutoff_dt = datetime.strptime(CUTOFF_DATE, "%d/%m/%Y") if CUTOFF_DATE else None

    detected_crew = ""
    raw_block_count = 0
    excluded_ground = 0
    main_rows = []
    cross_rows = []

    for part in parts:
        if not part.startswith("AIMS_PostT3"):
            continue
        m_age = age_re.search(part)
        if not m_age:
            continue

        raw_block_count += 1
        before_age = part[:m_age.start()].strip()
        after_age = part[m_age.end():].strip()

        m_pref = prefix_re.match(before_age)
        if not m_pref:
            continue

        crew_id, crew_name, duty_code, op_date_str = m_pref.groups()
        duty_code = (duty_code or "").strip()
        op_dt = datetime.strptime(op_date_str, "%d-%m-%Y")

        if not detected_crew:
            # Rejoin single-letter line-wrap splits in crew names (e.g. "SIMPSO N LUKE" -> "SIMPSON LUKE")
            cleaned_name = re.sub(r"\b([A-Z]{2,})\s+([A-Z])\b", r"\1\2", crew_name.strip())
            detected_crew = f"{cleaned_name} ({crew_id})"

        # Determine whether flight hours go into PIC or CoPlt
        if upgrade_dt:
            role_col = "PIC" if op_dt >= upgrade_dt else "CoPlt"
        else:
            role_col = DEFAULT_ROLE

        row = None

        if duty_code == "":
            dt_matches = list(dt_re.finditer(after_age))
            dts = [parse_pdf_dt(m.group(1), m.group(2)) for m in dt_matches]
            hdr_tokens = (after_age[:dt_matches[0].start()].strip() if dt_matches else after_age).split()

            dep = hdr_tokens[0] if len(hdr_tokens) >= 1 else ""
            arr = hdr_tokens[1] if len(hdr_tokens) >= 2 else ""
            reg = hdr_tokens[2] if len(hdr_tokens) == 4 else ""
            flt = hdr_tokens[3] if len(hdr_tokens) == 4 else (hdr_tokens[2] if len(hdr_tokens) == 3 else "")

            # Operating flight (6 timestamps) or Return-to-Stand flight (4 timestamps: STD, STA, ATD, ATA)
            if len(dts) in (4, 6):
                std, sta, atd = dts[0], dts[1], dts[2]
                takeoff = dts[3] if len(dts) == 6 else None
                touchdown = dts[4] if len(dts) == 6 else None
                ata = dts[5] if len(dts) == 6 else dts[3]

                mins = int((ata - atd).total_seconds() // 60)
                if mins < 0:
                    mins += 24 * 60
                dur = fmt_hhmm(mins)

                row = {
                    "Date": op_dt.strftime("%d/%m/%y"),
                    "Flight": int(flt) if flt.isdigit() else flt,
                    "DepPlace": dep,
                    "DepTime": atd.strftime("%H:%M"),
                    "ArrPlace": arr,
                    "ArrTime": ata.strftime("%H:%M"),
                    "ACType": infer_actype(reg),
                    "Reg": reg,
                    "FltTime": dur,
                    "PicName": "",  # Not present in AIMS roster history PDF
                    "PIC": dur if role_col == "PIC" else "",
                    "CoPlt": dur if role_col == "CoPlt" else "",
                    "SimTime": "",
                    "SimType": "",
                    "Takeoff": takeoff.strftime("%H:%M") if takeoff else "",
                    "Touchdown": touchdown.strftime("%H:%M") if touchdown else "",
                    "STD": std.strftime("%H:%M"),
                    "STA": sta.strftime("%H:%M"),
                    "DutyCode": "",
                    "Source": "Return-to-Stand" if len(dts) == 4 else "Operating Sector",
                }
            else:
                # Ground / surface positioning sector (STD/STA only, no ATD/ATA or aircraft reg)
                excluded_ground += 1
                continue

        elif INCLUDE_SIMS and duty_code in SIM_CODES:
            row = {
                "Date": op_dt.strftime("%d/%m/%y"),
                "Flight": "",
                "DepPlace": "",
                "DepTime": "",
                "ArrPlace": "",
                "ArrTime": "",
                "ACType": "",
                "Reg": "",
                "FltTime": "",
                "PicName": "",
                "PIC": "",
                "CoPlt": "",
                "SimTime": DEFAULT_SIM_TIME,  # Column R (18th column)
                "SimType": duty_code,
                "Takeoff": "",
                "Touchdown": "",
                "STD": "",
                "STA": "",
                "DutyCode": duty_code,
                "Source": "Simulator",
            }

        if row:
            if cutoff_dt and op_dt >= cutoff_dt:
                cross_rows.append(row)
            else:
                main_rows.append(row)

    def to_clean_df(rows):
        df = pd.DataFrame(rows)
        for col in ALL_COLS:
            if col not in df.columns:
                df[col] = ""
        return df[ALL_COLS].fillna("")

    main_df = to_clean_df(main_rows)
    cross_df = to_clean_df(cross_rows)

    base_name = os.path.splitext(os.path.basename(pdf_path))[0]
    ext = OUTPUT_FORMAT.lower().lstrip(".")
    out_path = f"{base_name}_Logbook.{ext}"
    engine = "odf" if ext == "ods" else "openpyxl"

    with pd.ExcelWriter(out_path, engine=engine) as writer:
        main_df.to_excel(writer, sheet_name="Extracted_Logbook", index=False)
        if not cross_df.empty:
            cross_df.to_excel(writer, sheet_name="Crossover_Check", index=False)

    print(f"\nPilot Detected : {detected_crew}")
    print(f"AIMS Blocks    : {raw_block_count} (Ground positioning excluded: {excluded_ground})")
    print(f"Extracted Rows : {len(main_df)} (Flights: {sum(main_df['FltTime'] != '')}, Sims: {sum(main_df['SimTime'] != '')})")
    print(f"PIC Total      : {sum_hhmm(main_df['PIC'])}")
    print(f"CoPlt Total    : {sum_hhmm(main_df['CoPlt'])}")
    print(f"SimTime Total  : {sum_hhmm(main_df['SimTime'])}")
    if not cross_df.empty:
        print(f"Crossover Rows : {len(cross_df)} (from {CUTOFF_DATE} onwards)")
    print(f"Saved Output   : {out_path}")


if __name__ == "__main__":
    main()