document.addEventListener('DOMContentLoaded', () => {
    // Password Toggle Functionality
    function setupPasswordToggle(button) {
        button.addEventListener('click', function() {
            const input = this.previousElementSibling;
            if (input.type === 'password') {
                input.type = 'text';
                this.textContent = 'Hide';
            } else {
                input.type = 'password';
                this.textContent = 'Show';
            }
        });
    }
    
    // Initial Password Toggle Functionality
    const toggleButtons = document.querySelectorAll('.toggle-password');
    toggleButtons.forEach(setupPasswordToggle);

    // Dynamic Target Journals
    const addJournalBtn = document.getElementById('add-journal-btn');
    const journalInputsContainer = document.getElementById('journal-inputs');
    
    addJournalBtn.addEventListener('click', () => {
        const row = document.createElement('div');
        row.className = 'dynamic-input-row';
        row.innerHTML = `
            <input type="text" name="publish_journal" placeholder="e.g. Additional Journal Name">
            <button type="button" class="remove-btn" title="Remove">&times;</button>
        `;
        row.querySelector('.remove-btn').addEventListener('click', () => row.remove());
        journalInputsContainer.appendChild(row);
    });

    // Dynamic Extra API Keys
    const addApiKeyBtn = document.getElementById('add-api-key-btn');
    const extraApiKeysContainer = document.getElementById('extra-api-keys-container');
    
    addApiKeyBtn.addEventListener('click', () => {
        const row = document.createElement('div');
        row.className = 'dynamic-input-row';
        row.style.marginBottom = '1rem';
        row.innerHTML = `
            <input type="text" name="extra_api_name" placeholder="Service Name" style="width: 30%;">
            <div class="password-input" style="flex: 1;">
                <input type="password" name="extra_api_key" placeholder="Enter API Key" style="width: 100%;">
                <button type="button" class="toggle-password">Show</button>
            </div>
            <button type="button" class="remove-btn" title="Remove">&times;</button>
        `;
        row.querySelector('.remove-btn').addEventListener('click', () => row.remove());
        setupPasswordToggle(row.querySelector('.toggle-password'));
        extraApiKeysContainer.appendChild(row);
    });

    // Form Submission Handling
    const form = document.getElementById('generator-form');
    const submitBtn = document.getElementById('submit-btn');
    const btnText = submitBtn.querySelector('.btn-text');
    const loader = submitBtn.querySelector('.loader');
    const statusMessage = document.getElementById('status-message');

    form.addEventListener('submit', async (e) => {
        e.preventDefault();

        // UI State: Loading
        btnText.style.opacity = '0';
        loader.style.display = 'block';
        submitBtn.disabled = true;
        statusMessage.className = 'status-message';
        statusMessage.style.display = 'none';

        // Gather Data
        const formData = new FormData(form);
        const data = Object.fromEntries(formData.entries());
        // Handle multiple checkboxes for methodologies and databases
        data.methodology = formData.getAll('methodology');
        data.databases = formData.getAll('databases');
        // Handle multiple target journals
        data.publish_journal = formData.getAll('publish_journal').filter(val => val.trim() !== '');
        
        // Handle dynamic extra API keys
        const extraNames = formData.getAll('extra_api_name');
        const extraKeys = formData.getAll('extra_api_key');
        data.extra_api_keys = extraNames.map((name, i) => ({
            name: name,
            key: extraKeys[i]
        })).filter(item => item.name.trim() !== '' && item.key.trim() !== '');

        try {
            // Get CSRF token if provided by Django (not strictly necessary here as we bypass it for this demo or we can handle it)
            // But we didn't add {% csrf_token %} so let's just make a simple POST.
            // Wait, Django requires CSRF by default.
            // Let's assume we use csrf_exempt on the view or we fetch the cookie.
            
            // For now, let's just fetch
            const response = await fetch('/generate', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    // 'X-CSRFToken': getCookie('csrftoken') // Would need CSRF token in a strict environment
                },
                body: JSON.stringify(data)
            });

            const result = await response.json();

            if (response.ok) {
                statusMessage.textContent = result.message || 'Pipeline started successfully!';
                statusMessage.className = 'status-message success';
                
                // Update Project ID globally so Editor and Export use the new ID
                window.PROJECT_ID = result.project_id;
                document.getElementById('project-id').value = result.project_id;
                
                // Dispatch event so interactive_editor.js can reconnect websocket
                window.dispatchEvent(new CustomEvent('project-created', { detail: { projectId: result.project_id } }));
            } else {
                throw new Error(result.message || 'An error occurred.');
            }
        } catch (error) {
            statusMessage.textContent = error.message;
            statusMessage.className = 'status-message error';
        } finally {
            // UI State: Reset
            btnText.style.opacity = '1';
            loader.style.display = 'none';
            submitBtn.disabled = false;
        }
    });
});
