from fastapi import FastAPI

from app.routers.documents import router as documents_router
from app.routers.generations import router as generations_router
from app.routers.selections import router as selections_router


app = FastAPI(title="CT-200 QA Traceability System", version="0.1.0")
app.include_router(documents_router)
app.include_router(selections_router)
app.include_router(generations_router)
