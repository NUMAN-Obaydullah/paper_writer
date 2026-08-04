import torch
from pdf2image import convert_from_path
from transformers import AutoModelForImageTextToText, NougatProcessor
import re

class CSResearchParser:
    def __init__(self):
        # Load the processor and model once when the Celery worker starts
        self.processor = NougatProcessor.from_pretrained("facebook/nougat-base")
        
        # bf16 (bfloat16) significantly reduces GPU memory usage while maintaining accuracy
        self.model = AutoModelForImageTextToText.from_pretrained(
            "facebook/nougat-base", 
            torch_dtype=torch.bfloat16
        )
        
        # Auto-detect GPU (CUDA) or Apple Silicon (MPS)
        if torch.cuda.is_available():
            self.device = "cuda"
        elif torch.backends.mps.is_available():
            self.device = "mps"
        else:
            self.device = "cpu"
            
        self.model.to(self.device)

    def parse_pdf(self, pdf_path: str) -> str:
        """
        Converts a CS PDF into Markdown with clean LaTeX math equations.
        """
        # Convert PDF pages to images. Nougat requires high resolution.
        pages = convert_from_path(pdf_path, dpi=200)
        
        full_paper_markdown = []

        for page_num, page_image in enumerate(pages):
            # 1. Preprocess the image into pixel values
            pixel_values = self.processor(
                page_image, 
                return_tensors="pt"
            ).pixel_values.to(self.device, dtype=torch.bfloat16)
            
            # 2. Generate the tokens (max_new_tokens limits output length per page)
            with torch.no_grad():
                outputs = self.model.generate(
                    pixel_values,
                    min_length=1,
                    max_new_tokens=4096,
                    bad_words_ids=[[self.processor.tokenizer.unk_token_id]],
                )
            
            # 3. Decode the tokens into text
            page_markdown = self.processor.batch_decode(
                outputs, 
                skip_special_tokens=True
            )[0]
            
            # 4. Critical step: Use Nougat's built-in post-processor to fix math formatting
            page_markdown = self.processor.post_process_generation(
                page_markdown, 
                fix_markdown=False
            )
            
            # Normalize LaTeX delimiters to standard $ and $$ for easier chunking
            page_markdown = self._normalize_math_delimiters(page_markdown)
            
            full_paper_markdown.append(page_markdown)
            
        return "\n\n".join(full_paper_markdown)
        
    def _normalize_math_delimiters(self, text: str) -> str:
        """
        Converts Mathpix delimiters \( \) and \[ \] to standard $ and $$.
        """
        # Replace inline \( ... \) with $ ... $
        text = re.sub(r'\\\((.*?)\\\)', r'$\1$', text)
        # Replace block \[ ... \] with $$ ... $$
        text = re.sub(r'\\\[(.*?)\\\]', r'$$\1$$', text, flags=re.DOTALL)
        return text

# Usage Example:
# parser = CSResearchParser()
# paper_text = parser.parse_pdf("/path/to/attention_is_all_you_need.pdf")
# print(paper_text)
