from collections import Counter, defaultdict
from decimal import Decimal

from acme_simulator import settings
from acme_simulator.changes import FinalRows


def rows(final: FinalRows, table: str) -> dict[object, dict[str, object]]:
    return {key[0]: row for key, row in final.rows["vendors", table].items()}


def test_invoices_add_up(final: FinalRows) -> None:
    totals: defaultdict[object, Decimal] = defaultdict(Decimal)
    for line in final.rows["vendors", "procurement.invoice_lines"].values():
        totals[line["invoice_id"]] += line["amount"]
    invoices = rows(final, "procurement.invoices")
    assert invoices
    assert all(row["total_amount"] == totals[key] for key, row in invoices.items())
    assert {row["currency"] for row in invoices.values()} == {"GBP", "EUR"}


def test_every_kind_of_order_problem_happens(final: FinalRows) -> None:
    orders = Counter(r["status"] for r in rows(final, "procurement.purchase_orders").values())
    assert orders["received"] > orders["cancelled"] > 0
    lines = rows(final, "procurement.purchase_order_lines")
    delivered = final.rows["vendors", "procurement.deliveries"].values()
    assert any(row["quantity"] < lines[row["order_line_id"]]["quantity"] for row in delivered)


def test_staff_only_work_where_and_when_employed(final: FinalRows) -> None:
    staff = rows(final, "workforce.employees")
    shifts = rows(final, "workforce.shifts")
    assert shifts
    for shift in shifts.values():
        person = staff[shift["employee_id"]]
        assert shift["hotel_code"] == person["hotel_code"]
        assert shift["starts_at"] < shift["ends_at"]  # type: ignore[operator]
    clocked = final.rows["vendors", "workforce.clock_ins"].values()
    assert {row["shift_id"] for row in clocked} < set(shifts)
    assert {key[0] for key in final.rows["vendors", "workforce.pay_rates"]} == set(staff)


def test_members_are_people_the_front_desk_knows(final: FinalRows) -> None:
    members = rows(final, "loyalty.members")
    answers = final.rows["truth", "person_records"]
    assert members
    assert {key[1] for key in answers if key[0] == "loyalty"} == set(members)
    earned = {row["member_no"] for row in final.rows["vendors", "loyalty.points"].values()}
    assert earned <= set(members)


def test_rates_are_sensible() -> None:
    assert 0 < settings.LEAVES_JOB_PER_DAY * 365 < 0.5
