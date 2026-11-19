# Task 18 — Backup & Restore Proof (`ledgerforge` -> `ledgerforge_restore_verify`)

- **Backup Directory:** `backups/` (30 tables, `19,174,886` bytes)
- **Backup Duration:** `0.35s`
- **Restore Duration:** `3.3s`

| Table Name | Source DB (`ledgerforge`) | Restored DB (`ledgerforge_restore_verify`) | Diff | Status |
|---|---:|---:|---:|:---:|
| `departments` | 11 | 11 | 0 | **MATCH** |
| `roles` | 58 | 58 | 0 | **MATCH** |
| `employees` | 745 | 745 | 0 | **MATCH** |
| `users` | 745 | 745 | 0 | **MATCH** |
| `employee_assignments` | 1,606 | 1,606 | 0 | **MATCH** |
| `salary_components` | 14 | 14 | 0 | **MATCH** |
| `salary_revisions` | 2,459 | 2,459 | 0 | **MATCH** |
| `salary_structures` | 12,295 | 12,295 | 0 | **MATCH** |
| `holidays` | 19 | 19 | 0 | **MATCH** |
| `leave_types` | 6 | 6 | 0 | **MATCH** |
| `leave_requests` | 3,441 | 3,441 | 0 | **MATCH** |
| `leave_balances` | 441 | 441 | 0 | **MATCH** |
| `attendance` | 150,155 | 150,155 | 0 | **MATCH** |
| `payroll_runs` | 18 | 18 | 0 | **MATCH** |
| `chart_of_accounts` | 47 | 47 | 0 | **MATCH** |
| `journal_entries` | 2,524 | 2,524 | 0 | **MATCH** |
| `journal_lines` | 6,784 | 6,784 | 0 | **MATCH** |
| `clients` | 28 | 28 | 0 | **MATCH** |
| `invoices` | 743 | 743 | 0 | **MATCH** |
| `invoice_items` | 1,542 | 1,542 | 0 | **MATCH** |
| `invoice_payments` | 709 | 709 | 0 | **MATCH** |
| `vendors` | 30 | 30 | 0 | **MATCH** |
| `expenses` | 501 | 501 | 0 | **MATCH** |
| `tax_slabs` | 14 | 14 | 0 | **MATCH** |
| `tax_parameters` | 3 | 3 | 0 | **MATCH** |
| `statutory_rates` | 11 | 11 | 0 | **MATCH** |
| `payroll_adjustments` | 1,262 | 1,262 | 0 | **MATCH** |
| `payroll_items` | 7,340 | 7,340 | 0 | **MATCH** |
| `tax_rule_changes` | 0 | 0 | 0 | **MATCH** |
| `performance_reviews` | 1,740 | 1,740 | 0 | **MATCH** |
| **TOTAL (30 tables)** | **195,291** | **195,291** | **0** | **100% RESTORED** |
