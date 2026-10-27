# Payroll Mismatch Log

- Total rows tested: 7,340
- Exactly matched rows: 7,339 (99.99%)
- Target: >= 99.00%
- Execution time: 20.9s

## Status: 99.99% Match

| Run ID | Employee ID | Field | Expected | Calculated | Diff |
|---|---|---|---|---|---|
| PR-2026-08 | EMP-0126 | lop_days | 0.50 | 0.00 | 0.50 |
| PR-2026-08 | EMP-0126 | payable_days | 30.50 | 31.00 | 0.50 |
| PR-2026-08 | EMP-0126 | basic | 27590.69 | 28043.00 | 452.31 |
| PR-2026-08 | EMP-0126 | hra | 13795.84 | 14022.00 | 226.16 |
| PR-2026-08 | EMP-0126 | conveyance | 1574.19 | 1600.00 | 25.81 |
| PR-2026-08 | EMP-0126 | medical | 1229.84 | 1250.00 | 20.16 |
| PR-2026-08 | EMP-0126 | special_allowance | 24785.68 | 25192.00 | 406.32 |
| PR-2026-08 | EMP-0126 | earned_fixed_pay | 68976.24 | 70107.00 | 1130.76 |
| PR-2026-08 | EMP-0126 | gross_pay | 68976.24 | 70107.00 | 1130.76 |
| PR-2026-08 | EMP-0126 | net_pay | 66976.24 | 68107.00 | 1130.76 |
| PR-2026-08 | EMP-0126 | employer_cost | 70776.24 | 71907.00 | 1130.76 |
