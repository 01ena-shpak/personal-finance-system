import asyncio
import json
from datetime import date
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from src.client.__main__ import format_amount, main
from src.client.api import ApiError, FinanceApi
from src.main import create_app


@pytest.mark.parametrize(
    ("method", "resource", "item_id", "status"),
    [
        ("GET", "categories", None, 200),
        ("POST", "categories", None, 201),
        ("PATCH", "categories", 4, 200),
        ("DELETE", "categories", 4, 204),
        ("GET", "transactions", None, 200),
        ("POST", "transactions", None, 201),
        ("PATCH", "transactions", 4, 200),
        ("DELETE", "transactions", 4, 204),
        ("GET", "financial-summary", None, 200),
    ],
)
def test_contract_requests(method, resource, item_id, status):
    suffix = f"/{item_id}" if item_id is not None else ""
    payload = {"description": None} if method in {"POST", "PATCH"} else None

    def respond(request):
        assert request.method == method
        assert request.url.path == f"/api/{resource}{suffix}"
        if resource == "transactions" and payload is not None:
            assert request.headers["X-Client-Local-Date"] == date.today().isoformat()
        else:
            assert "X-Client-Local-Date" not in request.headers
        if payload is not None:
            assert json.loads(request.content) == payload
        if status == 204:
            return httpx.Response(status)
        return httpx.Response(status, json={"ok": True})

    api = FinanceApi("http://test", transport=httpx.MockTransport(respond))
    result = api.request(method, resource, item_id=item_id, payload=payload)
    assert result == (None if status == 204 else {"ok": True})


def test_search_filters_keep_values_and_omit_blanks():
    def respond(request):
        assert dict(request.url.params) == {
            "type": "expense",
            "category_id": "7",
            "date_from": "2026-01-01",
            "search": "  Кава%_  ",
        }
        return httpx.Response(200, json=[])

    api = FinanceApi("http://test", transport=httpx.MockTransport(respond))
    assert (
        api.transactions(
            type="expense",
            category_id="7",
            date_from="2026-01-01",
            date_to="",
            search="  Кава%_  ",
        )
        == []
    )


def test_blank_search_omits_query_parameter():
    def respond(request):
        assert not request.url.params
        return httpx.Response(200, json=[])

    api = FinanceApi("http://test", transport=httpx.MockTransport(respond))
    assert api.transactions(search="   ") == []


def test_validation_error_indicates_field_and_rule_message():
    def respond(request):
        return httpx.Response(
            422,
            json={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Сума має бути додатною.",
                    "field": "amount",
                    "rule": "positive",
                }
            },
        )

    api = FinanceApi("http://test", transport=httpx.MockTransport(respond))
    with pytest.raises(ApiError, match="Сума.*має бути додатною"):
        api.request("POST", "transactions", payload={"amount": "0"})


def test_transport_error_is_reported_in_ukrainian():
    def respond(request):
        raise httpx.ConnectError("connection refused", request=request)

    api = FinanceApi("http://test", transport=httpx.MockTransport(respond))
    with pytest.raises(ApiError, match="з’єднатися"):
        api.request("GET", "categories")


@pytest.mark.parametrize(
    ("entered", "wire"),
    [(" 15 ", "15.00"), ("0,5", "0.50"), ("001,20", "1.20"), ("1,234", "1.234")],
)
def test_amount_input_is_normalized_without_rounding(entered, wire):
    assert format_amount(entered) == wire


def build_filter_controls(monkeypatch, api):
    page = Mock()
    api.request.side_effect = lambda method, resource: (
        []
        if resource == "categories"
        else {
            "total_income": "0.00",
            "total_expenses": "0.00",
            "current_balance": "0.00",
        }
    )
    monkeypatch.setattr("src.client.__main__.FinanceApi", lambda _: api)
    asyncio.run(main(page))
    _, _, notice, tabs = page.add.call_args.args
    panel, _, records = tabs.tabs[0].content.controls
    fields = panel.content.controls[1].controls
    apply = panel.content.controls[2].controls[0].on_click
    return page, notice, records, fields, apply


def sample_transaction():
    return {
        "id": 1,
        "type": "expense",
        "category_id": 1,
        "category_name": "Їжа",
        "amount": "2.00",
        "date": "2026-11-01",
        "description": None,
    }


def test_invalid_date_range_keeps_last_applied_list(monkeypatch):
    api = Mock()

    def transactions(**filters):
        if filters.get("date_from") == "2026-11-29":
            raise ApiError("Початкова дата не може бути пізнішою за кінцеву.")
        return [sample_transaction()]

    api.transactions.side_effect = transactions
    page, notice, records, (_, kind, _, start, end), apply = build_filter_controls(
        monkeypatch, api
    )
    kind.value = "expense"
    start.value, end.value = "2026-11-01", "2026-11-02"
    asyncio.run(apply(None))
    previous = records.controls[:]
    start.value = "2026-11-29"
    asyncio.run(apply(None))
    assert records.controls == previous
    assert notice.visible
    assert "Початкова дата не може бути пізнішою" in notice.content.controls[1].value
    header = page.add.call_args.args[0]
    asyncio.run(header.content.controls[1].on_click(None))
    assert api.transactions.call_args.kwargs["date_from"] == "2026-11-01"


@pytest.mark.parametrize(
    ("matching_database", "kind", "search", "expected", "calls"),
    [
        (False, "expense", "", "Транзакцій ще немає.", 2),
        (True, "income", "", "Транзакцій за заданими умовами немає.", 2),
        (False, "all", "   ", "Транзакцій ще немає.", 1),
    ],
)
def test_empty_state_distinguishes_database_from_no_matches(
    monkeypatch, matching_database, kind, search, expected, calls
):
    api = Mock()
    api.transactions.side_effect = lambda **kwargs: (
        [sample_transaction()] if matching_database and not any(kwargs.values()) else []
    )
    _, _, records, (search_field, kind_field, *_), apply = build_filter_controls(
        monkeypatch, api
    )
    api.transactions.reset_mock()
    kind_field.value, search_field.value = kind, search
    asyncio.run(apply(None))
    assert records.controls[0].content.controls[1].value == expected
    assert api.transactions.call_count == calls


def test_client_workflow_against_real_rest_app():
    prefix = Path.cwd() / f".client-test-{uuid4().hex}"
    database = prefix.with_suffix(".sqlite3")
    log = prefix.with_suffix(".log")
    try:
        with TestClient(create_app(database, log)) as server:

            def respond(request):
                result = server.request(
                    request.method,
                    str(request.url),
                    headers=request.headers,
                    content=request.content,
                )
                return httpx.Response(result.status_code, content=result.content)

            api = FinanceApi(
                "http://testserver", transport=httpx.MockTransport(respond)
            )
            assert api.transactions() == []
            category = api.request(
                "POST", "categories", payload={"name": "Їжа", "type": "expense"}
            )
            category_id = category["id"]
            item = api.request(
                "POST",
                "transactions",
                payload={
                    "type": "expense",
                    "category_id": category_id,
                    "date": date.today().isoformat(),
                    "amount": "45.50",
                    "description": "КАВА з молоком",
                },
            )
            assert api.transactions(search=" кава ", type="expense") == [item]
            assert api.transactions(search="кава", type="income") == []
            assert (
                api.request("GET", "financial-summary")["current_balance"] == "-45.50"
            )
            with pytest.raises(ApiError):
                api.request("DELETE", "categories", item_id=category_id)
            api.request(
                "PATCH", "categories", item_id=category_id, payload={"name": "Кафе"}
            )
            updated = api.request(
                "PATCH",
                "transactions",
                item_id=item["id"],
                payload={"description": None},
            )
            assert updated["category_name"] == "Кафе"
            assert api.transactions(search="кава") == []
            assert api.transactions() == [updated]
            api.request("DELETE", "transactions", item_id=item["id"])
            api.request("DELETE", "categories", item_id=category_id)
            assert api.request("GET", "categories") == []
            assert api.request("GET", "financial-summary")["current_balance"] == "0.00"
    finally:
        database.unlink(missing_ok=True)
        log.unlink(missing_ok=True)
