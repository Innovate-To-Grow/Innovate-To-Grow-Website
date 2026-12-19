(function () {
    'use strict';
    /**
     * Unsaved-change protection (window.ITGDynamicFormBuilder.dirty).
     *
     * The page is dirty when the builder's schema differs from what was loaded, or when any named Django input of
     * the admin form (title, settings, access, ...) differs from its value at load. While dirty, leaving the page
     * asks for confirmation (beforeunload); submitting the admin form clears the guard. A page that re-renders a
     * failed save (config.unsaved) stays dirty until it is submitted again. Changes to Django inputs
     * also refresh validation (access mode affects member-profile questions) and the live preview.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var SKIPPED_TYPES = {submit: true, button: true, reset: true, image: true};

    function isTracked(app, control) {
        if (!control.name || control.disabled || control.name === 'csrfmiddlewaretoken') return false;
        if (control === app.textarea || app.root.contains(control)) return false;
        return !SKIPPED_TYPES[(control.type || '').toLowerCase()];
    }

    function controlValue(control) {
        var type = (control.type || '').toLowerCase();
        if (type === 'checkbox' || type === 'radio') return [control.value, control.checked];
        if (type === 'file') return Array.prototype.map.call(control.files || [], function (file) { return file.name; });
        if (control.tagName === 'SELECT' && control.multiple) {
            return Array.prototype.filter.call(control.options, function (option) { return option.selected; }).map(function (option) {
                return option.value;
            });
        }
        return control.value;
    }

    /** A comparable snapshot of the admin form's own inputs (the builder's schema is compared separately). */
    function signature(app, form) {
        if (!form) return '';
        var parts = [];
        Array.prototype.forEach.call(form.elements, function (control) {
            if (isTracked(app, control)) parts.push([control.name, controlValue(control)]);
        });
        return JSON.stringify(parts);
    }

    function update(app) {
        var state = app.dirtyState;
        if (!state) return false;
        var dirty = state.unsaved || app.store.serialize() !== state.initialSchema || signature(app, state.form) !== state.initialFields;
        if (dirty !== state.dirty) {
            state.dirty = dirty;
            app.root.classList.toggle('is-dirty', dirty);
            var indicator = app.root.querySelector('[data-df-dirty-indicator]');
            if (indicator) indicator.textContent = dirty ? 'Unsaved changes' : '';
        }
        return dirty;
    }

    function attach(app) {
        var form = (app.textarea && app.textarea.form) || app.root.closest('form');
        // config.unsaved: the page re-renders a save that failed validation, so what it shows is not saved yet.
        var state = {form: form, dirty: false, submitting: false, unsaved: app.config.unsaved === true,
            initialSchema: app.store.serialize(), initialFields: ''};
        app.dirtyState = state;
        state.initialFields = signature(app, form);
        update(app);

        app.listen(window, 'beforeunload', function (event) {
            if (!state.dirty || state.submitting) return undefined;
            event.preventDefault();
            event.returnValue = '';
            return '';
        });
        if (!form) return;
        function onFieldChange(event) {
            var control = event.target;
            if (!control || !isTracked(app, control)) return;
            update(app);
            app.settingsChanged(control);
        }
        app.listen(form, 'input', onFieldChange);
        app.listen(form, 'change', onFieldChange);
        app.listen(form, 'submit', function (event) {
            state.submitting = true;
            // Another handler may cancel the submit (a confirmation, validation): keep guarding then.
            setTimeout(function () {
                if (event.defaultPrevented) state.submitting = false;
            }, 0);
        });
    }

    function isDirty(app) {
        return Boolean(app && app.dirtyState && app.dirtyState.dirty && !app.dirtyState.submitting);
    }

    NS.dirty = {attach: attach, update: update, isDirty: isDirty, signature: signature};
})();
