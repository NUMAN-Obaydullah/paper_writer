from generator_gui.models import PaperChunk, ScrapedPaper
from generator_gui.services.citations import build_cite_key
from pgvector.django import CosineDistance
from langchain.text_splitter import MarkdownHeaderTextSplitter
# Requires: pip install langchain-text-splitters

def search_paper_chunks(query_embedding: list[float], project_id: int, top_k: int = 5) -> str:
    """
    Finds the most semantically relevant text chunks for a given query embedding.
    """

    # Use pgvector's CosineDistance to order chunks by similarity to the query
    # We filter by project_id so the agent only searches papers within the current review scope
    similar_chunks = (
        PaperChunk.objects.filter(paper__project_id=project_id)
        .select_related('paper')
        .annotate(distance=CosineDistance('embedding', query_embedding))
        .order_by('distance')[:top_k]
    )

    # Format the output strictly for the LLM
    context_blocks = []
    for chunk in similar_chunks:
        # The cite key is the only handle the agent has on this paper's
        # bibliography entry — without it the writer invents "[1]" and export
        # cannot link the claim to references.bib. Note we deliberately expose
        # keys only for retrieved chunks, so the writer can only cite what it
        # has actually read.
        formatted_chunk = (
            f"Paper: {chunk.paper.title}\n"
            f"Cite key: {build_cite_key(chunk.paper)}\n"
            f"Section: {chunk.section_heading}\n"
            f"Content: {chunk.text_content}\n"
            "---"
        )
        context_blocks.append(formatted_chunk)

    return "\n\n".join(context_blocks)


def chunk_paper_markdown(scraped_paper: ScrapedPaper) -> list:
    """
    Splits the Nougat markdown output hierarchically by headers.
    Returns a list of Document objects with metadata for heading context.
    """
    if not scraped_paper.full_markdown:
        return []

    # Define the headers to split on
    headers_to_split_on = [
        ("#", "Header 1"),
        ("##", "Header 2"),
        ("###", "Header 3"),
    ]

    markdown_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=headers_to_split_on)

    # This returns chunks neatly split by the paper's actual sections
    # e.g., Introduction, Methodology, Ablation Studies, Conclusion
    splits = markdown_splitter.split_text(scraped_paper.full_markdown)
    
    return splits
