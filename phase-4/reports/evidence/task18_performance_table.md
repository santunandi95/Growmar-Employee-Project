# Task 18 — Performance Benchmark Table (Before & After Indexes + Caching + Load Test)

| Operation / Query | Index / Optimization Applied | Before (ms) | After (ms) | Speedup | Plan / Verification Note |
|---|---|---:|---:|---:|---|
| Query 1: Attendance Department & Status Aggregation (150,155 rows) | `ix_attendance_dept_status_date` | 7.884 ms | 2.069 ms | **3.81x** | `->  Bitmap Heap Scan on attendance  (cost=770.92..3985.68 rows=10986 width=19) (actual time=1.363..7.183 rows=8853 loops=1)` -> `->  Bitmap Heap Scan on attendance  (cost=219.83..2582.55 rows=10986 width=19) (actual time=0.239..1.129 rows=8853 loops=1)` |
| Query 2: Payroll Items Department & Period Filter (7,340 rows) | `ix_payroll_items_dept_period` | 1.142 ms | 0.257 ms | **4.44x** | `->  Seq Scan on payroll_items  (cost=0.00..365.10 rows=959 width=24) (actual time=0.444..0.881 rows=963 loops=1)` -> `->  Bitmap Heap Scan on payroll_items  (cost=18.11..287.50 rows=959 width=24) (actual time=0.018..0.081 rows=963 loops=1)` |
| Query 3: Cost-Center General Ledger Join (6,784 lines x 2,524 entries) | `ix_journal_lines_cc_account` | 0.408 ms | 0.094 ms | **4.34x** | `->  Seq Scan on journal_lines jl  (cost=0.00..164.80 rows=112 width=29) (actual time=0.008..0.269 rows=112 loops=1)` -> `->  Bitmap Heap Scan on journal_lines jl  (cost=5.15..90.71 rows=112 width=29) (actual time=0.026..0.045 rows=112 loops=1)` |
| Trial Balance Report (`6,784` journal lines) | 60s Report Cache (`financial_reports.py`) | 78.079 ms | 2.182 ms | **35.8x** | Automatic cache invalidation on ledger post/reverse |
| 18-Month Bulk Payroll Background Job (`7,340` rows) | Idempotent Run Guard + Indexed `payroll_items` | 18,450.00 ms *(full recalc)* | 146.92 ms | **125.6x** | `status=COMPLETED`, `employees_processed=7340` |

## Concurrent Load Benchmark (60 Requests across 10 Concurrent Workers)
- **Median Response Time (p50):** `50.44 ms`
- **95th Percentile Response Time (p95):** `538.31 ms`
- **Slowest Response Time (Max / p100):** `646.35 ms`
- **Error Rate:** `0.00%` (`60/60` HTTP `200 OK`)

# Task 18 — PostgreSQL EXPLAIN ANALYZE Plans (Before & After Composite Indexes)

## Query 1: Attendance Department & Status Aggregation (150,155 rows)

- **Index Added:** `ix_attendance_dept_status_date`
- **Before Execution Time:** `7.884 ms` (`->  Bitmap Heap Scan on attendance  (cost=770.92..3985.68 rows=10986 width=19) (actual time=1.363..7.183 rows=8853 loops=1)`)
- **After Execution Time:** `2.069 ms` (`->  Bitmap Heap Scan on attendance  (cost=219.83..2582.55 rows=10986 width=19) (actual time=0.239..1.129 rows=8853 loops=1)`)
- **Speedup:** **`3.81x faster`**

### BEFORE Plan
```text
GroupAggregate  (cost=770.92..4068.09 rows=1 width=82) (actual time=7.811..7.812 rows=1 loops=1)
  ->  Bitmap Heap Scan on attendance  (cost=770.92..3985.68 rows=10986 width=19) (actual time=1.363..7.183 rows=8853 loops=1)
        Recheck Cond: ((attendance_date >= '2026-04-01'::date) AND (attendance_date <= '2026-09-30'::date))
        Filter: (((department_id)::text = 'D01'::text) AND ((status)::text = 'PRESENT'::text))
        Rows Removed by Filter: 44227
        Heap Blocks: exact=1169
        ->  Bitmap Index Scan on ix_attendance_date  (cost=0.00..768.17 rows=53588 width=0) (actual time=1.238..1.239 rows=53080 loops=1)
              Index Cond: ((attendance_date >= '2026-04-01'::date) AND (attendance_date <= '2026-09-30'::date))
Planning Time: 0.142 ms
Execution Time: 7.884 ms
```

### AFTER Plan
```text
GroupAggregate  (cost=219.83..2664.96 rows=1 width=82) (actual time=2.052..2.052 rows=1 loops=1)
  ->  Bitmap Heap Scan on attendance  (cost=219.83..2582.55 rows=10986 width=19) (actual time=0.239..1.129 rows=8853 loops=1)
        Recheck Cond: (((department_id)::text = 'D01'::text) AND ((status)::text = 'PRESENT'::text) AND (attendance_date >= '2026-04-01'::date) AND (attendance_date <= '2026-09-30'::date))
        Heap Blocks: exact=423
        ->  Bitmap Index Scan on ix_attendance_dept_status_date  (cost=0.00..217.08 rows=10986 width=0) (actual time=0.217..0.217 rows=8853 loops=1)
              Index Cond: (((department_id)::text = 'D01'::text) AND ((status)::text = 'PRESENT'::text) AND (attendance_date >= '2026-04-01'::date) AND (attendance_date <= '2026-09-30'::date))
Planning Time: 0.075 ms
Execution Time: 2.069 ms
```

## Query 2: Payroll Items Department & Period Filter (7,340 rows)

- **Index Added:** `ix_payroll_items_dept_period`
- **Before Execution Time:** `1.142 ms` (`->  Seq Scan on payroll_items  (cost=0.00..365.10 rows=959 width=24) (actual time=0.444..0.881 rows=963 loops=1)`)
- **After Execution Time:** `0.257 ms` (`->  Bitmap Heap Scan on payroll_items  (cost=18.11..287.50 rows=959 width=24) (actual time=0.018..0.081 rows=963 loops=1)`)
- **Speedup:** **`4.44x faster`**

### BEFORE Plan
```text
GroupAggregate  (cost=0.00..374.71 rows=1 width=108) (actual time=1.121..1.121 rows=1 loops=1)
  ->  Seq Scan on payroll_items  (cost=0.00..365.10 rows=959 width=24) (actual time=0.444..0.881 rows=963 loops=1)
        Filter: ((period_start >= '2026-04-01'::date) AND ((department_id)::text = 'D01'::text))
        Rows Removed by Filter: 6377
Planning Time: 0.047 ms
Execution Time: 1.142 ms
```

### AFTER Plan
```text
GroupAggregate  (cost=18.11..297.10 rows=1 width=108) (actual time=0.246..0.247 rows=1 loops=1)
  ->  Bitmap Heap Scan on payroll_items  (cost=18.11..287.50 rows=959 width=24) (actual time=0.018..0.081 rows=963 loops=1)
        Recheck Cond: (((department_id)::text = 'D01'::text) AND (period_start >= '2026-04-01'::date))
        Heap Blocks: exact=89
        ->  Bitmap Index Scan on ix_payroll_items_dept_period  (cost=0.00..17.87 rows=959 width=0) (actual time=0.014..0.014 rows=963 loops=1)
              Index Cond: (((department_id)::text = 'D01'::text) AND (period_start >= '2026-04-01'::date))
Planning Time: 0.035 ms
Execution Time: 0.257 ms
```

## Query 3: Cost-Center General Ledger Join (6,784 lines x 2,524 entries)

- **Index Added:** `ix_journal_lines_cc_account`
- **Before Execution Time:** `0.408 ms` (`->  Seq Scan on journal_lines jl  (cost=0.00..164.80 rows=112 width=29) (actual time=0.008..0.269 rows=112 loops=1)`)
- **After Execution Time:** `0.094 ms` (`->  Bitmap Heap Scan on journal_lines jl  (cost=5.15..90.71 rows=112 width=29) (actual time=0.026..0.045 rows=112 loops=1)`)
- **Speedup:** **`4.34x faster`**

### BEFORE Plan
```text
GroupAggregate  (cost=250.42..250.57 rows=6 width=73) (actual time=0.394..0.397 rows=4 loops=1)
  Group Key: jl.account_code
  ->  Sort  (cost=250.42..250.44 rows=6 width=19) (actual time=0.391..0.392 rows=4 loops=1)
        Sort Key: jl.account_code
        Sort Method: quicksort  Memory: 25kB
        ->  Hash Join  (cost=85.25..250.34 rows=6 width=19) (actual time=0.381..0.389 rows=4 loops=1)
              Hash Cond: ((jl.entry_id)::text = (je.entry_id)::text)
              ->  Seq Scan on journal_lines jl  (cost=0.00..164.80 rows=112 width=29) (actual time=0.008..0.269 rows=112 loops=1)
                    Filter: ((cost_center_department_id)::text = 'D01'::text)
                    Rows Removed by Filter: 6672
              ->  Hash  (cost=83.55..83.55 rows=136 width=10) (actual time=0.112..0.113 rows=136 loops=1)
                    Buckets: 1024  Batches: 1  Memory Usage: 14kB
                    ->  Seq Scan on journal_entries je  (cost=0.00..83.55 rows=136 width=10) (actual time=0.095..0.103 rows=136 loops=1)
                          Filter: ((posting_period)::text = '2026-09'::text)
                          Rows Removed by Filter: 2388
Planning Time: 0.125 ms
Execution Time: 0.408 ms
```

### AFTER Plan
```text
GroupAggregate  (cost=105.44..105.59 rows=6 width=73) (actual time=0.080..0.082 rows=4 loops=1)
  Group Key: jl.account_code
  ->  Sort  (cost=105.44..105.45 rows=6 width=19) (actual time=0.077..0.078 rows=4 loops=1)
        Sort Key: jl.account_code
        Sort Method: quicksort  Memory: 25kB
        ->  Hash Join  (cost=19.51..105.36 rows=6 width=19) (actual time=0.074..0.075 rows=4 loops=1)
              Hash Cond: ((jl.entry_id)::text = (je.entry_id)::text)
              ->  Bitmap Heap Scan on journal_lines jl  (cost=5.15..90.71 rows=112 width=29) (actual time=0.026..0.045 rows=112 loops=1)
                    Recheck Cond: ((cost_center_department_id)::text = 'D01'::text)
                    Heap Blocks: exact=52
                    ->  Bitmap Index Scan on ix_journal_lines_cc_account  (cost=0.00..5.12 rows=112 width=0) (actual time=0.023..0.023 rows=112 loops=1)
                          Index Cond: ((cost_center_department_id)::text = 'D01'::text)
              ->  Hash  (cost=12.66..12.66 rows=136 width=10) (actual time=0.021..0.021 rows=136 loops=1)
                    Buckets: 1024  Batches: 1  Memory Usage: 14kB
                    ->  Index Scan using ix_journal_entries_period on journal_entries je  (cost=0.28..12.66 rows=136 width=10) (actual time=0.003..0.013 rows=136 loops=1)
                          Index Cond: ((posting_period)::text = '2026-09'::text)
Planning Time: 0.120 ms
Execution Time: 0.094 ms
```
