"""Expose totals and balance across all stored transactions."""

from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from src.api.contract import INTERNAL_SERVER_ERROR, METHOD_NOT_ALLOWED
from src.services.transactions import TransactionService

router = APIRouter(tags=["Financial Summary"])

NonNegativeMoney = Annotated[
    str,
    Field(pattern=r"^(?:0|[1-9][0-9]*)\.[0-9]{2}$"),
]
POSITIVE_MONEY_PATTERN = r"(?:0\.(?:0[1-9]|[1-9][0-9])|[1-9][0-9]*\.[0-9]{2})"
SIGNED_MONEY_PATTERN = (
    rf"^(?:0\.00|{POSITIVE_MONEY_PATTERN}|-{POSITIVE_MONEY_PATTERN})$"
)
SignedMoney = Annotated[
    str,
    Field(pattern=SIGNED_MONEY_PATTERN),
]


class FinancialSummaryResponse(BaseModel):
    """Represent income, expenses, and balance as decimal strings in UAH."""

    model_config = ConfigDict(extra="forbid", strict=True)

    total_income: NonNegativeMoney
    total_expenses: NonNegativeMoney
    current_balance: SignedMoney


@router.get(
    "/financial-summary",
    response_model=FinancialSummaryResponse,
    operation_id="getFinancialSummary",
    responses={
        405: METHOD_NOT_ALLOWED,
        500: INTERNAL_SERVER_ERROR,
    },
)
def get_financial_summary(request: Request) -> FinancialSummaryResponse:
    """Return totals across all stored transactions independently of list filters."""
    service: TransactionService = request.app.state.transaction_service
    return FinancialSummaryResponse(**service.financial_summary())
