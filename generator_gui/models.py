from django.db import models
from pgvector.django import VectorField, HnswIndex

class ReviewProject(models.Model):
    """Tracks the overarching review paper the user is generating."""
    title = models.CharField(max_length=255)
    description = models.TextField(help_text="User's initial prompt and scope.")
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return self.title

class ScrapedPaper(models.Model):
    """Stores the full metadata for a single CS paper."""
    project = models.ForeignKey(ReviewProject, on_delete=models.CASCADE, related_name="papers")
    
    # Identifiers
    title = models.CharField(max_length=500)
    arxiv_id = models.CharField(max_length=50, blank=True, null=True, unique=True)
    doi = models.CharField(max_length=100, blank=True, null=True)
    
    # CS Specific Metadata (Pulled from PapersWithCode / Semantic Scholar)
    venue = models.CharField(max_length=100, blank=True, null=True, help_text="e.g., CVPR, NeurIPS")
    publication_date = models.DateField(blank=True, null=True)
    code_repo_url = models.URLField(blank=True, null=True)
    citation_count = models.IntegerField(default=0)
    
    # Raw Content
    pdf_url = models.URLField(blank=True, null=True)
    abstract = models.TextField()
    full_markdown = models.TextField(blank=True, null=True, help_text="Raw output from Nougat")
    
    def __str__(self):
        return self.title

class PaperChunk(models.Model):
    """
    Stores individual semantic chunks (e.g., 'Methodology', 'Limitations') 
    of a paper alongside their vector embeddings for the RAG search.
    """
    paper = models.ForeignKey(ScrapedPaper, on_delete=models.CASCADE, related_name="chunks")
    
    # We store the section heading so the LLM knows what part of the paper it's reading
    section_heading = models.CharField(max_length=255, help_text="e.g., '3. Proposed Architecture'")
    
    # The actual Markdown text for this chunk (usually 300-500 words)
    text_content = models.TextField()
    
    # The vector embedding (768 for HuggingFace, 1536 for OpenAI)
    embedding = VectorField(dimensions=768)

    class Meta:
        # Create an HNSW index for lighting-fast nearest-neighbor search
        # HNSW is vastly superior to IVF for production RAG pipelines
        indexes = [
            HnswIndex(
                name='chunk_embedding_idx',
                fields=['embedding'],
                m=16,
                ef_construction=64,
                opclasses=['vector_cosine_ops'] # Using Cosine distance
            )
        ]

    def __str__(self):
        return f"{self.paper.arxiv_id} - {self.section_heading}"

class PaperSection(models.Model):
    project = models.ForeignKey(ReviewProject, on_delete=models.CASCADE, related_name="sections")
    topic = models.CharField(max_length=255)
    content = models.TextField(blank=True, null=True)
    score = models.IntegerField(blank=True, null=True)
    order = models.IntegerField(default=0)
    
    def __str__(self):
        return f"{self.project.title} - {self.topic}"
