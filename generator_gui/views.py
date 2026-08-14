from django.shortcuts import render, get_object_or_404
from django.db.models import Count, Q, Subquery, OuterRef, IntegerField
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
import json

from .models import ReviewProject, PaperSection, PaperChunk, ScrapedPaper
from .services.citations import build_cite_key
from .services.exporter import OverleafBundleExporter


def index(request):
    return render(request, "generator_gui/index.html")


@csrf_exempt
def generate(request):
    """
    Main entry point: Creates a ReviewProject, fetches papers from Semantic Scholar,
    creates PaperSection stubs, and queues the Celery drafting pipeline.
    """
    if request.method != "POST":
        return JsonResponse({"status": "error", "message": "Invalid request method"}, status=405)

    try:
        data = json.loads(request.body)
        title = data.get("title", "Untitled Review")
        keywords = data.get("keywords", title)
        rqs = data.get("rqs", "")

        # 1. Create the ReviewProject
        project = ReviewProject.objects.create(
            title=title,
            description=f"Keywords: {keywords}\nResearch Questions:\n{rqs}"
        )

        # 2. Fetch papers from Semantic Scholar (synchronous for now — fast enough for 30 papers)
        from .services.data_ingestion import CSLiteratureFetcher
        fetcher = CSLiteratureFetcher(project_id=project.id)
        saved_papers = fetcher.search_recent_papers(query=keywords, limit=30)

        # 3. Create PaperSection stubs for the standard review paper structure
        section_topics = [
            "Abstract",
            "Introduction",
            "Related Work",
            "Methodology and Taxonomy",
            "Comparative Analysis",
            "Discussion and Research Gaps",
            "Conclusion and Future Directions",
        ]
        created_sections = []
        for i, topic in enumerate(section_topics):
            section = PaperSection.objects.create(
                project=project,
                topic=topic,
                order=i
            )
            created_sections.append(section)

        # 4. Queue the Celery ingestion + drafting pipeline for each section
        from celery import chord
        from .tasks import draft_section_task, ingest_paper_task, start_drafting_pipeline_task
        paper_ids = [p.id for p in saved_papers]

        # Use a Celery chord to wait for all papers to be ingested before drafting
        ingest_tasks = [ingest_paper_task.s(pid) for pid in paper_ids]
        callback = start_drafting_pipeline_task.s(project_id=project.id, paper_ids=paper_ids)
        
        if ingest_tasks:
            chord(ingest_tasks)(callback)
        else:
            # Fallback if no papers found
            start_drafting_pipeline_task([], project_id=project.id, paper_ids=paper_ids)

        return JsonResponse({
            "status": "success",
            "message": f"Project '{title}' created with {len(saved_papers)} papers. "
                       f"Drafting {len(created_sections)} sections via CrewAI. "
                       f"Watch the editor for live updates.",
            "project_id": project.id
        })

    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=400)


def list_projects(request):
    """
    Lists every project so the UI can reopen one.

    Without this the editor has no way back to a run: section text lives in the
    database, but the browser only ever learned about it from a WebSocket push.

    ⚡ Bolt Optimization:
    Replaced multiple `Count(..., distinct=True)` annotations with `Subquery` and `Coalesce`.
    Why: Using multiple Count annotations on independent reverse relations creates massive
    Cartesian product joins (multiplicative explosion of rows), severely degrading query performance.
    Impact: Prevents O(N*M) row explosion, changing it to efficient O(1) nested queries per row,
    keeping page loads fast even as the number of papers and sections grows.
    """
    papers_sq = Subquery(
        ScrapedPaper.objects.filter(project=OuterRef('pk'))
        .values('project')
        .annotate(count=Count('pk'))
        .values('count')
    )

    sections_sq = Subquery(
        PaperSection.objects.filter(project=OuterRef('pk'))
        .values('project')
        .annotate(count=Count('pk'))
        .values('count')
    )

    drafted_sq = Subquery(
        PaperSection.objects.filter(
            project=OuterRef('pk'),
            content__isnull=False
        )
        .exclude(content="")
        .values('project')
        .annotate(count=Count('pk'))
        .values('count')
    )

    projects = (
        ReviewProject.objects
        .annotate(
            paper_count=Coalesce(papers_sq, 0, output_field=IntegerField()),
            section_count=Coalesce(sections_sq, 0, output_field=IntegerField()),
            drafted_count=Coalesce(drafted_sq, 0, output_field=IntegerField()),
        )
        .order_by("-created_at")
    )

    return JsonResponse([
        {
            "id": p.id,
            "title": p.title,
            "created_at": p.created_at.isoformat(),
            "paper_count": p.paper_count,
            "section_count": p.section_count,
            "drafted_count": p.drafted_count,
        }
        for p in projects
    ], safe=False)


def project_detail(request, project_id):
    """
    Returns everything the editor needs to rebuild a project's current state:
    the drafted sections in order, plus ingestion progress so a reload mid-run
    shows how far the pipeline has got instead of a blank page.
    """
    project = get_object_or_404(ReviewProject, pk=project_id)

    papers = ScrapedPaper.objects.filter(project=project)
    papers_parsed = papers.exclude(full_markdown__isnull=True).exclude(full_markdown="").count()

    sections = [
        {
            "id": s.id,
            "topic": s.topic,
            "content": s.content or "",
            "score": s.score,
            "order": s.order,
        }
        for s in project.sections.order_by("order", "id")
    ]

    return JsonResponse({
        "status": "success",
        "project": {
            "id": project.id,
            "title": project.title,
            "description": project.description,
            "created_at": project.created_at.isoformat(),
        },
        "sections": sections,
        "ingestion": {
            "papers_total": papers.count(),
            "papers_parsed": papers_parsed,
            "chunks": PaperChunk.objects.filter(paper__project=project).count(),
            "sections_drafted": sum(1 for s in sections if s["content"].strip()),
            "sections_total": len(sections),
        },
    })


@require_POST
@csrf_exempt
def export_project_zip(request, project_id):
    """
    Django view triggered by the 'Export' button in TipTap UI.
    Generates the ZIP archive and returns the direct download link.
    """
    try:
        exporter = OverleafBundleExporter(project_id=project_id)
        zip_url = exporter.export_as_zip()

        # Citation health is reported, never silently swallowed: an unresolved
        # marker means a claim in the PDF has no source behind it.
        report = exporter.citation_report.as_dict(total_papers=exporter.papers.count())

        return JsonResponse({
            "status": "success",
            "download_url": zip_url,
            "citations": report,
            "message": f"Overleaf bundle created successfully! Citations: {report['summary']}."
        })
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)

def search_citations(request, project_id):
    """API for TipTap citation mention dropdown."""
    query = request.GET.get('q', '')
    papers = ScrapedPaper.objects.filter(project_id=project_id, title__icontains=query)[:10]
    # 'id' must be the real BibTeX cite key — it is what the editor serialises
    # into the section text as [@id], and what export resolves against.
    results = [
        {
            'id': build_cite_key(p),
            'label': p.title if len(p.title) <= 60 else p.title[:57] + '...',
        }
        for p in papers
    ]
    return JsonResponse(results, safe=False)
