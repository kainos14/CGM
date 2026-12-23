# Personalized Estimation of Postprandial Glucose Responses Using Real-World Meal Logs and Continuous Glucose Monitoring Data

Myung-Kyu Yi, Sungjun Hong, Dokyoon Kim, Jongshill Lee, Jeyeon Lee, and In Young Kim

**What do personal meal records add to a population model?**

We analyzed **1,155 meals from 22 participants** by pairing meal logs with continuous glucose monitoring (CGM) readings. Adding each participant’s other meals to the training data reduced mean absolute error for peak glucose, glucose rise, and incremental area under the curve (iAUC). For iAUC, 19 of 22 participants had higher R².

> **Code availability** — We plan to release the analysis code in this repository.

## Study design

![A glucose trace illustrates peak, rise and positive iAUC. One day is held out. Cross-only uses the other 21 participants, personal-only uses the remaining days of the same participant, and cross+union uses both pools. The blends combine cross+union and personal-only estimates.](assets/meal-cgm-workflow.png)

*The glucose trace and five-day example are schematic. We held out all eligible meals from one participant on the same day.*

<details>
<summary>View Figure 1 from the manuscript</summary>

![Original workflow from meal logging and CGM pairing through feature extraction, model fitting and leave-one-day-out evaluation.](assets/overview.png)

In the blend equation shown in Figure 1, the term labeled “cross” refers to the **cross+union** estimate. Both blends combine the joint and personal-only estimates.

</details>

### From meal logs to glucose responses

Cleaning and combining 2,224 log entries yielded 1,472 meals. Of these, 1,155 had at least two CGM readings before the meal and four in the response window.

The baseline was the mean glucose level in the 30 minutes before the meal. We measured the response from meal time until the next logged meal, limiting the window to **30–120 minutes**. For the last recorded meal, we used 120 minutes. We excluded the next meal time and window duration from the predictors.

| Outcome | Definition | Unit |
|---|---|---|
| Peak glucose | Highest observed glucose in the response window | mg/dL |
| Glucose rise | Peak glucose minus the premeal baseline | mg/dL |
| iAUC | Trapezoidal area above baseline between consecutive CGM readings | mg·min/dL |

### Training and validation

We fitted a separate XGBoost regressor for each outcome and training set. The 13 predictors covered meal composition, premeal glucose level and slope, meal timing, and participant-specific calibration.

We used **leave-one-day-out validation** across 282 participant-days. We excluded the test day’s meals from training, calibration, and weight selection. A participant’s training records could come from days **before or after** the test day. This design evaluates retrospective estimation. Prospective forecasting and clinical use remain untested.

## Results

### What did personal records add?

**Cross-only** used records from the other 21 participants. **Cross+union** added the target participant’s records from all other days. We pooled mean absolute error (MAE) across 1,155 meals and calculated ΔR² within each participant before taking the median.

| Outcome | Cross-only MAE | Cross+union MAE | Median ΔR² | Higher R² | Holm-adjusted *p* |
|---|---:|---:|---:|---:|---:|
| Peak glucose (mg/dL) | 30.00 | 26.95 | +0.1085 | 16/22 | 0.0835 |
| Glucose rise (mg/dL) | 29.83 | 26.88 | +0.0855 | 16/22 | 0.1794 |
| iAUC (mg·min/dL) | 1,954.3 | 1,820.8 | **+0.1035** | **19/22** | **0.0184** |

For this comparison, **only iAUC remained statistically significant** after Holm correction across the 15 primary paired Wilcoxon signed-rank tests.

Joint training also reduced MAE for all three outcomes when we restricted both training and evaluation to the 869 meals with a 120-minute window. On the 286 shorter windows, the original joint model had higher iAUC MAE than cross-only (1,754.71 vs. 1,572.42 mg·min/dL).

### Did adaptive weighting help?

The **fixed blend** combined 70% cross+union with 30% personal-only. The **adaptive blend** weighted the same estimates using inner-validation errors and the number of personal training meals. The weight varied by participant, test day, and outcome.

| Strategy | Peak MAE (mg/dL) | Rise MAE (mg/dL) | iAUC MAE (mg·min/dL) |
|---|---:|---:|---:|
| Personal-only | 28.77 | 28.43 | 1,869.1 |
| Cross+union | 26.95 | 26.88 | 1,820.8 |
| Fixed blend | 26.22 | 26.10 | 1,744.5 |
| Adaptive blend | 26.23 | 26.08 | 1,743.2 |

Both blends reduced pooled MAE relative to joint training alone. Direct comparisons of participant-level R² found **no significant advantage for adaptive weighting** over the fixed weight. The study did not test equivalence.

## Data access and ethics

The study included 13 participants in the prediabetes range and 9 in the diabetes range based on HbA1c and fasting glucose. These categories describe laboratory values and do not establish clinical diagnoses.

This repository contains no participant-level data. The corresponding author, [In Young Kim](mailto:iykim@hanyang.ac.kr), may provide de-identified data upon reasonable request.

The Samsung Medical Center Institutional Review Board approved the study (SMC 2025-03-129). All participants provided informed consent before the study began.

## Citation

```bibtex
@unpublished{yiPersonalMealCGM,
  author = {Yi, Myung-Kyu and Hong, Sungjun and Kim, Dokyoon and
            Lee, Jongshill and Lee, Jeyeon and Kim, In Young},
  title  = {Value of Personal Meal--{CGM} Records for Retrospective Estimation
            of Postprandial Glucose Responses},
  note   = {Manuscript}
}
```
