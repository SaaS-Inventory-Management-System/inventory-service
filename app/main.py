from fastapi import FastAPI

from app.presentation.error_handlers import register_error_handlers
from app.presentation.routers.health import router as health_router
from app.presentation.routers.locations import router as locations_router
from app.presentation.routers.stocks import router as stock_router


app = FastAPI(title="Inventory Service")

register_error_handlers(app)

app.include_router(health_router)
app.include_router(locations_router)
app.include_router(stock_router)