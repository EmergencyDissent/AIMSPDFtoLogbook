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

# Filtering safeguards (recommended True for UK CAA / EASA Part-FCL compliance)
EXCLUDE_SUPERNUMERARY = True  # Excludes 's'-prefixed jumpseat observation sectors (keeps 'u' line training)
EXCLUDE_BASE_TRAINING = True  # Excludes base training circuit blocks (e.g. flt 8041 or Dep == Arr circuits)

# Optional: Pre-airline / Flight School carried-forward totals ("HH:MM", leave "00:00" if none)
PREVIOUS_DATE = ""         # e.g. "01/06/11" (leave blank to leave Date cell empty)
PREVIOUS_TOTAL = "00:00"   # e.g. "212:36"
PREVIOUS_PIC = "00:00"     # e.g. "100:12"
PREVIOUS_COPLT = "00:00"   # e.g. "62:06"
PREVIOUS_INSTR = "00:00"   # e.g. "00:00" (or Dual/Instr if tracked in that column)
PREVIOUS_SIM = "00:00"     # e.g. "00:00"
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

BASE_TRAINING_FLIGHTS = {"8041"}


def infer_actype(reg: str) -> str:
    r = reg.upper().strip()
    if not r:
        return ""
    if r.startswith(("G-UZMA", "G-UZMB", "G-UZMC", "G-UZMD", "G-UZME", "G-UZMF")):
        return "321"
    if r.startswith(("G-UZ", "OE-I", "HB-JX", "HB-JY", "G-EZT", "G-EZU", "G-EZW")):
        return "320"
    if r.startswith(("G-EZR", "G-EZO")):
        return "320"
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


def hhmm_to_mins(val: str) -> int:
    if isinstance(val, str) and ":" in val:
        h, m = map(int, val.strip().split(":"))
        return h * 60 + m
    return 0


def sum_hhmm(series) -> str:
    return fmt_hhmm(sum(hhmm_to_mins(v) for v in series))


def parse_pdf_dt(d_str: str, t_str: str) -> datetime:
    return datetime.strptime(f"{d_str} {t_str}", "%d-%m-%Y %I:%M:%p")


def build_previous_row():
    prev_vals = [PREVIOUS_TOTAL, PREVIOUS_PIC, PREVIOUS_COPLT, PREVIOUS_INSTR, PREVIOUS_SIM]
    if not any(hhmm_to_mins(v) > 0 for v in prev_vals):
        return None
    return {
        "Date": PREVIOUS_DATE,
        "Flight": "PREVIOUS",
        "DepPlace": "",
        "DepTime": "",
        "ArrPlace": "",
        "ArrTime": "",
        "ACType": "",
        "Reg": "",
        "FltTime": PREVIOUS_TOTAL if hhmm_to_mins(PREVIOUS_TOTAL) > 0 else "",
        "PicName": "Previous Experience / Flight School",
        "PIC": PREVIOUS_PIC if hhmm_to_mins(PREVIOUS_PIC) > 0 else "",
        "CoPlt": PREVIOUS_COPLT if hhmm_to_mins(PREVIOUS_COPLT) > 0 else "",
        "Instr": PREVIOUS_INSTR if hhmm_to_mins(PREVIOUS_INSTR) > 0 else "",
        "SimTime": PREVIOUS_SIM if hhmm_to_mins(PREVIOUS_SIM) > 0 else "",
        "SimType": "",
        "Takeoff": "",
        "Touchdown": "",
        "STD": "",
        "STA": "",
        "DutyCode": "",
        "Source": "Carried Forward",
    }


def main():
    pdf_path = find_pdf_path()
    print(f"Reading '{pdf_path}'...")
    reader = pypdf.PdfReader(pdf_path)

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
    prefix_re = re.compile(
        r"^AIMS_PostT3\s+(\d+)\s+([A-Z\s\-']+?)\s+(?:([A-Z0-9/]{2,6})\s+)?(\d{2}-\d{2}-\d{4})$"
    )

    upgrade_dt = datetime.strptime(UPGRADE_DATE, "%d/%m/%Y") if UPGRADE_DATE else None
    cutoff_dt = datetime.strptime(CUTOFF_DATE, "%d/%m/%Y") if CUTOFF_DATE else None

    detected_crew = ""
    raw_block_count = 0
    excluded_ground = 0
    excluded_supernumerary = 0
    excluded_base_training = 0
    main_rows = []
    cross_rows = []

    prev_row = build_previous_row()
    if prev_row:
        main_rows.append(prev_row)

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
            cleaned_name = re.sub(r"\b([A-Z]{2,})\s+([A-Z])\b", r"\1\2", crew_name.strip())
            detected_crew = f"{cleaned_name} ({crew_id})"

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

            # Rejoin split prefix + flight number if AIMS separated them (e.g. ["LGW", "ZRH", "s", "5113"])
            tail = hdr_tokens[2:]
            if len(tail) >= 2 and re.fullmatch(r"[A-Za-z]", tail[-2]) and re.fullmatch(r"\d+[A-Za-z]?", tail[-1]):
                tail = tail[:-2] + [tail[-2] + tail[-1]]

            reg = tail[0] if len(tail) == 2 else ""
            raw_flt = tail[1] if len(tail) == 2 else (tail[0] if len(tail) == 1 else "")

            # Check for AIMS flight prefixes ('s' = supernumerary jumpseat, 'u' = under line training)
            m_flt = re.fullmatch(r"([A-Za-z])?(\d+[A-Za-z]?)", raw_flt)
            flt_prefix = m_flt.group(1).lower() if (m_flt and m_flt.group(1)) else ""
            flt_clean = m_flt.group(2) if m_flt else raw_flt

            if len(dts) in (4, 6):
                # Exclude supernumerary jumpseat observation sectors
                if EXCLUDE_SUPERNUMERARY and flt_prefix == "s":
                    excluded_supernumerary += 1
                    continue

                # Exclude base training circuit blocks (e.g. flight 8041 or same-airfield airborne circuits)
                is_base_training = (
                    flt_clean in BASE_TRAINING_FLIGHTS
                    or (dep and dep == arr and len(dts) == 6)
                )
                if EXCLUDE_BASE_TRAINING and is_base_training:
                    excluded_base_training += 1
                    continue

                std, sta, atd = dts[0], dts[1], dts[2]
                takeoff = dts[3] if len(dts) == 6 else None
                touchdown = dts[4] if len(dts) == 6 else None
                ata = dts[5] if len(dts) == 6 else dts[3]

                mins = int((ata - atd).total_seconds() // 60)
                if mins < 0:
                    mins += 24 * 60
                dur = fmt_hhmm(mins)

                source_label = "Return-to-Stand" if len(dts) == 4 else (
                    "Line Training" if flt_prefix == "u" else "Operating Sector"
                )

                row = {
                    "Date": op_dt.strftime("%d/%m/%y"),
                    "Flight": int(flt_clean) if flt_clean.isdigit() else flt_clean,
                    "DepPlace": dep,
                    "DepTime": atd.strftime("%H:%M"),
                    "ArrPlace": arr,
                    "ArrTime": ata.strftime("%H:%M"),
                    "ACType": infer_actype(reg),
                    "Reg": reg,
                    "FltTime": dur,
                    "PicName": "",
                    "PIC": dur if role_col == "PIC" else "",
                    "CoPlt": dur if role_col == "CoPlt" else "",
                    "SimTime": "",
                    "SimType": "",
                    "Takeoff": takeoff.strftime("%H:%M") if takeoff else "",
                    "Touchdown": touchdown.strftime("%H:%M") if touchdown else "",
                    "STD": std.strftime("%H:%M"),
                    "STA": sta.strftime("%H:%M"),
                    "DutyCode": "",
                    "Source": source_label,
                }
            else:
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
                "SimTime": DEFAULT_SIM_TIME,
                "SimType": duty_code,
                "Takeoff": "",
                "Touchdown": "",
                "STD": "",
                "STA": "",
                "DutyCode": duty_code,
                "Source": "Simulator",
            }
        else:
            # Non-sim ground duties (e.g. ASEC, SBY, TRG)
            excluded_ground += 1
            continue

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
    print(f"AIMS Blocks    : {raw_block_count}")
    print(f"Excluded       : Ground/Non-Sim: {excluded_ground} | Supernumerary: {excluded_supernumerary} | Base Training: {excluded_base_training}")
    print(f"Extracted Rows : {len(main_df)} (Flights: {sum(main_df['FltTime'] != '')}, Sims: {sum(main_df['SimTime'] != '')})")
    print(f"Total FltTime  : {sum_hhmm(main_df['FltTime'])}")
    print(f"PIC Total      : {sum_hhmm(main_df['PIC'])}")
    print(f"CoPlt Total    : {sum_hhmm(main_df['CoPlt'])}")
    print(f"SimTime Total  : {sum_hhmm(main_df['SimTime'])}")
    if not cross_df.empty:
        print(f"Crossover Rows : {len(cross_df)} (from {CUTOFF_DATE} onwards)")
    print(f"Saved Output   : {out_path}")


if __name__ == "__main__":
    main()
