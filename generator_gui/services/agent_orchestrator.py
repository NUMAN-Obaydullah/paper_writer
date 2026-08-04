import os
from textwrap import dedent
from crewai import Agent, Task, Crew, Process
from langchain.tools import tool
from langchain_community.llms import Ollama

from generator_gui.services.citations import CITATION_INSTRUCTION

# 1. Initialize the local LLM via Ollama
# Assuming Ollama is running on its default local port
local_llm = Ollama(model="llama3")

# ---------------------------------------------------------
# 1. CUSTOM TOOLS (Hooking into your Django Services)
# ---------------------------------------------------------

@tool
def check_papers_with_code(arxiv_id: str) -> str:
    """
    Queries the PapersWithCode API to get quantitative metrics (mAP, F1)
    and hardware constraints for a specific paper.
    """
    from generator_gui.services.data_ingestion import polite_request

    try:
        response = polite_request(f"https://paperswithcode.com/api/v1/papers/arxiv:{arxiv_id}/")
        if response.status_code == 200:
            data = response.json()
            repo = data.get('repository_url', 'No repo available')
            tasks = ', '.join([t.get('name', '') for t in data.get('tasks', [])]) or 'No tasks listed'
            return f"Paper arXiv:{arxiv_id} — Repo: {repo} | Tasks: {tasks}"
        else:
            return f"PapersWithCode returned status {response.status_code} for arXiv:{arxiv_id}."
    except Exception as e:
        return f"Error querying PapersWithCode for {arxiv_id}: {str(e)}"


def _build_project_tools(project_id: int) -> list:
    """
    Builds the researcher's toolset bound to a single ReviewProject.

    The RAG tool is created per crew rather than once at import time because the
    vector search must be scoped to the project being drafted — a module-level
    tool has nowhere to carry that id, which is how every project ended up being
    drafted from project 1's literature.
    """

    @tool
    def fetch_vector_chunks(query: str) -> str:
        """
        Fetches the most relevant chunks from the pgvector database containing
        parsed paper content (Methodology, limitations, datasets). Every chunk is
        labelled with the 'Cite key' you must use when citing that paper.
        """
        from generator_gui.services.embeddings import get_local_embedding
        from generator_gui.services.rag_search import search_paper_chunks

        # Generate embedding for the query text
        query_embedding = get_local_embedding(query)

        results = search_paper_chunks(query_embedding, project_id=project_id, top_k=5)

        if not results.strip():
            return "No relevant chunks found in the database for this query."
        return results

    return [fetch_vector_chunks, check_papers_with_code]

# ---------------------------------------------------------
# 2. DEFINING THE AGENTS
# ---------------------------------------------------------

def _build_agents(project_id: int) -> dict:
    """
    Instantiates the four agents for one project.

    Built per crew (not at module import) so the researcher's RAG tool closes
    over the correct project_id, and so concurrent crews never share mutable
    agent state.
    """

    researcher = Agent(
        role="Senior Computer Science Researcher",
        goal="Extract exact architectural innovations, datasets, and hardware bottlenecks from the literature.",
        backstory=dedent("""
            You are a meticulous CS researcher. You do not care about generic summaries.
            You care about specific loss functions, dataset names, model parameters,
            and explicitly stated limitations regarding computational complexity or bias.
            You always record the 'Cite key' printed with each retrieved chunk, because
            downstream agents cannot attribute a finding without it.
        """),
        verbose=True,
        tools=_build_project_tools(project_id),
        allow_delegation=False,
        llm=local_llm,
        max_iter=25,
        max_execution_time=3600
    )

    synthesizer = Agent(
        role="Literature Synthesizer",
        goal="Identify contradictions, gaps, and categorize innovations into a structured taxonomy.",
        backstory=dedent("""
            You are an expert at finding the 'story' in the data. You look at 40 papers
            and group them into distinct methodological approaches. You identify where
            Paper B solved the limitation mentioned in Paper A. Every claim you carry
            forward keeps the cite key of the paper it came from attached to it.
        """),
        verbose=True,
        allow_delegation=False,
        llm=local_llm,
        max_iter=25,
        max_execution_time=3600
    )

    writer = Agent(
        role="Academic CS Drafter",
        goal="Draft highly technical, academically rigorous text with accurate LaTeX formatting and resolvable citations.",
        backstory=dedent(f"""
            You write at a PhD level. You strictly avoid words like 'delve', 'tapestry',
            or 'furthermore'. You rely heavily on concrete data. You always format math
            in LaTeX.

            Citation rules, which you never break:
            {CITATION_INSTRUCTION}
        """),
        verbose=True,
        allow_delegation=False,
        llm=local_llm,
        max_iter=25,
        max_execution_time=3600
    )

    critique = Agent(
        role="Peer Reviewer (Critique Agent)",
        goal="Evaluate drafts against a strict academic rubric and force rewrites if quality is poor.",
        backstory=dedent("""
            You are 'Reviewer 2'—harsh but fair. You check for:
            1. AI-isms and generic fluff.
            2. Missing citations for bold claims.
            3. Lack of quantitative data (e.g., saying 'it was faster' instead of 'it reduced inference time by 20ms').
            4. Citation format: every citation must be [@cite_key] taken from the retrieved
               context. A numeric citation such as [1], or a key that was never retrieved,
               is a fabricated source — the single worst defect a draft can have. Cap the
               score at 40 if you find one.
        """),
        verbose=True,
        allow_delegation=True, # Crucial: Allows this agent to send work back to the writer
        llm=local_llm,
        max_iter=25,
        max_execution_time=3600
    )

    return {
        "researcher": researcher,
        "synthesizer": synthesizer,
        "writer": writer,
        "critique": critique,
    }

# ---------------------------------------------------------
# 3. DEFINING THE TASKS
# ---------------------------------------------------------

def create_section_workflow(section_topic: str, relevant_paper_ids: list, project_id: int):
    """
    Generates a Crew execution for a single section of the paper.

    project_id scopes the researcher's RAG search to this project's literature.
    """
    agents = _build_agents(project_id)

    extract_task = Task(
        description=dedent(f"""
            Extract data regarding {section_topic} for papers: {relevant_paper_ids}.
            Find specific metrics and limitations.

            For every paper you report, copy the 'Cite key' value verbatim from the
            retrieved chunk. A finding without its cite key is unusable downstream.
        """),
        expected_output=(
            "A structured JSON list where each entry has: cite_key, title, architecture, "
            "dataset, quantitative_results, limitations."
        ),
        agent=agents["researcher"]
    )

    synthesize_task = Task(
        description=dedent("""
            Cross-reference the extracted data. Create a taxonomy tree identifying the
            main approaches and current research gaps.

            Every node, claim and gap must list the cite_key values it is derived from,
            so the writer can attribute each statement.
        """),
        expected_output=(
            "A bulleted taxonomy where each bullet ends with its supporting cite keys, "
            "plus a list of 3 unresolved research gaps with their cite keys."
        ),
        agent=agents["synthesizer"]
    )

    draft_task = Task(
        description=dedent(f"""
            Write the '{section_topic}' section of the review paper based ONLY on the
            synthesizer's taxonomy.

            {CITATION_INSTRUCTION}
        """),
        expected_output=(
            "A 500-800 word academic section in Markdown with LaTeX math and inline "
            "[@cite_key] citations drawn from the taxonomy."
        ),
        agent=agents["writer"]
    )

    critique_task = Task(
        description=dedent("""
            Review the drafted section. Score it out of 100 based on citation density,
            lack of AI-isms, and quantitative depth.

            Verify every citation is in [@cite_key] form and that each key appeared in
            the researcher's extraction. Numeric citations like [1] or unknown keys are
            fabricated sources: cap the score at 40 and send the draft back to the writer.

            If the score is below 80, explicitly detail what needs fixing.
        """),
        expected_output="A JSON object containing: {'score': int, 'feedback': str, 'approved_text': str}",
        agent=agents["critique"]
    )

    # Assemble the Crew
    section_crew = Crew(
        agents=[agents["researcher"], agents["synthesizer"], agents["writer"], agents["critique"]],
        tasks=[extract_task, synthesize_task, draft_task, critique_task],
        process=Process.sequential, # Tasks run in order
        verbose=True
    )

    return section_crew

# ---------------------------------------------------------
# 4. MICRO-AGENTS (Fast, synchronous, for UI tasks)
# ---------------------------------------------------------

def rewrite_snippet(text: str, instruction: str) -> str:
    """Uses the LLM directly to rewrite a snippet of text."""
    prompt = (
        f"Rewrite the following academic text according to this instruction: '{instruction}'.\n\n"
        f"Text: {text}\n\n"
        f"Preserve every [@cite_key] citation marker exactly as written, and do not "
        f"introduce new ones.\n\n"
        f"Output ONLY the rewritten text, nothing else. Do not wrap in quotes or markdown "
        f"blocks unless it is LaTeX."
    )
    response = local_llm.invoke(prompt)
    return response.strip()

def answer_chat_question(project_id: int, question: str) -> str:
    """Uses Ollama with RAG context to answer a chat question."""
    from generator_gui.services.embeddings import get_local_embedding
    from generator_gui.services.rag_search import search_paper_chunks

    query_embedding = get_local_embedding(question)
    # Get top chunks from pgvector
    context = search_paper_chunks(query_embedding, project_id=project_id, top_k=3)

    prompt = f"You are an academic assistant helping the user write a paper. Answer their question based on the following context from the literature. Be concise.\n\nContext:\n{context}\n\nQuestion: {question}\n\nAnswer:"
    response = local_llm.invoke(prompt)
    return response.strip()

# ---------------------------------------------------------
# 5. EXECUTION (Triggered by Celery)
# ---------------------------------------------------------
# Note: Execution will be handled by Celery tasks integrating with this module.
