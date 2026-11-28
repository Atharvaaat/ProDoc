from prodoc.engines.base import EngineError, ProcessingEngine

_REGISTRY: dict[str, ProcessingEngine] = {}


def register(engine: ProcessingEngine) -> ProcessingEngine:
    _REGISTRY[engine.info.engine_id] = engine
    return engine


def _load_builtin() -> None:
    if _REGISTRY:
        return
    from prodoc.engines.classification.engine import ClassificationEngine
    from prodoc.engines.extraction.engine import ExtractionEngine
    from prodoc.engines.pii.engine import PIIEngine
    from prodoc.engines.pii.redaction import RedactionEngine

    for cls in (ExtractionEngine, ClassificationEngine, PIIEngine, RedactionEngine):
        register(cls())

    from prodoc.engines.media.engine import MediaEngine
    from prodoc.engines.vision.engine import VisionEngine

    register(VisionEngine())
    register(MediaEngine())

    from prodoc.engines.conversion.engine import ConversionEngine
    from prodoc.engines.translation.engine import TranslationEngine

    register(TranslationEngine())
    register(ConversionEngine())


def all_engines() -> list[ProcessingEngine]:
    _load_builtin()
    return list(_REGISTRY.values())


def get_engine(engine_id: str) -> ProcessingEngine:
    _load_builtin()
    try:
        return _REGISTRY[engine_id]
    except KeyError:
        raise EngineError(f"Unknown engine '{engine_id}'. Available: {', '.join(_REGISTRY)}.") from None
