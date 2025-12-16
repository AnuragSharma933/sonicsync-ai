document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('uploadForm');
    const loadingState = document.getElementById('loadingState');
    const resultsState = document.getElementById('resultsState');
    const processBtn = document.getElementById('processBtn');

    // UI Helpers: Google Style Interactions
    const setupDropZone = (inputId, zoneId, textId, iconId) => {
        const input = document.getElementById(inputId);
        const zone = document.getElementById(zoneId);
        const text = document.getElementById(textId);
        const icon = document.getElementById(iconId);

        // Click Trigger
        input.addEventListener('change', (e) => {
            if (e.target.files.length > 0) {
                // Active State (Google Blue)
                zone.classList.add('active');
                zone.style.borderColor = '#1A73E8';
                zone.style.backgroundColor = '#E8F0FE';
                
                // Update Text
                text.textContent = e.target.files[0].name;
                text.style.color = '#1A73E8';
                
                // Update Icon to "Check"
                icon.textContent = 'check_circle'; // Material Icon name
                icon.classList.add('text-google-blue');
            }
        });

        // Drag & Drop Simulation (Visuals only for now)
        zone.addEventListener('dragover', (e) => {
            e.preventDefault();
            zone.style.borderColor = '#1A73E8';
            zone.style.backgroundColor = '#f1f3f4';
        });

        zone.addEventListener('dragleave', (e) => {
            e.preventDefault();
            if(!input.files.length) {
                zone.style.borderColor = '#dadce0';
                zone.style.backgroundColor = '#f8f9fa';
            }
        });
    };

    setupDropZone('voiceInput', 'voiceZone', 'voiceText', 'voiceIcon');
    setupDropZone('beatInput', 'beatZone', 'beatText', 'beatIcon');

    // Submit Logic
    form.addEventListener('submit', async (e) => {
        e.preventDefault();

        // 1. Switch Views
        form.classList.add('hidden');
        loadingState.classList.remove('hidden');
        loadingState.classList.add('flex');

        const formData = new FormData(form);

        try {
            const response = await fetch('/mix', {
                method: 'POST',
                body: formData
            });

            const data = await response.json();

            if (!response.ok) throw new Error(data.error);

            // 2. Show Results
            loadingState.classList.add('hidden');
            loadingState.classList.remove('flex');
            resultsState.classList.remove('hidden');

            document.getElementById('audioMix').src = data.mix_url;
            document.getElementById('dlMix').href = data.mix_url;
            
            document.getElementById('audioBacking').src = data.backing_url;
            document.getElementById('dlBacking').href = data.backing_url;

        } catch (error) {
            alert("System Error: " + error.message);
            location.reload();
        }
    });
});