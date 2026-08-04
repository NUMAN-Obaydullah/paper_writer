import { Editor } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import { BubbleMenu } from '@tiptap/extension-bubble-menu';
import { CitationExtension, MathExtension } from './editor_extensions.js';

// The project to display. Resolution order: ?project= in the URL (so a run is
// linkable), then the hidden input, then the first project the API knows about.
const urlProjectId = new URLSearchParams(window.location.search).get('project');
let projectId = urlProjectId
    || window.PROJECT_ID
    || (document.getElementById('project-id') ? document.getElementById('project-id').value : null);

// Authoritative client-side copy of the project's sections, ordered. The editor
// document is rendered from this — a section arriving over the WebSocket patches
// one entry instead of replacing the whole draft.
let sections = [];

// True once the user has typed. While dirty we never re-render, because doing so
// would silently discard their edits; finished sections queue up behind the
// "Reload draft" button instead.
let editorDirty = false;
let pendingSections = 0;
let applyingProgrammaticUpdate = false;

// Setup bubble menu dynamically
const bubbleMenuEl = document.createElement('div');
bubbleMenuEl.innerHTML = `
    <button id="rewrite-btn" style="background: #8b5cf6; color: white; border: none; padding: 6px 12px; border-radius: 4px; cursor: pointer; font-size: 14px; font-weight: bold; display: flex; align-items: center; gap: 4px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
        ✨ Rewrite
    </button>
`;
document.body.appendChild(bubbleMenuEl);

// Initialize the TipTap Editor
const editor = new Editor({
  element: document.querySelector('#editor-container'),
  extensions: [
    StarterKit,
    MathExtension,
    BubbleMenu.configure({
        element: bubbleMenuEl,
    }),
    CitationExtension.configure({
      suggestion: {
        // Fetches this project's scraped papers; each item's `id` is the BibTeX
        // cite key, which is what gets serialised into the text as [@key].
        items: async ({ query }) => {
          const response = await fetch(`/api/projects/${projectId}/citations/?q=${query}`);
          return response.json(); // Returns [{ id: 'arxiv_2010_11929', label: 'An Image is Worth...' }]
        },
        // ... suggestion UI rendering logic omitted for brevity ...
      }
    })
  ],
  content: '<p>Loading project…</p>',
});

editor.on('update', () => {
  if (!applyingProgrammaticUpdate) editorDirty = true;
});

// ---------------------------------------------------------
// Rendering the section list into the editor
// ---------------------------------------------------------

function escapeHtml(value) {
    return String(value)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

function sectionToHtml(section) {
    const heading = `<h2>${escapeHtml(section.topic)}</h2>`;
    const body = (section.content || '').trim();

    if (!body) {
        return `${heading}<p><em>Not drafted yet…</em></p>`;
    }

    // Section content is LaTeX/Markdown source destined for main.tex, so it is
    // escaped and shown verbatim rather than interpreted as HTML.
    const paragraphs = body
        .split(/\n{2,}/)
        .map(para => `<p>${escapeHtml(para).replace(/\n/g, '<br>')}</p>`)
        .join('');

    return `${heading}${paragraphs}`;
}

function renderDocument() {
    const html = sections.length
        ? sections.map(sectionToHtml).join('')
        : '<p><em>No sections yet. Start a generation above.</em></p>';

    applyingProgrammaticUpdate = true;
    editor.commands.setContent(html);
    applyingProgrammaticUpdate = false;

    editorDirty = false;
    pendingSections = 0;
    updateReloadButton();
}

function setStatus(text) {
    const statusEl = document.getElementById('editor-status');
    if (statusEl) statusEl.textContent = text;
}

function updateReloadButton() {
    const btn = document.getElementById('reload-draft-btn');
    if (!btn) return;
    btn.style.display = pendingSections > 0 ? 'inline-block' : 'none';
    btn.textContent = `Reload draft (${pendingSections} new)`;
}

function updateScoreDisplay() {
    const scoreDisplay = document.getElementById('rigor-score-display');
    if (!scoreDisplay) return;

    const scored = sections.filter(s => typeof s.score === 'number');
    if (!scored.length) {
        scoreDisplay.textContent = '--';
        return;
    }

    const mean = Math.round(scored.reduce((sum, s) => sum + s.score, 0) / scored.length);
    scoreDisplay.textContent = mean;

    let color;
    if (mean >= 80) color = 'var(--success)';
    else if (mean >= 50) color = 'orange';
    else color = 'var(--error)';

    scoreDisplay.style.borderColor = color;
    scoreDisplay.style.color = color;
}

/** Applies a finished section without disturbing the rest of the draft. */
function applySection(payload) {
    const existing = sections.find(s => s.id === payload.section_id);
    if (existing) {
        existing.content = payload.content;
        existing.score = payload.score;
    } else {
        sections.push({
            id: payload.section_id,
            topic: payload.topic || 'Untitled Section',
            content: payload.content,
            score: payload.score,
            order: typeof payload.order === 'number' ? payload.order : sections.length,
        });
        sections.sort((a, b) => a.order - b.order);
    }

    updateScoreDisplay();

    if (editorDirty) {
        // The user is mid-edit. Keep their work and let them pull the new
        // section in when they are ready.
        pendingSections += 1;
        updateReloadButton();
        setStatus('A section finished while you were editing — click "Reload draft" to pull it in.');
    } else {
        renderDocument();
    }
}

// ---------------------------------------------------------
// Loading persisted project state
// ---------------------------------------------------------

async function loadProject(id) {
    if (!id) {
        setStatus('No project selected.');
        return;
    }

    try {
        const response = await fetch(`/api/projects/${id}/`);
        if (!response.ok) throw new Error(`Project ${id} not found`);

        const data = await response.json();
        sections = data.sections;
        renderDocument();
        updateScoreDisplay();

        const ing = data.ingestion;
        setStatus(
            `${data.project.title} — ${ing.sections_drafted}/${ing.sections_total} sections drafted, ` +
            `${ing.papers_parsed}/${ing.papers_total} papers parsed (${ing.chunks} chunks indexed).`
        );
    } catch (error) {
        setStatus(`Could not load project: ${error.message}`);
    }
}

async function populateProjectPicker() {
    const picker = document.getElementById('project-picker');
    if (!picker) return;

    try {
        const response = await fetch('/api/projects/');
        const projects = await response.json();

        picker.innerHTML = projects.length
            ? projects.map(p =>
                `<option value="${p.id}">${escapeHtml(p.title)} (${p.drafted_count}/${p.section_count} drafted)</option>`
              ).join('')
            : '<option value="">No projects yet</option>';

        // Fall back to the most recent project when nothing was requested.
        if (!projectId && projects.length) projectId = String(projects[0].id);
        if (projectId) picker.value = projectId;
    } catch (error) {
        picker.innerHTML = '<option value="">Could not load projects</option>';
    }
}

function switchProject(id) {
    projectId = String(id);
    const hidden = document.getElementById('project-id');
    if (hidden) hidden.value = projectId;
    window.PROJECT_ID = projectId;

    connectWebSocket(projectId);
    loadProject(projectId);
}

// ---------------------------------------------------------
// WebSocket
// ---------------------------------------------------------

const wsScheme = window.location.protocol === "https:" ? "wss" : "ws";
let chatSocket = null;

function connectWebSocket(id) {
    if (chatSocket) chatSocket.close();
    chatSocket = new WebSocket(`${wsScheme}://${window.location.host}/ws/editor/${id}/`);
    chatSocket.onmessage = function(e) {
      const payload = JSON.parse(e.data);
      if (payload.type === 'section_complete') {
        applySection(payload.data);
      } else if (payload.type === 'status') {
        // Status goes to the status line, never into the document — writing it
        // into the editor used to wipe every section drafted so far.
        setStatus(payload.data.text);
      } else if (payload.type === 'error') {
        setStatus(payload.data.text);
      } else if (payload.type === 'chat_response') {
        const chatLog = document.getElementById('chat-log');
        if (chatLog) {
            chatLog.innerHTML += `<div style="margin-bottom: 0.5rem;"><strong style="color: #06b6d4;">Assistant:</strong> ${payload.data.response}</div>`;
            chatLog.scrollTop = chatLog.scrollHeight;
        }
      } else if (payload.type === 'rewrite_complete') {
        if (window.lastSelection) {
            editor.commands.insertContentAt({from: window.lastSelection.from, to: window.lastSelection.to}, payload.data.rewritten);
            window.lastSelection = null;
        } else {
            alert("Rewritten text: " + payload.data.rewritten);
        }
      }
    };
}

// Initial boot: pick a project, then restore whatever the pipeline has produced.
(async () => {
    await populateProjectPicker();
    if (projectId) {
        connectWebSocket(projectId);
        await loadProject(projectId);
    } else {
        renderDocument();
    }
})();

document.getElementById('project-picker')?.addEventListener('change', (e) => {
    if (e.target.value) switchProject(e.target.value);
});

document.getElementById('reload-draft-btn')?.addEventListener('click', () => {
    renderDocument();
    setStatus('Draft reloaded.');
});

window.addEventListener('project-created', async (e) => {
    projectId = String(e.detail.projectId);
    sections = [];
    connectWebSocket(projectId);
    await populateProjectPicker();
    const picker = document.getElementById('project-picker');
    if (picker) picker.value = projectId;
    await loadProject(projectId);
});

// Helper function to get CSRF token (if needed)
function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

const exportBtn = document.getElementById('export-zip-btn');
if (exportBtn) {
    exportBtn.addEventListener('click', async () => {
        // Show spinner state
        exportBtn.innerText = "Bundling LaTeX...";

        try {
            const response = await fetch(`/api/projects/${projectId}/export/`, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': getCookie('csrftoken') || '',
                    'Content-Type': 'application/json'
                }
            });

            const data = await response.json();

            if (data.status === 'success') {
                // Surface citation health before downloading: an unresolved marker
                // means a claim in the PDF has no reference behind it.
                if (data.citations) {
                    setStatus(`Export complete. Citations: ${data.citations.summary}`);
                    if (!data.citations.ok) {
                        alert(
                            "Export succeeded, but some citations could not be resolved:\n\n" +
                            data.citations.summary +
                            "\n\nThese markers are left verbatim in main.tex so you can fix them."
                        );
                    }
                }
                // Automatically trigger browser download for the .zip file
                window.location.href = data.download_url;
                exportBtn.innerText = "Export to Overleaf (.zip)";
            } else {
                alert("Export failed: " + data.message);
                exportBtn.innerText = "Export to Overleaf (.zip)";
            }
        } catch (error) {
            console.error("Export error:", error);
            alert("Export failed due to a network error.");
            exportBtn.innerText = "Export to Overleaf (.zip)";
        }
    });
}

// ---------------------------------------------------------
// Highlight-to-Rewrite Event
// ---------------------------------------------------------
document.getElementById('rewrite-btn')?.addEventListener('click', () => {
    const { from, to } = editor.state.selection;
    const text = editor.state.doc.textBetween(from, to, ' ');
    if (!text) return;

    const instruction = prompt("How would you like to rewrite this? (e.g., 'Make it more formal', 'Add a citation')");
    if (!instruction) return;

    if (chatSocket && chatSocket.readyState === WebSocket.OPEN) {
        chatSocket.send(JSON.stringify({
            type: 'rewrite_request',
            text: text,
            instruction: instruction
        }));
        // Store selection to dynamically replace later
        window.lastSelection = { from, to };
    }
});

// ---------------------------------------------------------
// Proactive Chat Assistant Event
// ---------------------------------------------------------
const chatInput = document.getElementById('chat-input');
const chatSendBtn = document.getElementById('chat-send-btn');
const chatLog = document.getElementById('chat-log');

function sendChatMessage() {
    const text = chatInput.value.trim();
    if (!text) return;

    // Add user message to log
    chatLog.innerHTML += `<div style="margin-bottom: 0.5rem; text-align: right;"><span style="background: rgba(255,255,255,0.1); padding: 4px 8px; border-radius: 4px; display: inline-block;">${text}</span></div>`;
    chatInput.value = '';
    chatLog.scrollTop = chatLog.scrollHeight;

    if (chatSocket && chatSocket.readyState === WebSocket.OPEN) {
        chatSocket.send(JSON.stringify({
            type: 'chat_message',
            text: text
        }));
    }
}

if (chatSendBtn) {
    chatSendBtn.addEventListener('click', sendChatMessage);
    chatInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') sendChatMessage();
    });
}
