import torch
from sentence_transformers import SentenceTransformer

from app.utils.logger import get_logger

logger = get_logger(__name__)

# Module-level singleton to avoid reloading the model per request
_embedder = None

def get_embedder():
    global _embedder
    if _embedder is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
        logger.info("Loading intfloat/multilingual-e5-base on %s...", device)
        _embedder = SentenceTransformer("intfloat/multilingual-e5-base", device=device)
        logger.info("Embedding model loaded successfully.")
    return _embedder

def embed_documents(chunks: list[str]) -> list[list[float]]:
    """
    Embed document chunks using the E5 required 'passage: ' prefix.
    The prefix is added dynamically here and is not saved to the DB.
    """
    if not chunks:
        return []
    embedder = get_embedder()
    formatted = [f"passage: {c}" for c in chunks]
    embeddings = embedder.encode(formatted)
    return [emb.tolist() for emb in embeddings]

def embed_query(query: str) -> list[float]:
    """
    Embed a search query using the E5 required 'query: ' prefix.
    """
    embedder = get_embedder()
    formatted = f"query: {query}"
    embeddings = embedder.encode([formatted])
    return embeddings[0].tolist()
