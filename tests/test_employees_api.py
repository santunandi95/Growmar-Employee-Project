NEW = {
    "first_name": "Kiran", "last_name": "Das", "work_email": "kiran.das@znova-demo.example",
    "hire_date": "2026-09-01", "department_id": "D01", "role_id": "R001", "manager_id": "EMP-0001",
}
API = "/api/v1"


def test_list_paginated(client, org):
    r = client.get(f"{API}/employees?size=2")
    body = r.json()
    assert r.status_code == 200
    assert body["total"] == 3 and body["size"] == 2 and body["pages"] == 2 and len(body["items"]) == 2


def test_size_over_limit_rejected(client, org):
    r = client.get(f"{API}/employees?size=101")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_filter_search_and_sort_together(client, org):
    r = client.get(f"{API}/employees?department_id=D01&q=nair&sort=-full_name")
    assert [e["employee_id"] for e in r.json()["items"]] == ["EMP-0002"]
    r = client.get(f"{API}/employees?sort=-employee_id")
    assert r.json()["items"][0]["employee_id"] == "EMP-0003"
    assert client.get(f"{API}/employees?sort=bogus").status_code == 422


def test_filter_manager_and_dates(client, org):
    r = client.get(f"{API}/employees?manager_id=EMP-0001&hire_date_from=2022-01-01")
    assert [e["employee_id"] for e in r.json()["items"]] == ["EMP-0003"]


def test_create_employee(client, org):
    r = client.post(f"{API}/employees", json=NEW)
    assert r.status_code == 201
    body = r.json()
    assert body["employee_id"] == "EMP-0004" and body["full_name"] == "Kiran Das" and body["is_active"] is True


def test_create_duplicate_email_conflict(client, org):
    r = client.post(f"{API}/employees", json={**NEW, "work_email": "ASHA.rao@znova-demo.example"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"


def test_create_bad_input(client, org):
    for patch, field in [
        ({"work_email": "not-an-email"}, "work_email"),
        ({"first_name": "   "}, "first_name"),
        ({"hire_date": "2026-10-01"}, "hire_date"),
    ]:
        r = client.post(f"{API}/employees", json={**NEW, **patch})
        err = r.json()["error"]
        assert r.status_code == 422 and err["code"] == "VALIDATION_ERROR"
        assert any(d["field"] == field for d in err["details"])
        assert err["request_id"]


def test_create_unknown_references(client, org):
    for patch in ({"department_id": "D99"}, {"role_id": "R999"}, {"manager_id": "EMP-9999"}):
        assert client.post(f"{API}/employees", json={**NEW, **patch}).status_code == 422


def test_get_employee_and_404(client, org):
    assert client.get(f"{API}/employees/EMP-0002").json()["work_email"] == "ravi.nair@znova-demo.example"
    r = client.get(f"{API}/employees/EMP-9999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_patch_employee(client, org):
    r = client.patch(f"{API}/employees/EMP-0002", json={"first_name": "Ravindra", "work_mode": "Remote"})
    assert r.status_code == 200
    assert r.json()["full_name"] == "Ravindra Nair" and r.json()["work_mode"] == "Remote"


def test_patch_bad_input(client, org):
    assert client.patch(f"{API}/employees/EMP-0002", json={"work_email": "x"}).status_code == 422
    assert client.patch(f"{API}/employees/EMP-0002", json={"manager_id": "EMP-0002"}).status_code == 422
    assert client.patch(f"{API}/employees/EMP-0002", json={"exit_date": "2000-01-01"}).status_code == 422
    assert client.patch(f"{API}/employees/EMP-0002", json={"work_email": "asha.rao@znova-demo.example"}).status_code == 409
    assert client.patch(f"{API}/employees/EMP-9999", json={"work_mode": "x"}).status_code == 404


def test_delete_is_soft(client, org):
    assert client.delete(f"{API}/employees/EMP-0002").status_code == 204
    r = client.get(f"{API}/employees/EMP-0002")
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert r.json()["exit_date"] == "2026-09-30"  # exit_date set, row kept
    assert client.get(f"{API}/employees?is_active=false").json()["total"] == 1
    assert client.delete(f"{API}/employees/EMP-9999").status_code == 404


def test_team(client, org):
    r = client.get(f"{API}/employees/EMP-0001/team")
    assert r.json()["total"] == 2
    assert client.get(f"{API}/employees/EMP-0002/team").json()["total"] == 0
    assert client.get(f"{API}/employees/EMP-9999/team").status_code == 404


def test_assignments(client, org, db):
    from datetime import date
    from app.models.hr import EmployeeAssignment

    db.add(EmployeeAssignment(assignment_id="AS-00001", employee_id="EMP-0002", effective_from=date(2021, 3, 1),
                              department_id="D01", role_id="R001", change_reason="Joining"))
    db.commit()
    r = client.get(f"{API}/employees/EMP-0002/assignments")
    assert r.status_code == 200 and r.json()[0]["assignment_id"] == "AS-00001"
    assert client.get(f"{API}/employees/EMP-9999/assignments").status_code == 404


def test_departments_and_roles(client, org):
    assert len(client.get(f"{API}/departments").json()) == 2
    assert client.get(f"{API}/departments/D01").json()["department_name"] == "Engineering"
    assert client.get(f"{API}/departments/D99").status_code == 404
    assert client.get(f"{API}/departments/D01/employees").json()["total"] == 2
    assert client.get(f"{API}/departments/D99/employees").status_code == 404
    assert [r["role_id"] for r in client.get(f"{API}/roles?department_id=D02").json()] == ["R002"]
    assert len(client.get(f"{API}/roles").json()) == 2


def test_unknown_route_uses_error_format(client):
    r = client.get(f"{API}/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
