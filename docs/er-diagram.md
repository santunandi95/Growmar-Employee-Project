# Entity-relationship diagram (Task 2)

```mermaid
erDiagram
    departments ||--o{ roles : "has"
    departments ||--o{ employees : "employs"
    roles ||--o{ employees : "current role"
    employees ||--o{ employees : "manager_id (self-link)"
    employees ||--o{ employee_assignments : "history"
    employees ||--o| users : "login"
    employees ||--o{ salary_revisions : "pay changes"
    salary_revisions ||--o{ salary_structures : "opens rows"
    salary_components ||--o{ salary_structures : "type of pay"

    salary_components {
        string component_id PK
        string component_name
        string component_type
    }
    salary_revisions {
        string revision_id PK
        string employee_id FK
        date effective_from
        string revision_reason
        numeric previous_annual_fixed "empty for joining"
        numeric new_annual_fixed
        numeric pct_change "empty for joining"
    }
    salary_structures {
        string structure_id PK
        string employee_id FK
        string component_id FK
        numeric monthly_amount
        date effective_from
        date effective_to "empty = current"
        string revision_id FK
    }

    departments {
        string department_id PK
        string department_name UK
        string cost_center
        text description
        bool is_active
    }
    roles {
        string role_id PK
        string department_id FK
        string role_title
        int level
        numeric band_min_annual
        string overtime_eligible
    }
    employees {
        string employee_id PK
        string work_email UK
        string full_name "indexed"
        date hire_date
        date exit_date "CHECK >= hire_date"
        string employment_status "indexed"
        string department_id FK "indexed"
        string role_id FK "indexed"
        string manager_id FK "indexed"
        bool is_active
        timestamptz created_at
        timestamptz updated_at
    }
    employee_assignments {
        string assignment_id PK
        string employee_id FK
        date effective_from
        date effective_to
        string department_id FK
        string role_id FK
        string manager_id FK
    }
    users {
        string user_id PK
        string employee_id FK
        string username UK
        string role "ADMIN HR EMPLOYEE"
        string password_hash "bcrypt"
    }
```

## Design decision: one role or many?
**One current role per person** (`employees.role_id`); changes over time live in `employee_assignments`. Payroll, overtime eligibility and reporting all need an unambiguous "role at month end", and the assignment table already gives full history, so a many-to-many `employee_roles` table would add complexity without benefit.

Every table also has `created_at`, `updated_at` and `is_active` (soft delete).

## Which columns can be empty, and why (3 lines)
- `employees.manager_id` is empty for the CEO (nobody above), `exit_date` and `resignation_date` are empty while a person is still employed.
- `salary_structures.effective_to` is empty for the current pay period (no end yet); `previous_annual_fixed`, `pct_change` and `approved_by` are empty on joining pay (there was no earlier pay or approval).
- Everything that identifies a person or a pay amount (`employee_id`, `work_email`, `hire_date`, `monthly_amount`, dates a period starts) is NOT NULL, so bad rows are rejected by the database.

## Why `manager_id` points to `employees`
A manager is just another employee. A self-link gives unlimited levels (CEO -> VP -> manager -> staff) with one table, and "team" is simply `WHERE manager_id = X`.

## Idea: who was in department D05 on 30 June 2025?
Use `employee_assignments`: pick rows where `effective_from <= 2025-06-30` and (`effective_to` is empty or `effective_to >= 2025-06-30`) and `department_id = 'D05'`. The `employees.department_id` column only shows the *current* department, so history must come from assignments.

## Pay on a date
`salary_structures` rows are valid from `effective_from` to `effective_to` inclusive. A revision closes the old rows on the day before the new start (raise on 1 Jan: 31 Dec still old pay, 1 Jan new pay) and opens new rows. Nothing is overwritten, so any past month can be recreated.
