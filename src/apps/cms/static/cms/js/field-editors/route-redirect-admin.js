(function () {
    var config = window.ROUTE_REDIRECT_ADMIN || {};

    function debounce(fn, wait) {
        var timeoutId = null;
        return function () {
            var args = arguments;
            clearTimeout(timeoutId);
            timeoutId = setTimeout(function () {
                fn.apply(null, args);
            }, wait);
        };
    }

    function init() {
        var sourceInput = document.querySelector('[data-role="route-redirect-source"]');
        var destinationInput = document.getElementById('id_destination_path');
        var status = document.getElementById('route-redirect-conflict-status');
        if (!destinationInput || !status || !config.checkUrl) return;

        // Only the newest check may write the status (or the source field): answers can arrive out of order.
        var latestCheck = 0;
        var check = debounce(function () {
            var sourcePath = sourceInput ? sourceInput.value : config.sourcePath;
            var checkId = ++latestCheck;
            if (!sourcePath || !destinationInput.value) {
                status.textContent = 'Choose both a source and destination to check conflicts.';
                return;
            }

            var url = new URL(config.checkUrl, window.location.origin);
            url.searchParams.set('source_path', sourcePath);
            url.searchParams.set('destination_path', destinationInput.value);
            if (config.redirectId) url.searchParams.set('redirect_id', config.redirectId);

            fetch(url.toString(), {credentials: 'same-origin'})
                .then(function (response) { return response.json(); })
                .then(function (result) {
                    if (checkId !== latestCheck) return;
                    // Show the normalised source only for the text that was checked, and only once the admin has
                    // left the field: stripping a trailing slash mid-typing glued the next segment onto the last.
                    var unchanged = sourceInput && sourceInput.value === sourcePath;
                    if (unchanged && document.activeElement !== sourceInput && result.is_valid && result.source_path) {
                        sourceInput.value = result.source_path;
                    }
                    status.textContent = result.message || '';
                    status.dataset.state = result.has_conflict ? 'conflict' : 'available';
                })
                .catch(function () {
                    if (checkId !== latestCheck) return;
                    status.textContent = 'Could not verify route conflicts right now.';
                    status.dataset.state = 'error';
                });
        }, 250);

        if (sourceInput) {
            sourceInput.addEventListener('input', check);
            sourceInput.addEventListener('change', check);  // leaving the field re-checks and shows the normalised path
        }
        destinationInput.addEventListener('change', check);
        check();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
