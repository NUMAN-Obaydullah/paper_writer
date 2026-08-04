import requests
import time
from datetime import datetime
from generator_gui.models import ReviewProject, ScrapedPaper

def polite_request(url, params=None, max_retries=3, current_retry=0):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) ReviewPaperGenerator/1.0'
    }
    response = requests.get(url, params=params, headers=headers)
    
    if response.status_code == 429: # Too Many Requests
        if current_retry >= max_retries:
            response.raise_for_status() # Give up if we hit max retries
        print("Rate limited. Sleeping for 10 seconds...")
        time.sleep(10)
        return polite_request(url, params, max_retries, current_retry + 1) # Retry
        
    time.sleep(3) # Be a good citizen
    return response

class CSLiteratureFetcher:
    def __init__(self, project_id: int):
        self.project_id = project_id
        # Semantic Scholar recommends an API key, but allows anonymous requests with rate limits
        self.s2_base_url = "https://api.semanticscholar.org/graph/v1"
        self.pwc_base_url = "https://paperswithcode.com/api/v1"

    def search_recent_papers(self, query: str, limit: int = 30):
        """
        Queries Semantic Scholar for the most relevant recent papers and 
        saves them to the Django database.
        """
        # We request specific fields: title, abstract, year, venue, citation count, and external IDs (like arXiv)
        search_url = f"{self.s2_base_url}/paper/search"
        params = {
            "query": query,
            "limit": limit,
            "year": f"{datetime.now().year - 3}-{datetime.now().year}", # Last 3 years
            "fields": "title,abstract,year,venue,citationCount,externalIds,openAccessPdf"
        }

        response = polite_request(search_url, params=params)
        response.raise_for_status()
        data = response.json()

        saved_papers = []

        for item in data.get('data', []):
            # Skip if there's no abstract or no open access PDF
            if not item.get('abstract') or not item.get('openAccessPdf'):
                continue

            arxiv_id = item.get('externalIds', {}).get('ArXiv')
            
            # Create the base paper record
            paper, created = ScrapedPaper.objects.get_or_create(
                project_id=self.project_id,
                title=item['title'],
                defaults={
                    'arxiv_id': arxiv_id,
                    'venue': item.get('venue', ''),
                    'citation_count': item.get('citationCount', 0),
                    'abstract': item['abstract'],
                    # Optional: Store the PDF URL to hand off to the Nougat parser later
                    'pdf_url': item['openAccessPdf']['url'] 
                }
            )
            
            # If we found an arXiv ID, enrich the data with PapersWithCode
            if created and arxiv_id:
                self._enrich_with_papers_with_code(paper)
                
            saved_papers.append(paper)

        return saved_papers

    def _enrich_with_papers_with_code(self, paper: ScrapedPaper):
        """
        Hits the PapersWithCode API using the arXiv ID to find code repos and tasks.
        """
        try:
            # PWC uses the raw arXiv ID for lookups
            response = polite_request(f"{self.pwc_base_url}/papers/arxiv:{paper.arxiv_id}/")
            if response.status_code == 200:
                pwc_data = response.json()
                # If a repo exists, save it
                if pwc_data.get('repository_url'):
                    paper.code_repo_url = pwc_data['repository_url']
                    paper.save()
                    
        except requests.RequestException:
            # Fail silently on PWC rate limits; we still have the core S2 data
            pass
