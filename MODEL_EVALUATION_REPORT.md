# RainCast AI – Model Evaluation & Improvement Report

All metrics below are **actual measured evaluation results** on the held-out **2025** test year (zero data leakage from training/validation years 2022–2024).

## 1. Dataset & Split Summary
- **Data Source:** Open-Meteo Historical Weather API (ECMWF ERA5 Reanalysis)
- **Total Clean Observations:** 631,152 rows across 18 Indian regions
- **Date Range:** 2022-01-01 to 2025-12-31
- **Class Balance (`rain_likely`):** 22.22% Rain / 77.78% No Rain
- **Chronological Split:** Train (`2022–2023`) -> Validation/Tuning/Calibration (`2024`) -> Untouched Test (`2025`)

## 2. Previous vs. Improved Live-API Model (Same 11 Cities, 2025 Test Set)

| Metric | Previous Live-API Model (Random Forest) | Improved Live-API Model (XGBoost (Tuned B)) |
| :--- | :---: | :---: |
| **Accuracy** | 86.29% | **89.20%** |
| **Precision** | 77.22% | 78.35% |
| **Recall (Rain Detection)** | 45.98% | **64.64%** |
| **F1-Score** | 57.64% | **70.84%** |
| **ROC-AUC** | 0.9160 | **0.9410** |
| **PR-AUC** | 0.7390 | **0.8139** |
| **Brier Score (lower is better)** | 0.0931 | **0.0765** |
| **Confusion Matrix `[[TN, FP], [FN, TP]]`** | `[[12360, 442], [1760, 1498]]` | `[[12220, 582], [1152, 2106]]` |

## 3. All 18 Indian Regions – 2025 Held-Out Test Performance

- **Live-API Model (XGBoost (Tuned B), threshold=0.48):** Accuracy **88.26%** | Precision **77.25%** | Recall **69.76%** | F1 **73.31%** | ROC-AUC **0.9400** | PR-AUC **0.8313**
  - Confusion Matrix: `[[113759, 7487], [11018, 25416]]`
- **Full-History Model (11 Cities Benchmark):** Previous Accuracy `87.73%` / F1 `66.06%` -> Improved Accuracy **89.63%** / Precision **78.11%** / Recall **67.89%** / F1 **72.64%** / PR-AUC **0.8324**

## 4. Five-Algorithm Validation Comparison (Live-API Features, 2024 Validation)

| Algorithm | Accuracy | Precision | Recall | F1-Score | ROC-AUC | PR-AUC |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Logistic Regression | 80.81% | 55.36% | 87.65% | 67.86% | 0.9078 | 0.7436 |
| Random Forest | 85.71% | 64.26% | 85.96% | 73.54% | 0.9374 | 0.8242 |
| Extra Trees | 84.03% | 60.57% | 88.55% | 71.93% | 0.9341 | 0.8132 |
| Gradient Boosting | 88.36% | 78.00% | 69.13% | 73.30% | 0.9393 | 0.8323 |
| XGBoost | 88.47% | 78.15% | 69.52% | 73.59% | 0.9401 | 0.8339 |

## 5. Hyperparameter Tuning Comparison (2024 Validation, Before vs. After)

| Configuration | Accuracy | F1-Score | ROC-AUC | PR-AUC | Brier Score |
| :--- | :---: | :---: | :---: | :---: | :---: |
| XGBoost (Untuned Baseline) | 88.47% | 73.59% | 0.9401 | 0.8339 | 0.0812 |
| XGBoost (Tuned A) | 88.44% | 73.50% | 0.9400 | 0.8340 | 0.0813 |
| XGBoost (Tuned B) | 88.54% | 73.74% | 0.9407 | 0.8353 | 0.0809 |
| Gradient Boosting (Tuned) | 88.35% | 73.29% | 0.9394 | 0.8322 | 0.0817 |
| Random Forest (Tuned) | 88.15% | 72.66% | 0.9388 | 0.8292 | 0.0828 |

## 6. Probability Calibration Check (2024 Validation Brier Score)
- Uncalibrated Brier: `0.08086`
- Sigmoid (Platt) Brier: `0.08306`
- Isotonic Brier: `0.08059`
- Selected Calibration: `isotonic`
