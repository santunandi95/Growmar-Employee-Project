API = "/api/v1"
SENSITIVE = {"date_of_birth", "gender", "highest_education", "commute_distance_km", "notice_period_days"}


def test_lists_hide_sensitive_fields(client, org):
    for url in (f"{API}/employees", f"{API}/employees/EMP-0001/team", f"{API}/departments/D01/employees"):
        item = client.get(url).json()["items"][0]
        assert not (SENSITIVE & set(item)), url


def test_detail_still_has_full_record(client, org):
    assert "date_of_birth" in client.get(f"{API}/employees/EMP-0001").json()


def test_team_hides_people_who_left_unless_asked(client, org):
    client.delete(f"{API}/employees/EMP-0002")
    assert [e["employee_id"] for e in client.get(f"{API}/employees/EMP-0001/team").json()["items"]] == ["EMP-0003"]
    both = client.get(f"{API}/employees/EMP-0001/team?include_left=true").json()
    assert both["total"] == 2


def test_delete_twice_keeps_first_exit_date(client, org):
    client.delete(f"{API}/employees/EMP-0002")
    client.patch(f"{API}/employees/EMP-0002", json={"exit_date": "2026-09-30"})
    assert client.delete(f"{API}/employees/EMP-0002").status_code == 204
    assert client.get(f"{API}/employees/EMP-0002").json()["exit_date"] == "2026-09-30"
