"""Evaluate saved leave-one-day-out (LODO) meal–CGM predictions. No model fitting.

Run with Python 3.10+, numpy, pandas >= 2, scipy and openpyxl (XLSX only).
Set BASE to the project or results directory containing lodo_predictions_all.csv.
Prediction columns: subject, test_day, meal_ts_utc, target, method, y_true, y_pred.
Optional cohort: Glucose_Cohort.xlsx or participant_characteristics.csv
(subject, HbA1c_percent, FPG_mg_dL). Only aggregate results are saved.
"""
import os
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import wilcoxon

IN_COLAB = "google.colab" in sys.modules
DEFAULT = "/content/drive/MyDrive/Colab Notebooks/PASTA" if IN_COLAB else "."
BASE = Path(os.getenv("GLUCOSE_BASE", DEFAULT))
CLINICAL = None  # Auto-detect a cohort file, or set a CSV/XLSX path.
TARGETS = {"peak": "mg/dL", "rise": "mg/dL", "iauc": "mg·min/dL"}
CROSS, PERSONAL, UNION, ADAPTIVE = "cross_only", "personal_only", "cross_ft", "adaptive_blend"
FIXED = "constant_0.30"
METHODS = [CROSS, PERSONAL, UNION, ADAPTIVE]
# cross_ft is the Cross+union strategy. All contrasts use A minus B.
PRIMARY = [(UNION, CROSS), (ADAPTIVE, CROSS), (UNION, PERSONAL),
           (ADAPTIVE, PERSONAL), (ADAPTIVE, UNION)]
DESCRIPTIVE = [(UNION, CROSS), (ADAPTIVE, CROSS), (ADAPTIVE, UNION),
               (FIXED, UNION), (ADAPTIVE, FIXED)]


def read_csv(path):
    try:
        return pd.read_csv(path, encoding="utf-8-sig")
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="cp949")


def subject_ids(values):
    ids = values.astype(str).str.strip().str.extract(r"(?i)^(?:no\s*|e)?0*(\d+)(?:\.0+)?$", expand=False)
    if ids.isna().any():
        raise ValueError("Expected subject IDs such as E001, no1 or 1.")
    return ids.astype(int)


def load_predictions(path):
    p = read_csv(path)
    p = p[p.method.isin(METHODS)].copy()
    if set(p.target) != set(TARGETS) or set(p.method) != set(METHODS):
        raise ValueError("Expected all three targets and four LODO methods.")
    if "test_day" not in p:
        p = p.rename(columns={"local_date": "test_day"})
    p["subject"] = subject_ids(p.subject)
    p["test_day"] = pd.to_datetime(p.test_day).dt.date
    p["meal_ts_utc"] = pd.to_datetime(p.meal_ts_utc, utc=True, format="mixed")
    local_day = p.meal_ts_utc.dt.tz_convert("Asia/Seoul").dt.date
    if local_day.isna().any() or not p.test_day.eq(local_day).all():
        raise ValueError("Test day must match the meal date in Korea.")

    # Same-time meals occur in the same source order under each method.
    event = ["subject", "test_day", "meal_ts_utc"]
    p["occ"] = p.groupby(["target", "method", *event]).cumcount()
    keys = ["target", *event, "occ"]
    truth = p.pivot(index=keys, columns="method", values="y_true").astype(float)
    matched = np.allclose(truth, truth[[CROSS]], atol=1e-7, rtol=1e-7)
    if not np.isfinite(truth).all().all() or not matched:
        raise ValueError("Missing meals or inconsistent outcomes across methods.")
    x = p.pivot(index=keys, columns="method", values="y_pred").astype(float)
    if not np.isfinite(x[[CROSS, UNION, ADAPTIVE]]).all().all():
        raise ValueError("Missing or invalid required predictions.")
    x[PERSONAL] = x[PERSONAL].where(np.isfinite(x[PERSONAL]))
    x["y_true"] = truth[CROSS]
    if "alpha_personal" in p and p.alpha_personal.notna().any():
        alpha = p[p.method == ADAPTIVE].set_index(keys).alpha_personal.astype(float).reindex(x.index)
        blend = alpha * x[PERSONAL].fillna(x[UNION]) + (1 - alpha) * x[UNION]
        if not alpha.between(0, 0.85).all() or not np.allclose(blend, x[ADAPTIVE], atol=2e-6, rtol=2e-6):
            raise ValueError("Adaptive predictions disagree with the saved weights.")

    x = x.reset_index()
    if not x.groupby([*event, "occ"]).size().eq(len(TARGETS)).all():
        raise ValueError("Targets must refer to the same meals.")
    # LODO uses all other days for this participant, including later days.
    total = x.groupby(["target", "subject"]).y_true.transform("size")
    held = x.groupby(["target", "subject", "test_day"]).y_true.transform("size")
    eligible = (total - held >= 5) & x[PERSONAL].notna()
    x[FIXED] = np.where(eligible, 0.30 * x[PERSONAL] + 0.70 * x[UNION], x[UNION])
    return x


def read_cohort(path):
    if path.suffix.lower() == ".csv":
        return read_csv(path)
    with pd.ExcelFile(path) as book:
        sheet = "Sheet2" if "Sheet2" in book.sheet_names else 0
        head = book.parse(sheet, header=None, nrows=4)
        if len(head) < 4 or "대상자" not in head.iloc[3].values:
            return book.parse(sheet)
        # Original cohort workbook stores test names and units on separate rows.
        cols = [list(head.iloc[3]).index("대상자"), list(head.iloc[2]).index("Hemoglobin A1c"),
                list(head.iloc[2]).index("Glucose, Fasting")]
        unit = unicodedata.normalize("NFKC", str(head.iloc[3, cols[2]])).lower().replace(" ", "")
        if str(head.iloc[3, cols[1]]).strip() != "%" or unit != "mg/dl":
            raise ValueError("Expected HbA1c in % and fasting glucose in mg/dL.")
        d = book.parse(sheet, header=None, skiprows=4).iloc[:, cols]
        d.columns = ["subject", "a1c", "fpg"]
        return d[~d.subject.astype(str).str.strip().str.lower().isin(["average", "std", "mean", "sd"])]


def glycemic_groups(path, subjects):
    raw = read_cohort(path)
    aliases = {
        "subject": {"subject", "subjectid", "participantid", "id", "대상자", "대상자번호"},
        "a1c": {"hba1cpercent", "hba1c", "hemoglobina1c", "a1c", "당화혈색소"},
        "fpg": {"fpgmgdl", "fpg", "fbs", "fbsmgdl", "fastingglucosemgdl", "fastingglucose",
                "glucosefasting", "fastingplasmaglucosemgdl", "공복혈당", "공복혈당mgdl"},
    }
    lookup = {alias: key for key, names in aliases.items() for alias in names}
    raw.columns = [re.sub(r"[\s_.,/()%-]+", "", str(c).lower()) for c in raw.columns]
    d = raw.loc[:, raw.columns.isin(lookup)].rename(columns=lookup)
    if "subject" not in d or len(d.columns) < 2 or not d.columns.is_unique:
        raise ValueError("Provide one subject ID column and unambiguous HbA1c and/or FPG columns.")
    d = d.reindex(columns=list(aliases)).dropna(how="all")
    d.index = subject_ids(d.subject)
    if d.empty or not d.index.is_unique or not d.index.isin(subjects).all():
        raise ValueError("Cohort IDs must be unique and match the predictions.")
    a1c = pd.to_numeric(d.a1c.astype("string").str.strip().str.rstrip("%")).astype(float)
    fpg = pd.to_numeric(d.fpg).astype(float)
    observed_fpg = fpg.dropna()
    if not a1c.dropna().between(1, 30).all() or not (observed_fpg.ge(20) & np.isfinite(observed_fpg)).all():
        raise ValueError("Check units for HbA1c (%) and FPG (mg/dL).")
    # Higher available range for descriptive subgroup analysis only.
    a = np.where(a1c.isna(), -1, np.digitize(a1c, [5.7, 6.5]))
    b = np.where(fpg.isna(), -1, np.digitize(fpg, [100, 126]))
    labels = np.array(["Normal range", "Prediabetes range", "Diabetes range", "Unclassified"])
    return pd.Series(labels[np.maximum(a, b)], index=d.index)


def scores(data, methods):
    """Use only common meals for a comparison. R² is computed within each person."""
    g = data.dropna(subset=methods)
    err = g[methods].sub(g.y_true, axis=0)
    by = g.groupby("subject").y_true
    ss = (g.y_true - by.transform("mean")).pow(2).groupby(g.subject).sum()
    ss = ss.where(ss >= 1e-24 * by.size())
    r2 = 1 - err.pow(2).groupby(g.subject).sum().div(ss, axis=0)
    return err, r2


def evaluate(x):
    performance, contrasts, tests = [], [], []
    groups = [("Overall", x)]
    if x.group.ne("Unclassified").any():
        groups.extend(x.groupby("group"))
    for group, subset in groups:
        for target, unit in TARGETS.items():
            g = subset[subset.target == target]
            info = dict(group=group, target=target, unit=unit,
                        n_subjects=g.subject.nunique(), n_events=len(g))
            # Compare Personal-only on meals with an available personal prediction.
            full = scores(g, [CROSS, UNION, ADAPTIVE, FIXED])
            personal = scores(g, [PERSONAL, UNION, ADAPTIVE])
            for method in METHODS + [FIXED]:
                err, r2 = personal if method == PERSONAL else full
                valid = r2[method].dropna()
                performance.append(dict(
                    **info, method=method, n_pred=len(err), n_R2_valid=len(valid),
                    pooled_MAE=err[method].abs().mean(), pooled_RMSE=np.sqrt(err[method].pow(2).mean()),
                    median_R2=valid.median(), n_R2_negative=(valid < 0).sum(),
                ))

            err, r2 = full
            for a, b in DESCRIPTIVE:
                delta = (r2[a] - r2[b]).dropna()
                contrasts.append(dict(
                    **info, method_A=a, method_B=b, paired_events=len(err),
                    pooled_MAE_A_minus_B=(err[a].abs() - err[b].abs()).mean(),
                    median_dR2=delta.median(), n_R2_pairs=len(delta), n_improved=(delta > 0).sum(),
                ))

            if group != "Overall":
                continue
            for a, b in PRIMARY:
                err, r2 = personal if b == PERSONAL else full
                delta = (r2[a] - r2[b]).dropna()
                p = np.nan
                if len(delta) >= 3:
                    p = 1.0 if np.allclose(delta, 0) else wilcoxon(delta, alternative="two-sided").pvalue
                tests.append(dict(target=target, method_a=a, method_b=b, n_subjects=len(delta),
                                  n_meals=len(err), median_delta_R2=delta.median(), p_nominal=p))

    # Holm adjustment across the 15 primary comparisons, excluding undefined p-values.
    tests = pd.DataFrame(tests)
    p = tests.p_nominal.dropna().sort_values()
    tests["p_holm"] = (p * np.arange(len(p), 0, -1)).cummax().clip(upper=1)
    return {"performance": pd.DataFrame(performance), "contrasts": pd.DataFrame(contrasts), "primary_15": tests}


def run(base_dir=BASE, clinical=CLINICAL):
    base = Path(base_dir).expanduser()
    if IN_COLAB and base.is_relative_to("/content/drive") and not Path("/content/drive/MyDrive").exists():
        from google.colab import drive
        drive.mount("/content/drive")
    results = base / "_results_adaptive_lodo"
    if not (results / "lodo_predictions_all.csv").is_file():
        results = base
    x = load_predictions(results / "lodo_predictions_all.csv")
    if clinical is None:
        names = ["Glucose_Cohort.xlsx", "participant_characteristics.csv", "participant_characteristics.xlsx"]
        dirs = [results.parent, results]
        if IN_COLAB:
            dirs.append(Path("/content"))
        clinical = next((p / n for n in names for p in dirs if (p / n).is_file()), None)
    x["group"] = "Unclassified"
    if clinical is not None:
        groups = glycemic_groups(Path(clinical), x.subject.unique())
        x["group"] = x.subject.map(groups).fillna("Unclassified")
    tables = evaluate(x)
    out = results / "core_results"
    out.mkdir(exist_ok=True)
    for name, table in tables.items():
        table.to_csv(out / f"{name}.csv", index=False, encoding="utf-8-sig")
    return out


if __name__ == "__main__":
    print("Results saved to", run())
