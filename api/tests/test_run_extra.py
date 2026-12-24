from app.config import load_settings
from evals.run_extra import VARIANTS, variant_settings


def test_variants_are_unique_and_include_the_app_pipeline() -> None:
    ids = [v.id for v in VARIANTS]
    assert len(ids) == len(set(ids))
    app = next(v for v in VARIANTS if v.id == "app")
    assert (app.chunking, app.mode, app.rerank, app.embed_model) == ("fixed", "hybrid", True, None)


def test_variant_settings_follow_the_app_config() -> None:
    settings = load_settings()
    keyword = next(v for v in VARIANTS if v.id == "keyword")
    chunking, retrieval, model = variant_settings(settings, keyword, depth=10)
    assert chunking.size == settings.chunking.size and chunking.strategy == "fixed"
    assert (retrieval.mode, retrieval.rerank, retrieval.top_k) == ("keyword", False, 10)
    assert model == settings.ollama.embed_model

    mxbai = next(v for v in VARIANTS if v.embed_model)
    assert variant_settings(settings, mxbai, depth=10)[2] == mxbai.embed_model
