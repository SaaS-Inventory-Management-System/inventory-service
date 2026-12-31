from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Depends, Response

from app.domain.errors import LocationNotFoundError, InsufficientStockError, ArticleNotFoundError, StockMinimumNotFoundError
from app.domain.events import (
    StockEvent, 
    StockTransferred,
    StockConsumed,
    StockReceived,
    StockAdjusted
)
from app.application.usecases.stock_events import (
    ReceiveStock,
    ConsumeStock,
    TransferStock,
    AdjustStock
)
from app.application.usecases.stock_balances import (
    GetStockBalance,
    ListStockBalances,
    GetStockHistory,
    RebuildStockBalances
)
from app.application.usecases.stock_minimums import (
    SetStockMinimum,
    GetStockMinimum,
    ListStockMinimums,
    RemoveStockMinimum
)
from app.application.stock_balance_projector import StockBalanceProjector
from app.application.stock_minimum_monitor import StockMinimumMonitor
from app.application.ports import (
    LocationRepository,
    StockBalanceRepository,
    StockEventRepository,
    StockMinimumRepository
)
from app.presentation.schemas import (
    StockBalanceResponse,
    ReceiveStockRequest,
    ConsumeStockRequest,
    TransferStockRequest,
    TransferStockResponse,
    AdjustStockRequest,
    StockConsumedResponse,
    StockReceivedResponse,
    StockEventResponse,
    StockTransferredResponse,
    StockAdjustedResponse,
    StockMinimumResponse,
    SetStockMinimumRequest
)
from app.presentation.dependencies import (
    get_location_repository,
    get_stock_balance_repository,
    get_stock_event_repository,
    get_article_gateway,
    get_stock_minimum_repository,
    get_stock_minimum_monitor
)
from app.application.gateway_ports import (
    ArticleGateway,
    ArticleGatewayError,
    ArticleGatewayUnavailableError,
)

# TEMPORARY
DEV_TENANT_ID = UUID("11111111-1111-4111-8111-111111111111")


def stock_event_to_response(event: StockEvent) -> StockEventResponse:

    if isinstance(event, StockReceived):
        return StockReceivedResponse.model_validate(event)

    if isinstance(event, StockConsumed):
        return StockConsumedResponse.model_validate(event)

    if isinstance(event, StockTransferred):
        return StockTransferredResponse.model_validate(event)

    if isinstance(event, StockAdjusted):
        return StockAdjustedResponse.model_validate(event)

    raise TypeError(f"Unsupported stock event type: {type(event)}")


router = APIRouter(prefix="/stock", tags=["Stock"])


# STOCK EVENTS
@router.post("/receive", response_model=StockBalanceResponse, status_code=200)
def receive_stock(
    request: ReceiveStockRequest,
    projector: StockBalanceProjector = Depends(StockBalanceProjector),
    event_repository: StockEventRepository = Depends(get_stock_event_repository),
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository),
    location_repository: LocationRepository = Depends(get_location_repository),
    article_gateway: ArticleGateway = Depends(get_article_gateway),
):
    try:
        new_balance = ReceiveStock(
            event_repository=event_repository,
            balance_repository=balance_repository,
            location_repository=location_repository,
            projector=projector,
            article_gateway=article_gateway
        )(
            tenant_id=DEV_TENANT_ID,
            article_id=request.article_id,
            location_id=request.location_id,
            quantity=request.quantity
        )

    except (LocationNotFoundError, ArticleNotFoundError) as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except ArticleGatewayUnavailableError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error)
        ) from error

    except ArticleGatewayError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error)
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error
    
    return new_balance

@router.post("/consume", response_model=StockBalanceResponse, status_code=200)
def consume_stock(
    request: ConsumeStockRequest,
    projector: StockBalanceProjector = Depends(StockBalanceProjector),
    event_repository: StockEventRepository = Depends(get_stock_event_repository),
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository),
    location_repository: LocationRepository = Depends(get_location_repository),
    minimum_monitor: StockMinimumMonitor = Depends(get_stock_minimum_monitor)
):
    try:
        new_balance = ConsumeStock(
            event_repository=event_repository,
            balance_repository=balance_repository,
            location_repository=location_repository,
            projector=projector,
            minimum_monitor=minimum_monitor
        )(
            tenant_id=DEV_TENANT_ID,
            article_id=request.article_id,
            location_id=request.location_id,
            quantity=request.quantity,
            reason=request.reason,
            reference=request.reference
        )

    except LocationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except InsufficientStockError as error:
        raise HTTPException(
            status_code=409,
            detail=str(error)
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error
    
    return new_balance

@router.post("/transfer", response_model=TransferStockResponse, status_code=200)
def transfer_stock(
    request: TransferStockRequest,
    projector: StockBalanceProjector = Depends(StockBalanceProjector),
    event_repository: StockEventRepository = Depends(get_stock_event_repository),
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository),
    location_repository: LocationRepository = Depends(get_location_repository),
):
    try:
        from_stock_balance, to_stock_balance = TransferStock(
            event_repository=event_repository,
            balance_repository=balance_repository,
            location_repository=location_repository,
            projector=projector
        )(
            tenant_id=DEV_TENANT_ID,
            article_id=request.article_id,
            from_location_id=request.from_location_id,
            to_location_id=request.to_location_id,
            quantity=request.quantity,
            reason=request.reason,
            reference=request.reference
        )

    except LocationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except InsufficientStockError as error:
        raise HTTPException(
            status_code=409,
            detail=str(error)
        ) from error
    
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error
    
    return TransferStockResponse(
        from_balance=from_stock_balance,
        to_balance=to_stock_balance
    )

@router.post("/adjust", response_model=StockBalanceResponse, status_code=200)
def adjust_stock(
    request: AdjustStockRequest,
    projector: StockBalanceProjector = Depends(StockBalanceProjector),
    event_repository: StockEventRepository = Depends(get_stock_event_repository),
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository),
    location_repository: LocationRepository = Depends(get_location_repository),
    article_gateway: ArticleGateway = Depends(get_article_gateway),
    minimum_monitor: StockMinimumMonitor = Depends(get_stock_minimum_monitor)
):
    try:
        stock_balance = AdjustStock(
            event_repository=event_repository,
            balance_repository=balance_repository,
            location_repository=location_repository,
            projector=projector,
            article_gateway=article_gateway,
            minimum_monitor=minimum_monitor
        )(
            tenant_id=DEV_TENANT_ID,
            article_id=request.article_id,
            location_id=request.location_id,
            counted_quantity=request.counted_quantity,
            reason=request.reason,
            reference=request.reference
        )

    except (LocationNotFoundError, ArticleNotFoundError) as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except ArticleGatewayUnavailableError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error)
        ) from error

    except ArticleGatewayError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error)
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error

    return stock_balance


# STOCK BALANCES
@router.get("/balances/{location_id}/{article_id}", response_model=StockBalanceResponse, status_code=200)
def get_stock(
    location_id: UUID, 
    article_id: UUID,
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository),
    location_repository: LocationRepository = Depends(get_location_repository),
):
    try:
        stock_balance = GetStockBalance(
            balance_repository=balance_repository,
            location_repository=location_repository
        )(
            tenant_id=DEV_TENANT_ID,
            article_id=article_id,
            location_id=location_id
        )

    except LocationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    return stock_balance

@router.get("/balances", response_model=list[StockBalanceResponse], status_code=200)
def list_stock_balances(
    location_id: UUID | None = None,
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository),
    location_repository: LocationRepository = Depends(get_location_repository),
):
    try:
        balances = ListStockBalances(
            balance_repository=balance_repository,
            location_repository=location_repository
        )(
            tenant_id=DEV_TENANT_ID,
            location_id=location_id
        )

    except LocationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    return balances

@router.get("/history/{location_id}/{article_id}", response_model=list[StockEventResponse], status_code=200)
def list_event_history(
    location_id: UUID, 
    article_id: UUID,
    event_repository: StockEventRepository = Depends(get_stock_event_repository),
    location_repository: LocationRepository = Depends(get_location_repository),
):
    try:
        events = [
            stock_event_to_response(event)
            for event in GetStockHistory(
                event_repository=event_repository,
                location_repository=location_repository
            )(
                tenant_id=DEV_TENANT_ID,
                article_id=article_id,
                location_id=location_id
            )
        ]
        
    except LocationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    return events

@router.post("/replay/preview", response_model=list[StockBalanceResponse], status_code=200)
def preview_stock_replay(
    projector: StockBalanceProjector = Depends(StockBalanceProjector),
    event_repository: StockEventRepository = Depends(get_stock_event_repository),
):
    return RebuildStockBalances(
        event_repository=event_repository,
        projector=projector
    )(tenant_id=DEV_TENANT_ID)


# STOCK MINIMUMS
@router.put("/minimums/{article_id}", response_model=StockMinimumResponse, status_code=200)
def set_stock_minimum(
    article_id: UUID,
    request: SetStockMinimumRequest,
    repository: StockMinimumRepository = Depends(get_stock_minimum_repository),
    article_gateway: ArticleGateway = Depends(get_article_gateway),
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository),
    minimum_monitor: StockMinimumMonitor = Depends(get_stock_minimum_monitor)
):
    try:
        stock_minimum = SetStockMinimum(
            repository=repository, 
            article_gateway=article_gateway,
            balance_repository=balance_repository,
            minimum_monitor=minimum_monitor
        )(
            tenant_id=DEV_TENANT_ID,
            article_id=article_id,
            minimum_quantity=request.minimum_quantity
        )

    except ArticleNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except ArticleGatewayUnavailableError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error)
        ) from error

    except ArticleGatewayError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error)
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error

    return stock_minimum

@router.get("/minimums/{article_id}", response_model=StockMinimumResponse, status_code=200)
def get_stock_minimum(
    article_id: UUID,
    repository: StockMinimumRepository = Depends(get_stock_minimum_repository),
):
    try:
        stock_minimum = GetStockMinimum(repository)(
            tenant_id=DEV_TENANT_ID,
            article_id=article_id
        )

    except StockMinimumNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    return stock_minimum
        
@router.get("/minimums", response_model=list[StockMinimumResponse], status_code=200)
def list_stock_minimums(repository: StockMinimumRepository = Depends(get_stock_minimum_repository)):
    return ListStockMinimums(repository)(tenant_id=DEV_TENANT_ID)

@router.delete("/minimums/{article_id}", status_code=204)
def remove_stock_minimum(
    article_id: UUID,
    repository: StockMinimumRepository = Depends(get_stock_minimum_repository),
    balance_repository: StockBalanceRepository = Depends(get_stock_balance_repository)
):
    try:
        RemoveStockMinimum(repository, balance_repository)(
            tenant_id=DEV_TENANT_ID,
            article_id=article_id
        )

    except StockMinimumNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    return Response(status_code=204)