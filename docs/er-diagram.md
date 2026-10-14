# Entity-relationship diagram (Task 2)

```mermaid
erDiagram
    departments ||--o{ roles : "has"
    departments ||--o{ employees : "employs"
    roles ||--o{ employees : "current role"
    employees ||--o{ employees : "manager_id (self-link)"
    employees ||--o{ employee_assignments : "history"
    employees ||--o| users : "login"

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
