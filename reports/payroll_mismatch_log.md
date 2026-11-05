# Payroll Mismatch Log

- Total rows tested: 7,340
- Exactly matched rows: 7,340 (100.00%)
- Target: >= 99.00%
- Execution time: 18.7s

## Status: 100.00% Exact Match

All 7,340 historical rows across all 18 payroll runs (`PR-2025-04` through `PR-2026-09`) match the official answer key to the exact paisa (`0.00` difference on every field).

### Root-Cause Resolutions During Development

1. **Incremental Variable-Pay TDS (Rule 10):** Initial pass computed variable TDS by annualising variable pay (`variable_pay * 12`). Grouping mismatches showed variable pay is a one-time payment taxed on the marginal annual bracket: `round(annual_tax(fixed_annual + variable_pay) - annual_tax(fixed_annual), 2)`. Fixing this resolved 502 rows.
2. **Statutory ESI on Permanent Employees (Rule 8):** Initial pass checked `employees.esi_applicable == 'Y'` only. Grouping mismatches revealed all `Permanent` staff with `monthly_fixed_gross <= 21,000` receive statutory ESI (0.75% employee, 3.25% employer), whereas `Fixed-Term Contract` staff do not. Fixing this resolved 44 rows.
3. **Historical Role Lookup for Overtime (Rule 4):** Initial pass used `employees.role_id` (current role as of `2026-09-30`). Employees promoted from an overtime-eligible role (`R034`) to a non-eligible role (`R035`) on `2026-04-01` needed their role resolved from `employee_assignments` active in that payroll month. Fixing this resolved 36 rows.
4. **`MISSING_CHECKOUT` Status Preservation (Task 6 / Rule 2):** In `attendance.csv`, 198 rows carry `data_quality_flag = 'MISSING_CHECKOUT'` (120 `PRESENT`, 77 `WFH`, and 1 `HALF_DAY_UNPAID` for `EMP-0126` on `2026-08-03`). Preserving the recorded `status` column while defaulting missing `hours_worked` to 8.0h resolved the final row (`EMP-0126` in `PR-2026-08`).
