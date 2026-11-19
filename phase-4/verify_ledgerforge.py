"""Entrypoint for verify_ledgerforge.py as referenced in the task brief.

Usage:
  python verify_ledgerforge.py --help
  python verify_ledgerforge.py
  python verify_ledgerforge.py payroll reports/evidence/payroll_check.csv
  python verify_ledgerforge.py checks --data exports/
  python verify_ledgerforge.py summary --data exports/
  python verify_ledgerforge.py trial-balance exports/trial_balance.csv --data exports/
"""
from scripts.verify_data import main

if __name__ == "__main__":
    main()
