"""FastAPI application and NiceGUI entry point."""

import uvicorn
from fastapi import FastAPI
from nicegui import ui

from app.api.data import router as data_router
from app.api.equity import router as equity_router
from app.api.health import router as health_router
from app.api.optimization import router as optimization_router
from app.config import get_settings
from app.ui.pages import register_pages

settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    description="Decision-support foundation for healthcare accessibility planning.",
    version="0.1.0",
)
app.include_router(health_router)
app.include_router(data_router)
app.include_router(equity_router)
app.include_router(optimization_router)
register_pages()
ui.run_with(app, title=settings.app_name, dark=False, show_welcome_message=False)


def main() -> None:
    """Run the combined FastAPI and NiceGUI application."""
    runtime_settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=runtime_settings.host,
        port=runtime_settings.port,
        reload=runtime_settings.reload,
        log_level=runtime_settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
