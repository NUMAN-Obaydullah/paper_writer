import os
import zipfile
import shutil
from io import BytesIO
from django.conf import settings
from generator_gui.models import ReviewProject, PaperSection, ScrapedPaper
from generator_gui.services.citations import (
    CitationReport,
    build_citekey_map,
    resolve_citations,
)

class OverleafBundleExporter:
    def __init__(self, project_id: int):
        self.project = ReviewProject.objects.get(id=project_id)
        self.sections = PaperSection.objects.filter(project=self.project).order_by('order')
        self.papers = ScrapedPaper.objects.filter(project=self.project)
        # Populated by export_as_zip(); callers read it to warn the user about
        # fabricated or unresolvable citations.
        self.citation_report = CitationReport()

    def _generate_bibtex(self) -> tuple[str, dict]:
        """
        Generates BibTeX entries for all papers in the project and creates a mapping
        of paper ID -> BibTeX cite key.
        """
        bib_entries = []
        # Keys come from services/citations.py — the same helper the RAG layer
        # shows the agents, so the [@markers] in section text line up with these.
        citekey_map = build_citekey_map(self.papers)

        for paper in self.papers:
            cite_key = citekey_map[paper.id]

            # Extract year from publication_date if available
            year = paper.publication_date.year if paper.publication_date else "2024"
            venue = paper.venue or "arXiv preprint"

            # Escape special LaTeX characters in titles
            clean_title = paper.title.replace("&", "\\&").replace("%", "\\%")

            bib_entry = (
                f"@article{{{cite_key},\n"
                f"  title = {{{{{clean_title}}}}},\n"
                f"  journal = {{{venue}}},\n"
                f"  year = {{{year}}},\n"
                f"  eprint = {{{paper.arxiv_id or ''}}},\n"
                f"  archivePrefix = {{arXiv}}\n"
                f"}}\n"
            )
            bib_entries.append(bib_entry)

        return "\n".join(bib_entries), citekey_map

    def _resolve_section(self, section, valid_keys: set) -> str:
        """
        Prepares one section's body for LaTeX: rewrites the agents' [@cite_key]
        markers into \\cite{...} and repoints figure paths at the bundle.
        """
        content = resolve_citations(section.content or "", valid_keys, self.citation_report)
        # Ensure equations and images reference the relative figures directory
        return content.replace("media/project_figures/", "figures/")

    def _build_master_latex(self, citekey_map: dict) -> str:
        """
        Assembles all generated PaperSections into a single, cohesive IEEEtran LaTeX document.

        citekey_map comes from _generate_bibtex() so that inline citations resolve
        against the exact keys written into references.bib — without this the
        bibliography is never cited and LaTeX renders an empty References section.
        """
        valid_keys = set(citekey_map.values())

        # IEEE Conference/Journal standard preamble
        latex_doc = [
            "\\documentclass[10pt,journal,compsoc]{IEEEtran}",
            "\\usepackage{graphicx}",
            "\\usepackage{amsmath,amssymb,amsfonts}",
            "\\usepackage{cite}",
            "\\usepackage{url}",
            "\\usepackage{hyperref}",
            "\\usepackage{booktabs}",
            "",
            f"\\title{{{self.project.title}}}",
            "\\author{Automated Review Paper System}",
            "\\date{\\today}",
            "",
            "\\begin{document}",
            "\\maketitle",
            ""
        ]

        # Abstract handling: Extract abstract if stored in a specific section, or first section
        abstract_section = self.sections.filter(topic__iexact='Abstract').first()
        if abstract_section:
            latex_doc.append("\\begin{abstract}")
            latex_doc.append(self._resolve_section(abstract_section, valid_keys))
            latex_doc.append("\\end{abstract}\n")

        # Main Body Sections
        for section in self.sections:
            if section.topic.lower() == 'abstract':
                continue  # Already handled above

            latex_doc.append(f"\\section{{{section.topic}}}")
            latex_doc.append(self._resolve_section(section, valid_keys))
            latex_doc.append("")  # Blank line separator

        # Bibliography footer
        latex_doc.append("\\bibliographystyle{IEEEtran}")
        latex_doc.append("\\bibliography{references}")
        latex_doc.append("\\end{document}")

        return "\n".join(latex_doc)

    def export_as_zip(self) -> str:
        """
        Bundles main.tex, references.bib, and all figure PNGs into a downloadable .zip archive.

        Side effect: populates self.citation_report, which records how many papers
        the draft actually cites and any fabricated citations found along the way.

        Returns:
            str: Relative URL/path to the generated .zip file in MEDIA_ROOT.
        """
        self.citation_report = CitationReport()
        bib_content, citekey_map = self._generate_bibtex()
        latex_content = self._build_master_latex(citekey_map)

        # Define destination paths inside Django MEDIA_ROOT
        export_dir = os.path.join(settings.MEDIA_ROOT, "exports")
        os.makedirs(export_dir, exist_ok=True)
        
        zip_filename = f"review_paper_project_{self.project.id}.zip"
        zip_filepath = os.path.join(export_dir, zip_filename)

        # Create the ZIP archive in memory / on disk
        with zipfile.ZipFile(zip_filepath, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            # 1. Add main.tex
            zip_file.writestr("main.tex", latex_content)

            # 2. Add references.bib
            zip_file.writestr("references.bib", bib_content)

            # 3. Add generated figures (e.g., PRISMA flowcharts)
            figures_dir = os.path.join(settings.MEDIA_ROOT, "project_figures")
            if os.path.exists(figures_dir):
                for file_name in os.listdir(figures_dir):
                    if f"proj_{self.project.id}" in file_name:
                        full_img_path = os.path.join(figures_dir, file_name)
                        # Save inside the zip under a 'figures/' folder
                        zip_file.write(full_img_path, arcname=f"figures/{file_name}")

        # Assuming MEDIA_URL starts with /media/
        media_url = settings.MEDIA_URL if hasattr(settings, 'MEDIA_URL') and settings.MEDIA_URL else '/media/'
        return os.path.join(media_url, "exports", zip_filename)
