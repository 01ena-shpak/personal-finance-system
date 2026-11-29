"""Assemble the FastAPI application and translate errors into API responses."""

import logging
import sqlite3
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.api.categories import router as categories_router
from src.api.financial_summary import router as financial_summary_router
from src.api.transactions import router as transactions_router
from src.repositories.categories import CategoryRepository
from src.repositories.transactions import TransactionRepository
from src.services.categories import (
    CategoryConflictError,
    CategoryInUseError,
    CategoryNotFoundError,
    CategoryService,
    CategoryValidationError,
)
from src.services.errors import DataReadError, DataWriteError
from src.services.transactions import (
    TransactionNotFoundError,
    TransactionService,
    TransactionValidationError,
)

LOGGER = logging.getLogger("personal_finance")
if not LOGGER.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    LOGGER.addHandler(handler)
LOGGER.setLevel(logging.INFO)
LOGGER.propagate = False
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def is_valid_json_content_type(content_type: str) -> bool:
    """Check whether a request uses a supported JSON media type."""
    parts = [part.strip() for part in content_type.split(";")]
    if not parts or parts[0].lower() != "application/json":
        return False
    for parameter in parts[1:]:
        if "=" not in parameter:
            return False
        key, value = parameter.split("=", 1)
        if not key.strip() or not value.strip():
            return False
    return True


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    field: str | None = None,
    rule: str | None = None,
) -> JSONResponse:
    """Build the contract error envelope with optional field and rule details."""
    detail: dict[str, str] = {"code": code, "message": message}
    if field is not None and rule is not None:
        detail.update(field=field, rule=rule)
    return JSONResponse(status_code=status_code, content={"error": detail})


def validation_rule(error_type: str) -> str:
    """Map a validation error type to its public rule identifier."""
    return {
        "missing": "required",
        "extra_forbidden": "known_field_only",
        "literal_error": "allowed_value",
        "string_type": "string_type",
    }.get(error_type, "valid_value")


def create_app(
    database_path: str | Path = "data/personal_finance.sqlite3",
    log_path: str | Path = "logs/app.log",
) -> FastAPI:
    """Configure routes, services, and startup for an isolated application.

    :param database_path: SQLite file initialized on startup.
    :type database_path: str or Path
    :param log_path: Destination for rotating application logs.
    :type log_path: str or Path
    :return: Configured application with its own service instances.
    :rtype: FastAPI
    """
    category_repository = CategoryRepository(Path(database_path))
    category_service = CategoryService(category_repository)
    transaction_repository = TransactionRepository(Path(database_path))
    transaction_service = TransactionService(
        transaction_repository,
        category_repository,
    )
    application_log_path = Path(log_path)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        application_log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            application_log_path,
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        LOGGER.addHandler(file_handler)
        try:
            try:
                category_repository.initialize()
                transaction_repository.initialize()
            except sqlite3.Error as exception:
                message = (
                    "Не вдалося запустити сервер: збережені дані неможливо прочитати."
                )
                LOGGER.error(message)
                raise DataReadError(message) from exception
            LOGGER.info("database_initialized")
            yield
        finally:
            LOGGER.removeHandler(file_handler)
            file_handler.close()

    application = FastAPI(
        title="Personal Finance System REST API",
        lifespan=lifespan,
    )
    application.state.category_service = category_service
    application.state.transaction_service = transaction_service
    application.state.transaction_repository = transaction_repository

    @application.middleware("http")
    async def request_logging_and_content_type(request: Request, call_next):
        LOGGER.info(
            "request_started method=%s path=%s", request.method, request.url.path
        )
        if request.method in {"POST", "PATCH"} and request.url.path.startswith(
            ("/api/categories", "/api/transactions")
        ):
            content_type = request.headers.get("content-type", "")
            if not is_valid_json_content_type(content_type):
                LOGGER.warning(
                    "request_rejected method=%s path=%s reason=unsupported_media_type",
                    request.method,
                    request.url.path,
                )
                LOGGER.info(
                    "request_finished method=%s path=%s status=415",
                    request.method,
                    request.url.path,
                )
                return error_response(
                    415,
                    "UNSUPPORTED_MEDIA_TYPE",
                    "Request body повинен використовувати медіатип application/json.",
                    field="Content-Type",
                    rule="application_json_media_type",
                )

        response = await call_next(request)
        LOGGER.info(
            "request_finished method=%s path=%s status=%s",
            request.method,
            request.url.path,
            response.status_code,
        )
        return response

    @application.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request,
        exception: RequestValidationError,
    ) -> JSONResponse:
        error = exception.errors()[0]
        if error["type"] == "json_invalid":
            LOGGER.warning("request_invalid_json path=%s", request.url.path)
            return error_response(
                400,
                "MALFORMED_JSON",
                "Request body не є синтаксично коректним JSON.",
            )

        location = error.get("loc", ())
        field = str(location[-1]) if location else "body"
        LOGGER.warning(
            "request_validation_failed path=%s field=%s type=%s",
            request.url.path,
            field,
            error["type"],
        )
        return error_response(
            422,
            "VALIDATION_ERROR",
            f"Поле {field} порушує правило перевірки.",
            field=field,
            rule=validation_rule(error["type"]),
        )

    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request,
        exception: StarletteHTTPException,
    ) -> JSONResponse:
        if exception.status_code == 405:
            LOGGER.warning("method_not_allowed path=%s", request.url.path)
            return error_response(
                405,
                "METHOD_NOT_ALLOWED",
                "HTTP-метод не підтримується для цього URI.",
            )
        return JSONResponse(
            status_code=exception.status_code,
            content={"detail": exception.detail},
        )

    @application.exception_handler(CategoryValidationError)
    async def category_validation_handler(
        request: Request,
        exception: CategoryValidationError,
    ) -> JSONResponse:
        LOGGER.warning(
            "category_validation_failed path=%s field=%s rule=%s",
            request.url.path,
            exception.field,
            exception.rule,
        )
        return error_response(
            422,
            "VALIDATION_ERROR",
            exception.message,
            field=exception.field,
            rule=exception.rule,
        )

    @application.exception_handler(CategoryConflictError)
    async def category_conflict_handler(
        request: Request,
        exception: CategoryConflictError,
    ) -> JSONResponse:
        LOGGER.warning("category_name_conflict path=%s", request.url.path)
        return error_response(
            409,
            "CATEGORY_NAME_CONFLICT",
            str(exception),
            field="name",
            rule="unique_case_insensitive_within_type",
        )

    @application.exception_handler(TransactionValidationError)
    async def transaction_validation_handler(
        request: Request,
        exception: TransactionValidationError,
    ) -> JSONResponse:
        LOGGER.warning(
            "transaction_validation_failed path=%s field=%s rule=%s",
            request.url.path,
            exception.field,
            exception.rule,
        )
        return error_response(
            422,
            "VALIDATION_ERROR",
            exception.message,
            field=exception.field,
            rule=exception.rule,
        )

    @application.exception_handler(TransactionNotFoundError)
    async def transaction_not_found_handler(
        request: Request,
        exception: TransactionNotFoundError,
    ) -> JSONResponse:
        LOGGER.warning("transaction_resource_not_found path=%s", request.url.path)
        return error_response(
            404,
            "RESOURCE_NOT_FOUND",
            str(exception),
            field="id",
            rule="resource_exists",
        )

    @application.exception_handler(CategoryNotFoundError)
    async def category_not_found_handler(
        request: Request,
        exception: CategoryNotFoundError,
    ) -> JSONResponse:
        LOGGER.warning("category_not_found path=%s", request.url.path)
        return error_response(
            404,
            "RESOURCE_NOT_FOUND",
            str(exception),
            field="id",
            rule="resource_exists",
        )

    @application.exception_handler(CategoryInUseError)
    async def category_in_use_handler(
        request: Request,
        exception: CategoryInUseError,
    ) -> JSONResponse:
        LOGGER.warning("category_in_use path=%s", request.url.path)
        return error_response(409, "CATEGORY_IN_USE", str(exception))

    @application.exception_handler(DataWriteError)
    async def data_write_handler(
        request: Request,
        exception: DataWriteError,
    ) -> JSONResponse:
        LOGGER.exception("data_write_failed path=%s", request.url.path)
        return error_response(500, "DATA_WRITE_ERROR", str(exception))

    @application.exception_handler(DataReadError)
    async def data_read_handler(
        request: Request,
        exception: DataReadError,
    ) -> JSONResponse:
        LOGGER.exception("data_read_failed path=%s", request.url.path)
        return error_response(500, "DATA_READ_ERROR", str(exception))

    application.include_router(categories_router, prefix="/api")
    application.include_router(transactions_router, prefix="/api")
    application.include_router(financial_summary_router, prefix="/api")

    generate_openapi = application.openapi

    def contract_openapi():
        schema = generate_openapi()
        # Python docstrings are for maintainers. Keep the approved wire
        # documentation rather than publishing them as schema descriptions.
        for operations in schema["paths"].values():
            for operation in operations.values():
                operation.pop("description", None)
        for name in (
            "ApiErrorCode",
            "CategoryCreate",
            "CategoryPatch",
            "CategoryResponse",
            "ErrorResponse",
            "FinancialSummaryResponse",
            "TransactionCreate",
            "TransactionPatch",
            "TransactionResponse",
        ):
            schema["components"]["schemas"][name].pop("description", None)
        return schema

    application.openapi = contract_openapi
    return application


app = create_app()
