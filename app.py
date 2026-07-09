import io

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Leahy Application Cleaner")
st.title("Leahy Application Cleaner")
st.write(
    "Upload a properly formatted grant application export (.xlsx). "
    "The app standardizes it and returns a cleaned file."
)

FOCUS_COL_CANDIDATES = ["Priority Focus Areas", "Leahy Institute Priority Focus Areas"]
LONG_DESC_COL = (
    "Please describe your proposed project. For guidance on how to structure "
    "your answer, please consult the Leahy Institute Evaluation Rubric."
)
EXPENSES_COL = "Please outline the primary project expenses you anticipate."

# (new, old) — applied only when `old` is present, which is how the newer
# schema is auto-detected. Older files simply skip these.
APPLICANT_PARTNER = [
    ("Applicant Organization", "Application Organization"),
    ("Applicant Contact Name", "Applicant"),
    ("Applicant Email Address", "Applicant Email Address"),
    ("Applicant Phone Number", "Applicant Phone Number"),
    ("Partner Organization", "Partner Organization"),
    ("Partner Contact Name", "Partner Name"),
    ("Partner Email Address", "Partner Email Address"),
    ("Partner Phone", "Partner Phone Number"),
]

REQUIRED = [
    "Amount Requested",
    "Application ID#",
    "Application",
    "Submission Date",
    EXPENSES_COL,
    LONG_DESC_COL,
]


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()

    # In these exports the real header sits in the first data row.
    df.columns = df.iloc[0]
    df = df.drop(index=df.index[0])
    df.columns = df.columns.str.strip()
    df = df.dropna(axis=1, how="all")

    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise KeyError(missing)

    # Amounts -> whole-dollar integers. Keep the decimal point so cents
    # aren't concatenated into the dollars (that was the 100x bug).
    df["Amount Requested"] = (
        df["Amount Requested"]
        .astype(str)
        .str.replace(r"[$,]", "", regex=True)
        .str.strip()
        .replace("", pd.NA)
        .astype(float)
        .round()
        .astype("Int64")
    )

    df = df.dropna(subset=["Application ID#"])

    df["Long Description"] = df[LONG_DESC_COL]
    focus_col = next((c for c in FOCUS_COL_CANDIDATES if c in df.columns), None)
    if focus_col is None:
        raise KeyError(FOCUS_COL_CANDIDATES)
    df["focus"] = df[focus_col]
    df["expenses"] = df[EXPENSES_COL]

    # Gather the distinct focus areas (null-safe).
    focus_areas = set()
    for vals in df["focus"]:
        if pd.isna(vals):
            continue
        for area in str(vals).split(","):
            focus_areas.add(area.strip())
    focus_areas.discard("")

    out = pd.DataFrame()
    out["App ID"] = df["Application ID#"]
    out["Capacity"] = df["Amount Requested"] <= 20000
    out["Project Title"] = df["Application"]
    out["Amount Requested"] = df["Amount Requested"]
    out["Notes"] = pd.NA
    out["Leads"] = pd.NA
    out["Interns Mentioned"] = df["Long Description"].str.contains(
        "intern", case=False, na=False
    ) | df["expenses"].str.contains("intern", case=False, na=False)
    out["Submission Date"] = df["Submission Date"]

    # One boolean column per focus area (null-safe).
    encoding = {}
    for area in focus_areas:
        col = {}
        for idx, vals in df["focus"].items():
            present = False
            if pd.notna(vals):
                present = any(v.strip() == area for v in str(vals).split(","))
            col[idx] = present
        encoding[area] = col
    if encoding:
        out = out.join(pd.DataFrame(encoding))

    # Newer-schema applicant/partner columns, added only when present.
    for new, old in APPLICANT_PARTNER:
        if old in df.columns:
            out[new] = df[old]

    if "Short Project Description" in out.columns:
        front = [
            "App ID",
            "Capacity",
            "Project Title",
            "Amount Requested",
            "Short Project Description",
        ]
        out = out[front + [c for c in out.columns if c not in front]]

    return out.sort_values(by="App ID", ascending=True)


uploaded = st.file_uploader("Application export", type=["xlsx"])

if uploaded is not None:
    try:
        raw = pd.read_excel(uploaded)
        result = clean(raw)
    except KeyError as e:
        cols = e.args[0] if e.args else e
        names = ", ".join(map(str, cols)) if isinstance(cols, list) else str(cols)
        st.error(
            f"This file is missing expected columns: {names}. "
            "Is it the correct template?"
        )
    except Exception as e:  # noqa: BLE001 - surface anything else plainly
        st.error(f"Could not process this file: {e}")
    else:
        st.success(f"Cleaned {len(result)} applications.")
        st.dataframe(result.head(20))

        buffer = io.BytesIO()
        result.to_excel(buffer, index=False)
        buffer.seek(0)
        st.download_button(
            "Download cleaned.xlsx",
            data=buffer,
            file_name="cleaned.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
