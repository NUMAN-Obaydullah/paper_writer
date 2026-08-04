# generator_gui/services/embeddings.py
from sentence_transformers import SentenceTransformer

# This model downloads once and runs locally on your CPU/GPU for free
# It is highly optimized for semantic search and outputs the 768-dimension vector
embedding_model = SentenceTransformer('all-mpnet-base-v2')

def get_local_embedding(text: str) -> list[float]:
    """Generates a 768-dimension vector locally."""
    # Convert the numpy array to a standard Python list for pgvector
    vector = embedding_model.encode(text)
    return vector.tolist()
