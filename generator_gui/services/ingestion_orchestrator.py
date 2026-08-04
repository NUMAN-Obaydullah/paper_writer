import os
import requests
from django.conf import settings
from generator_gui.models import ScrapedPaper, PaperChunk
from .nougat_parser import CSResearchParser
from .rag_search import chunk_paper_markdown
from .embeddings import get_local_embedding

class PipelineOrchestrator:
    def __init__(self):
        self.parser = CSResearchParser()

    def process_paper(self, paper: ScrapedPaper):
        """
        End-to-end pipeline: Download PDF -> Parse with Nougat -> Chunk -> Embed -> Save
        """
        if not paper.pdf_url:
            print(f"Skipping {paper.title}: No PDF URL available.")
            return

        pdf_path = self._download_pdf(paper.pdf_url, paper.id)
        if not pdf_path:
            return

        print(f"Parsing PDF for {paper.title} using Nougat...")
        markdown_content = self.parser.parse_pdf(pdf_path)
        
        # Save raw markdown back to the model
        paper.full_markdown = markdown_content
        paper.save()

        print(f"Chunking {paper.title}...")
        document_chunks = chunk_paper_markdown(paper)

        print(f"Embedding and saving {len(document_chunks)} chunks for {paper.title}...")
        for doc in document_chunks:
            # MarkdownHeaderTextSplitter stores headers in metadata
            heading = " | ".join([f"{k}: {v}" for k, v in doc.metadata.items()]) if doc.metadata else "General Content"
            text_content = doc.page_content

            # Generate 768-d vector locally
            embedding_vector = get_local_embedding(text_content)

            # Save to pgvector
            PaperChunk.objects.create(
                paper=paper,
                section_heading=heading,
                text_content=text_content,
                embedding=embedding_vector
            )
        
        print(f"Successfully processed {paper.title}")

        # Clean up temporary PDF
        if os.path.exists(pdf_path):
            os.remove(pdf_path)

    def _download_pdf(self, url: str, paper_id: int) -> str:
        try:
            headers = {'User-Agent': 'Mozilla/5.0'}
            response = requests.get(url, headers=headers, stream=True)
            response.raise_for_status()

            temp_dir = os.path.join(settings.MEDIA_ROOT, 'temp_pdfs')
            os.makedirs(temp_dir, exist_ok=True)
            
            pdf_path = os.path.join(temp_dir, f"paper_{paper_id}.pdf")
            with open(pdf_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            
            return pdf_path
        except Exception as e:
            print(f"Failed to download PDF for paper {paper_id}: {e}")
            return None
