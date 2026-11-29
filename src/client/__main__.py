"""Launch the Ukrainian desktop interface and bind its controls to the REST API."""

import asyncio
import os
import re
from collections.abc import Callable
from datetime import date
from typing import Any

import flet as ft

from src.client.api import ApiError, FinanceApi

TYPE_LABELS = {"income": "Дохід", "expense": "Витрата"}
NAVY = "#172B4D"
BACKGROUND = "#F2F5F9"
MUTED = "#52647A"
BORDER = "#DEE6EF"
GREEN = "#087548"
RED = "#B32637"
TYPE_STYLE = {
    "income": (GREEN, "#E8F6EF", ft.Icons.ARROW_DOWNWARD),
    "expense": (RED, "#FCECEF", ft.Icons.ARROW_UPWARD),
}


def _card(content: ft.Control, **layout: Any) -> ft.Container:
    return ft.Container(
        content=content,
        bgcolor=ft.Colors.WHITE,
        border=ft.border.all(1, BORDER),
        border_radius=14,
        padding=14,
        **layout,
    )


def _empty_state(message: str) -> ft.Container:
    return _card(
        ft.Row(
            [
                ft.Icon(ft.Icons.INBOX_OUTLINED, color=MUTED),
                ft.Text(message, color=MUTED, expand=True),
            ]
        )
    )


def format_amount(value: str) -> str:
    """Render conventional user input in the API's two-decimal wire format.

    :param value: Amount text, optionally using a decimal comma.
    :return: Normalized text for server validation.
    """
    value = value.strip().replace(",", ".")
    match = re.fullmatch(r"([0-9]+)(?:\.([0-9]{1,2}))?", value)
    if match is None:
        return value
    whole = match[1].lstrip("0") or "0"
    fraction = (match[2] or "").ljust(2, "0")
    return f"{whole}.{fraction}"


def _type_options() -> list[ft.dropdown.Option]:
    return [ft.dropdown.Option(key, label) for key, label in TYPE_LABELS.items()]


async def main(page: ft.Page) -> None:
    """Show transaction and category management with unfiltered totals.

    :param page: Flet desktop session receiving the controls and dialogs.
    """
    api = FinanceApi(os.environ.get("PFS_API_URL", "http://127.0.0.1:8000"))
    page.title = "Облік особистих фінансів"
    page.padding = 16
    page.bgcolor = BACKGROUND
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(color_scheme_seed=NAVY)
    page.window.min_width = 480
    page.window.min_height = 600
    page.spacing = 12
    busy = asyncio.Lock()
    categories: list[dict[str, Any]] = []
    notice = ft.Text(color=RED, selectable=True, expand=True)
    notice_panel = ft.Container(
        ft.Row([ft.Icon(ft.Icons.INFO_OUTLINE, color=RED), notice]),
        padding=12,
        border_radius=12,
        bgcolor="#FCECEF",
        visible=False,
    )
    summary_specs = (
        ("total_income", "Загальні доходи", GREEN, ft.Icons.ARROW_DOWNWARD),
        ("total_expenses", "Загальні витрати", RED, ft.Icons.ARROW_UPWARD),
        ("current_balance", "Поточний баланс", NAVY, ft.Icons.ACCOUNT_BALANCE_WALLET),
    )
    summary_fields = {
        key: ft.Text("—", size=25, weight=ft.FontWeight.W_700, color=color)
        for key, _, color, _ in summary_specs
    }
    transaction_list = ft.Column(spacing=8)
    category_list = ft.Column(spacing=8)
    filter_type = ft.Dropdown(
        label="Тип",
        col={"xs": 6, "lg": 2},
        value="all",
        options=[ft.dropdown.Option("all", "Усі"), *_type_options()],
    )
    filter_category = ft.Dropdown(
        label="Категорія",
        col={"xs": 6, "lg": 3},
        value="all",
        options=[ft.dropdown.Option("all", "Усі")],
    )
    date_from = ft.TextField(
        label="Початкова дата", hint_text="РРРР-ММ-ДД", col={"xs": 6, "lg": 2}
    )
    date_to = ft.TextField(
        label="Кінцева дата", hint_text="РРРР-ММ-ДД", col={"xs": 6, "lg": 2}
    )
    search = ft.TextField(
        label="Пошук за описом", prefix_icon=ft.Icons.SEARCH, col={"xs": 12, "lg": 3}
    )
    filters: dict[str, str | None] = {}

    def category_options(kind: str | None = None) -> list[ft.dropdown.Option]:
        return [
            ft.dropdown.Option(
                str(item["id"]),
                f"{item['name']} ({TYPE_LABELS[item['type']]})",
            )
            for item in categories
            if not kind or item["type"] == kind
        ]

    async def refresh_transactions(
        pending_filters: dict[str, str | None] | None = None,
    ) -> None:
        active = filters if pending_filters is None else pending_filters
        has_unfiltered_rows = False
        try:
            rows = await asyncio.to_thread(api.transactions, **active)
            if not rows and any(active.values()):
                has_unfiltered_rows = bool(await asyncio.to_thread(api.transactions))
        except ApiError as exc:
            if pending_filters is None:
                transaction_list.controls = [
                    _empty_state("Список транзакцій недоступний.")
                ]
            notice.value += f"Транзакції — {exc}\n"
            return
        if pending_filters is not None:
            filters.update(pending_filters)
        transaction_list.controls = [transaction_tile(row) for row in rows] or [
            _empty_state(
                "Транзакцій за заданими умовами немає."
                if has_unfiltered_rows
                else "Транзакцій ще немає."
            )
        ]

    async def refresh_all(
        pending_filters: dict[str, str | None] | None = None,
    ) -> None:
        notice.value = ""
        try:
            categories[:] = await asyncio.to_thread(api.request, "GET", "categories")
            category_list.controls = [category_tile(row) for row in categories] or [
                _empty_state("Категорій ще немає.")
            ]
            filter_category.options = [
                ft.dropdown.Option("all", "Усі"),
                *category_options(),
            ]
            if filter_category.value and not any(
                option.key == filter_category.value
                for option in filter_category.options
            ):
                filter_category.value = "all"
            if filters.get("category_id") and not any(
                option.key == filters["category_id"]
                for option in filter_category.options
            ):
                filters["category_id"] = None
            if pending_filters is not None and filter_category.value == "all":
                pending_filters["category_id"] = None
        except ApiError as exc:
            category_list.controls = [_empty_state("Список категорій недоступний.")]
            notice.value += f"Категорії — {exc}\n"
        try:
            totals = await asyncio.to_thread(api.request, "GET", "financial-summary")
        except ApiError as exc:
            totals = {}
            notice.value += f"Фінансовий підсумок — {exc}\n"
        for key in summary_fields:
            summary_fields[key].value = f"{totals[key]} грн" if key in totals else "—"
        await refresh_transactions(pending_filters)
        notice_panel.visible = bool(notice.value)
        page.update()

    async def reload_data(_: ft.ControlEvent) -> None:
        if not busy.locked():
            async with busy:
                await refresh_all()

    async def apply_filters(_: ft.ControlEvent) -> None:
        if busy.locked():
            return
        async with busy:
            pending_filters = {
                "type": None if filter_type.value == "all" else filter_type.value,
                "category_id": (
                    None if filter_category.value == "all" else filter_category.value
                ),
                "date_from": date_from.value,
                "date_to": date_to.value,
                "search": search.value if (search.value or "").strip() else None,
            }
            await refresh_all(pending_filters)

    async def clear_filters(event: ft.ControlEvent) -> None:
        if busy.locked():
            return
        filter_type.value = filter_category.value = "all"
        for control in (date_from, date_to, search):
            control.value = ""
        await apply_filters(event)

    def edit_dialog(
        title: str,
        controls: list[ft.Control],
        submit_label: str,
        submit: Callable[[], Any],
    ) -> None:
        error = ft.Text(color=RED, selectable=True)
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(title, color=NAVY, weight=ft.FontWeight.W_600),
            bgcolor=ft.Colors.WHITE,
            shape=ft.RoundedRectangleBorder(radius=16),
            scrollable=True,
            inset_padding=ft.padding.symmetric(horizontal=24, vertical=20),
            content=ft.Column([*controls, error], width=400, tight=True, spacing=12),
        )

        async def cancel(_: ft.ControlEvent) -> None:
            if not busy.locked():
                page.close(dialog)

        async def save(_: ft.ControlEvent) -> None:
            if busy.locked():
                return
            async with busy:
                try:
                    await submit()
                except ApiError as exc:
                    error.value = str(exc)
                    page.update()
                    return
                page.close(dialog)
                await refresh_all()

        dialog.actions = [
            ft.TextButton("Скасувати", on_click=cancel),
            ft.FilledButton(
                submit_label,
                bgcolor=RED if submit_label == "Видалити" else NAVY,
                color=ft.Colors.WHITE,
                on_click=save,
            ),
        ]
        page.open(dialog)

    def edit_category(row: dict[str, Any] | None = None) -> None:
        name = ft.TextField(label="Назва категорії", value=row["name"] if row else "")
        kind = ft.Dropdown(label="Тип", options=_type_options(), value="expense")

        async def submit() -> None:
            payload = {"name": name.value}
            if row is None:
                payload["type"] = kind.value
            await asyncio.to_thread(
                api.request,
                "PATCH" if row else "POST",
                "categories",
                item_id=row["id"] if row else None,
                payload=payload,
            )

        edit_dialog(
            "Редагувати категорію" if row else "Додати категорію",
            [name] if row else [name, kind],
            "Зберегти",
            submit,
        )

    def edit_transaction(row: dict[str, Any] | None = None) -> None:
        if not categories:
            notice.value = "Щоб додати транзакцію, спочатку створіть категорію."
            notice_panel.visible = True
            page.update()
            return
        kind = ft.Dropdown(
            label="Тип",
            options=_type_options(),
            value=row["type"] if row else "expense",
        )
        category = ft.Dropdown(
            label="Категорія",
            options=category_options(kind.value),
            value=str(row["category_id"]) if row else None,
        )
        amount = ft.TextField(
            label="Сума (грн)", hint_text="10,50", value=row["amount"] if row else ""
        )
        transaction_date = ft.TextField(
            label="Дата",
            hint_text="РРРР-ММ-ДД",
            value=row["date"] if row else date.today().isoformat(),
        )
        description = ft.TextField(
            label="Опис",
            multiline=True,
            value=(row["description"] or "") if row else "",
        )

        async def change_type(_: ft.ControlEvent) -> None:
            category.options = category_options(kind.value)
            category.value = None
            page.update()

        kind.on_change = change_type

        async def submit() -> None:
            payload = {
                "type": kind.value,
                "category_id": int(category.value) if category.value else None,
                "amount": format_amount(amount.value or ""),
                "date": transaction_date.value,
                "description": description.value or None,
            }
            await asyncio.to_thread(
                api.request,
                "PATCH" if row else "POST",
                "transactions",
                item_id=row["id"] if row else None,
                payload=payload,
            )

        edit_dialog(
            "Редагувати транзакцію" if row else "Додати транзакцію",
            [kind, category, amount, transaction_date, description],
            "Зберегти",
            submit,
        )

    def confirm_delete(resource: str, item_id: int, label: str) -> None:
        async def submit() -> None:
            await asyncio.to_thread(api.request, "DELETE", resource, item_id=item_id)

        edit_dialog(
            "Підтвердити видалення",
            [ft.Text(f"Видалити «{label}»?")],
            "Видалити",
            submit,
        )

    def record_card(
        kind: str,
        details: list[ft.Control],
        edit: Callable,
        delete: Callable,
    ) -> ft.Container:
        color, tint, icon = TYPE_STYLE[kind]
        return _card(
            ft.Row(
                [
                    ft.Container(
                        ft.Icon(icon, size=18, color=color),
                        bgcolor=tint,
                        padding=8,
                        border_radius=10,
                    ),
                    ft.Column(details, expand=True, spacing=4),
                    ft.Row(
                        [
                            ft.IconButton(
                                ft.Icons.EDIT_OUTLINED,
                                icon_color=NAVY,
                                tooltip="Редагувати",
                                on_click=edit,
                            ),
                            ft.IconButton(
                                ft.Icons.DELETE_OUTLINE,
                                icon_color=RED,
                                tooltip="Видалити",
                                on_click=delete,
                            ),
                        ],
                        spacing=0,
                    ),
                ],
                spacing=10,
            ),
            on_click=edit,
        )

    def transaction_tile(row: dict[str, Any]) -> ft.Container:
        label = (
            f"{row['date']} · {TYPE_LABELS[row['type']]} · "
            f"{row['amount']} грн · {row['category_name']}"
        )

        async def edit(_: ft.ControlEvent) -> None:
            if not busy.locked():
                edit_transaction(row)

        async def delete(_: ft.ControlEvent) -> None:
            if not busy.locked():
                confirm_delete("transactions", row["id"], label)

        kind = row["type"]
        details = [
            ft.Text(
                row["category_name"], size=16, weight=ft.FontWeight.W_600, color=NAVY
            ),
            ft.Text(f"{TYPE_LABELS[kind]} · {row['date']}", color=MUTED),
            ft.Text(
                f"{row['amount']} грн",
                color=TYPE_STYLE[kind][0],
                weight=ft.FontWeight.W_700,
                size=17,
            ),
        ]
        if row["description"]:
            details.append(ft.Text(row["description"], color=MUTED))
        return record_card(kind, details, edit, delete)

    def category_tile(row: dict[str, Any]) -> ft.Container:
        label = f"{row['name']} ({TYPE_LABELS[row['type']]})"

        async def edit(_: ft.ControlEvent) -> None:
            if not busy.locked():
                edit_category(row)

        async def delete(_: ft.ControlEvent) -> None:
            if not busy.locked():
                confirm_delete("categories", row["id"], label)

        kind = row["type"]
        return record_card(
            kind,
            [
                ft.Text(row["name"], size=16, weight=ft.FontWeight.W_600, color=NAVY),
                ft.Text(TYPE_LABELS[kind], color=TYPE_STYLE[kind][0]),
            ],
            edit,
            delete,
        )

    async def add_category(_: ft.ControlEvent) -> None:
        if not busy.locked():
            edit_category()

    async def add_transaction(_: ft.ControlEvent) -> None:
        if not busy.locked():
            edit_transaction()

    search.on_submit = apply_filters
    filter_panel = _card(
        ft.Column(
            [
                ft.Text("Пошук і фільтри", color=NAVY, weight=ft.FontWeight.W_600),
                ft.ResponsiveRow(
                    [search, filter_type, filter_category, date_from, date_to],
                    spacing=10,
                    run_spacing=10,
                ),
                ft.Row(
                    [
                        ft.OutlinedButton("Застосувати", on_click=apply_filters),
                        ft.TextButton(
                            "Очистити фільтри й пошук", on_click=clear_filters
                        ),
                    ],
                    wrap=True,
                ),
            ],
            spacing=10,
        )
    )
    summary = ft.ResponsiveRow(
        [
            _card(
                ft.Column(
                    [
                        ft.Icon(icon, color=color, size=20),
                        ft.Text(label, color=MUTED),
                        summary_fields[key],
                    ],
                    spacing=4,
                ),
                col=4,
            )
            for key, label, color, icon in summary_specs
        ],
        spacing=10,
        run_spacing=10,
    )
    page.add(
        _card(
            ft.Row(
                [
                    ft.Text(
                        page.title,
                        expand=True,
                        size=22,
                        color=NAVY,
                        weight=ft.FontWeight.W_700,
                    ),
                    ft.OutlinedButton(
                        "Оновити", icon=ft.Icons.REFRESH, on_click=reload_data
                    ),
                ],
                spacing=10,
            )
        ),
        summary,
        notice_panel,
        ft.Tabs(
            expand=True,
            indicator_color=NAVY,
            label_color=NAVY,
            unselected_label_color=MUTED,
            tabs=[
                ft.Tab(
                    text="Транзакції",
                    content=ft.ListView(
                        [
                            filter_panel,
                            ft.Row(
                                [
                                    ft.FilledButton(
                                        "Додати транзакцію",
                                        icon=ft.Icons.ADD,
                                        bgcolor=NAVY,
                                        color=ft.Colors.WHITE,
                                        on_click=add_transaction,
                                    ),
                                ],
                            ),
                            transaction_list,
                        ],
                        padding=ft.padding.symmetric(vertical=12),
                        spacing=12,
                    ),
                ),
                ft.Tab(
                    text="Категорії",
                    content=ft.ListView(
                        [
                            ft.Row(
                                [
                                    ft.FilledButton(
                                        "Додати категорію",
                                        icon=ft.Icons.ADD,
                                        bgcolor=NAVY,
                                        color=ft.Colors.WHITE,
                                        on_click=add_category,
                                    ),
                                ],
                            ),
                            category_list,
                        ],
                        padding=ft.padding.symmetric(vertical=12),
                        spacing=12,
                    ),
                ),
            ],
        ),
    )
    async with busy:
        await refresh_all()


if __name__ == "__main__":
    ft.app(target=main, view=ft.AppView.FLET_APP)
