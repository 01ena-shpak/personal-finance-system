"""Send desktop client requests to the approved REST API."""

from datetime import date
from typing import Any

import httpx

FIELD_NAMES = {
    "name": "Назва категорії",
    "type": "Тип",
    "amount": "Сума",
    "date": "Дата",
    "category_id": "Категорія",
    "description": "Опис",
    "date_from": "Початкова дата",
    "date_to": "Кінцева дата",
    "date_range": "Діапазон дат",
    "search": "Пошук за описом",
}
INPUT_RULES = {
    "required": "Заповніть це поле.",
    "allowed_value": "Виберіть одне з доступних значень.",
    "string_type": "Введіть текстове значення.",
}
VALUE_RULES = {
    "amount": "Введіть додатну суму в гривнях із точністю до двох десяткових знаків.",
    "category_id": "Виберіть категорію зі списку.",
    "description": "Введіть не більше 255 символів.",
}


class ApiError(Exception):
    """Report a server rejection or an unavailable REST connection."""


class FinanceApi:
    """Translate desktop operations into the existing HTTP/JSON contract."""

    def __init__(
        self, base_url: str, *, transport: httpx.BaseTransport | None = None
    ) -> None:
        """Bind to the server origin and optionally inject a test transport.

        :param base_url: HTTP(S) server origin without the /api prefix.
        :param transport: Optional HTTPX transport, typically for isolated tests.
        """
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def request(
        self,
        method: str,
        resource: str,
        *,
        item_id: int | None = None,
        payload: dict[str, object] | None = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        """Send a resource operation and decode its successful response.

        Transaction POST and PATCH send the device's local ISO date in
        ``X-Client-Local-Date``. HTTPX uses a five-second timeout.

        :param method: Contract HTTP method, using its uppercase spelling.
        :param resource: Resource path relative to the approved /api prefix.
        :param item_id: Internal identifier for item operations.
        :param payload: Wire-format object for a write operation.
        :param params: Query filters for a list operation.
        :return: Decoded JSON, or None for a successful delete.
        :raises ApiError: HTTP failure, transport failure, or invalid response JSON.
        :raises httpx.InvalidURL: The configured URL is malformed.
        :raises TypeError: The payload contains values that JSON cannot represent.
        """
        path = f"/api/{resource}"
        if item_id is not None:
            path += f"/{item_id}"
        headers = {}
        if resource == "transactions" and method in {"POST", "PATCH"}:
            headers["X-Client-Local-Date"] = date.today().isoformat()

        try:
            with httpx.Client(
                base_url=self._base_url, transport=self._transport, timeout=5
            ) as client:
                response = client.request(
                    method, path, headers=headers, json=payload, params=params
                )
        except httpx.TimeoutException as exc:
            raise ApiError(
                "Сервер не відповів вчасно. Оновіть дані перед повторенням дії."
            ) from exc
        except httpx.RequestError as exc:
            raise ApiError(
                "Не вдалося з’єднатися із сервером. Перевірте, чи він запущений."
            ) from exc

        if response.status_code == 204:
            return None
        try:
            body = response.json()
        except ValueError as exc:
            raise ApiError("Сервер повернув відповідь у невідомому форматі.") from exc
        if not response.is_success:
            detail = body.get("error") if isinstance(body, dict) else None
            if not isinstance(detail, dict):
                raise ApiError(f"Помилка сервера (HTTP {response.status_code}).")
            message = detail.get("message") or "Сервер відхилив операцію."
            field_key = detail.get("field")
            rule = detail.get("rule")
            if rule == "valid_value":
                message = VALUE_RULES.get(field_key, message)
            else:
                message = INPUT_RULES.get(rule, message)
            field = FIELD_NAMES.get(field_key)
            raise ApiError(f"{field} — {message}" if field else message)
        return body

    def transactions(self, **filters: str | None) -> list[dict[str, Any]]:
        """Fetch transactions in the API's date order.

        :param filters: Contract query parameters: type, category_id, date_from,
            date_to and search. Omit values that are None, empty or whitespace-only.
        :return: Matching transaction objects, or an empty list.
        :raises ApiError: The request fails or the server rejects a filter.
        """
        params = {
            key: value for key, value in filters.items() if value and value.strip()
        }
        return self.request("GET", "transactions", params=params)
