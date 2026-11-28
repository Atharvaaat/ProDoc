import uuid


def new_id(prefix: str) -> str:
    """Prefixed, sortable-enough opaque IDs: doc_..., job_..., art_..."""
    return f"{prefix}_{uuid.uuid4().hex[:20]}"
