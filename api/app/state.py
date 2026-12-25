"""Long-lived objects shared by all requests, built once at startup."""

from dataclasses import dataclass

from app.config import Settings


@dataclass
class AppState:
    settings: Settings

    @classmethod
    def create(cls, settings: Settings) -> "AppState":
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        return cls(settings=settings)
