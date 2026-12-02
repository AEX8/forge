from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.core.config import settings
from app.core.logs import configure_logging
from app.core.metrics_middleware import MetricsMiddleware
from app.core.request_middleware import RequestContextMiddleware
from app.routers import chat

configure_logging(settings.log_level)

app = FastAPI(
    title="Forge",
    description="Self-hosted, OpenAI-compatible LLM gateway",
    version="0.1.0",
)

app.add_middleware(MetricsMiddleware)
# added last so it runs first, the request ID then exists for everything inside it
app.add_middleware(RequestContextMiddleware)
app.include_router(chat.router)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/metrics", include_in_schema=False)
def metrics():
    # Prometheus scrapes this, in its plain text exposition format
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
