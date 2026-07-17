from fastapi import FastAPI

from app.routers.documents import router as documents_router


app = FastAPI(title="CT-200 QA Traceability System", version="0.1.0")
app.include_router(documents_router)
