import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError, DataError

from app.domain.errors import TenantMismatchError


logger = logging.getLogger(__name__)


def register_error_handlers(app: FastAPI) -> None:

    @app.exception_handler(IntegrityError)
    async def handle_integrity_error(
        request: Request,
        exc: IntegrityError
    ):
        sqlstate = getattr(exc.orig, "sqlstate", None)
        diagnostic = getattr(exc.orig, "diag", None)
        constraint = getattr(diagnostic, "constraint_name", None)

        # 1. unique constraint violation
        if sqlstate == "23505":

            if constraint == "uq_locations_active_name":
                detail = "Location name already exists."

            else:
                detail = "Duplicate value violates a database constraint."

            return JSONResponse(
                status_code=409,
                content={"detail": detail}
            )

        # 2. foreign key violation
        if sqlstate == "23503":

            return JSONResponse(
                status_code=409,
                content={
                    "detail": "Referenced location is invalid or does not exist."
                }
            )

        # 3. check constraint violation
        if sqlstate == "23514":

            check_errors = {
                # StockBalanceModel
                "ck_balances_nonnegative_quantity":
                    "Stock balance cannot be negative.",

                # StockEventModel
                "ck_events_valid_type":
                    "Invalid stock event type.",

                "ck_events_positive_quantity":
                    "Stock movement quantity must be greater than zero.",

                "ck_events_nonnegative_counted_quantity":
                    "Counted quantity cannot be negative.",

                "ck_events_receive_consume_fields":
                    "Invalid fields for stock received or consumed event.",

                "ck_events_transfer_fields":
                    "Invalid fields for stock transfer event.",

                "ck_events_adjust_fields":
                    "Invalid fields for stock adjustment event.",
            }

            detail = check_errors.get(constraint)

            if detail is not None:
                status_code = (
                    409
                    if constraint == "ck_balances_nonnegative_quantity"
                    else 422
                )

                return JSONResponse(
                    status_code=status_code,
                    content={"detail": detail}
                )

        # 4. NOT NULL constraint violation
        if sqlstate == "23502":
            logger.error(
                "Missing required database field. Path: %s",
                request.url.path
            )

            return JSONResponse(
                status_code=500,
                content={"detail": "Database integrity error."}
            )

        # 5. other integrity errors
        logger.error(
            "Database integrity error. SQLSTATE: %s, constraint: %s",
            sqlstate,
            constraint
        )

        return JSONResponse(
            status_code=500,
            content={"detail": "Database integrity error."}
        )

    @app.exception_handler(DataError)
    async def handle_data_error(
        request: Request,
        exc: DataError
    ):
        sqlstate = getattr(exc.orig, "sqlstate", None)

        # string exceeds column length
        if sqlstate == "22001":
            return JSONResponse(
                status_code=422,
                content={"detail": "Value exceeds the allowed length."}
            )

        # numeric value exceeds column precision
        if sqlstate == "22003":
            return JSONResponse(
                status_code=422,
                content={"detail": "Numeric value exceeds the allowed range."}
            )

        logger.error(
            "Database data error. SQLSTATE: %s",
            sqlstate
        )

        return JSONResponse(
            status_code=500,
            content={"detail": "Database data error."}
        )

    @app.exception_handler(OperationalError)
    async def handle_operational_error(
        request: Request,
        exc: OperationalError
    ):
        logger.error(
            "Database operational error. Path: %s",
            request.url.path
        )

        return JSONResponse(
            status_code=503,
            content={"detail": "Database temporarily unavailable."}
        )

    @app.exception_handler(TenantMismatchError)
    async def handle_tenant_mismatch(
        request: Request,
        exc: TenantMismatchError
    ):
        return JSONResponse(
            status_code=404,
            content={"detail": "Resource not found."}
        )