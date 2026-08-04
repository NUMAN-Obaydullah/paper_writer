# generator_gui/tasks.py
from celery import shared_task
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from .models import PaperSection, ScrapedPaper
from .services.agent_orchestrator import create_section_workflow 
from .services.ingestion_orchestrator import PipelineOrchestrator

@shared_task
def ingest_paper_task(paper_id):
    """Downloads PDF, parses with Nougat, chunks, embeds, and saves to pgvector."""
    paper = ScrapedPaper.objects.get(id=paper_id)
    orchestrator = PipelineOrchestrator()
    orchestrator.process_paper(paper)
    return paper_id

@shared_task
def start_drafting_pipeline_task(results, project_id, paper_ids):
    """Callback after all ingest_paper_task tasks in the chord complete."""
    sections = PaperSection.objects.filter(project_id=project_id)
    for section in sections:
        draft_section_task.delay(
            project_id=project_id,
            section_id=section.id,
            section_topic=section.topic,
            relevant_paper_ids=paper_ids
        )
    return f"Drafting started for {len(sections)} sections."

@shared_task
def rewrite_snippet_task(project_id, text, instruction):
    """Rewrites a text snippet based on a user instruction."""
    from .services.agent_orchestrator import rewrite_snippet
    result = rewrite_snippet(text, instruction)
    
    channel_layer = get_channel_layer()
    room_group_name = f'editor_{project_id}'
    async_to_sync(channel_layer.group_send)(
        room_group_name,
        {
            'type': 'editor_update',
            'update_type': 'rewrite_complete',
            'message': {'original': text, 'rewritten': result}
        }
    )

@shared_task
def chat_response_task(project_id, question):
    """Answers a user's question using RAG and pushes response back to chat."""
    from .services.agent_orchestrator import answer_chat_question
    result = answer_chat_question(project_id, question)
    
    channel_layer = get_channel_layer()
    room_group_name = f'editor_{project_id}'
    async_to_sync(channel_layer.group_send)(
        room_group_name,
        {
            'type': 'editor_update',
            'update_type': 'chat_response',
            'message': {'response': result}
        }
    )

@shared_task
def draft_section_task(project_id, section_id, section_topic, relevant_paper_ids):
    # Initialize the bridge to Django Channels
    channel_layer = get_channel_layer()
    room_group_name = f'editor_{project_id}'
    
    def broadcast_to_frontend(update_type, data):
        """Helper to safely push synchronous data to the async WebSocket"""
        async_to_sync(channel_layer.group_send)(
            room_group_name,
            {
                'type': 'editor_update',
                'update_type': update_type,
                'message': data
            }
        )

    # 1. Notify frontend that generation has started
    broadcast_to_frontend('status', {'text': f'Agents initializing for {section_topic}...'})

    try:
        # Optional: Hook into CrewAI's callback to stream the agent's thought process
        def agent_progress_callback(agent_output):
            broadcast_to_frontend('agent_thought', {'text': str(agent_output)})

        # 2. Build the Crew and inject the callback
        crew = create_section_workflow(
            section_topic=section_topic,
            relevant_paper_ids=relevant_paper_ids,
            project_id=project_id,
        )
        
        # Apply the callback to all tasks so we get live updates
        for task in crew.tasks:
            task.callback = agent_progress_callback

        # 3. Kickoff the LLMs (This will block execution for several minutes)
        result = crew.kickoff()
        
        # 4. Save the finalized draft to the database
        section = PaperSection.objects.get(id=section_id)
        
        # Assuming the Critique Agent outputs a JSON dictionary
        # If result is string representation of json, may need json.loads(result)
        section.content = result['approved_text'] if isinstance(result, dict) else str(result)
        section.score = result.get('score', 0) if isinstance(result, dict) else 0
        section.save()

        # 5. Push the final text directly into the frontend TipTap Editor.
        # topic/order travel with the payload so the editor can place a section
        # it has not seen before without re-fetching the whole project.
        broadcast_to_frontend('section_complete', {
            'section_id': section_id,
            'topic': section.topic,
            'order': section.order,
            'content': section.content,
            'score': section.score
        })

    except Exception as e:
        # Catch LLM timeouts or API failures and notify the user
        broadcast_to_frontend('error', {'text': f'Generation failed: {str(e)}'})
