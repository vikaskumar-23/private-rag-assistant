from fastapi import APIRouter, HTTPException

from app.deps import StateDep
from app.rag.llm import OllamaError
from app.schemas import Health, Model

router = APIRouter()


@router.get("/health", response_model=Health)
def health(state: StateDep) -> Health:
    return Health(status="ok", ollama=state.ollama.is_up())


@router.get("/api/models", response_model=list[Model])
def models(state: StateDep) -> list[Model]:
    try:
        installed = state.ollama.list_models()
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc
    return [
        Model(
            name=m.name,
            parameter_size=m.parameter_size,
            quantization=m.quantization,
            size_bytes=m.size_bytes,
            vision=m.vision,
            default=m.name == state.settings.ollama.chat_model,
        )
        for m in installed
        if not m.embedding
    ]
