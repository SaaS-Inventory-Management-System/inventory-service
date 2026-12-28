import os
from contextlib import asynccontextmanager

import grpc
from dotenv import load_dotenv
from fastapi import FastAPI

from app.infrastructure.gateways.grpc_article_gateway import GrpcArticleGateway
from app.presentation.error_handlers import register_error_handlers
from app.presentation.routers.health import router as health_router
from app.presentation.routers.locations import router as locations_router
from app.presentation.routers.stocks import router as stock_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv()
    target = os.environ["PRODUCT_GRPC_TARGET"]

    with grpc.insecure_channel(target) as channel:
        app.state.article_gateway = GrpcArticleGateway(channel)
        yield


app = FastAPI(title="Inventory Service", lifespan=lifespan)

register_error_handlers(app)

app.include_router(health_router)
app.include_router(locations_router)
app.include_router(stock_router)