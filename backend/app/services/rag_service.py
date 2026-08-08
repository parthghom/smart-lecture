"""
Placeholder for the RAG pipeline: embedding course PPTs/textbooks with
Sentence Transformers, storing them in FAISS, and retrieving relevant
context to correct technical terms / ground the LLM's notes generation.

Planned interface (to be implemented later):

    def index_course_materials(file_paths: list[str]) -> None:
        ...

    def retrieve_context(query_text: str, top_k: int = 5) -> list[str]:
        ...
"""