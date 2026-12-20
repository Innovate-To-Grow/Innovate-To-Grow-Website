(function () {
    'use strict';
    /**
     * Plain-text and link rules for admin-authored form text (window.ITGDynamicFormBuilder.textRules), mirroring the
     * server (services/schema/common/plain_text.py) with the same messages: every string of a form is plain text, so
     * markup, script links and control characters are refused instead of escaped. The server stays authoritative
     * (it also runs the CMS safe-URL check on links).
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var MARKUP = /<\s*[a-zA-Z!/?]/;
    var SCRIPT_SCHEME = /(?:java|vb)script\s*:/i;
    // C0/C1 controls except tab, line feed and carriage return, DEL, and bidirectional override/isolate marks.
    var CONTROL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/;
    var MESSAGES = {
        markup: 'HTML is not allowed here; use plain text.',
        script: 'Script links (javascript:) are not allowed.',
        control: 'Remove control characters from this text.',
    };
    var LIMITS = {label: 300, help_text: 2000, placeholder: 200, error_message: 300, text: 2000};

    /** The server's message for text that is not plain text, or '' when the text is fine. */
    function plainTextError(value) {
        if (typeof value !== 'string' || !value) return '';
        if (CONTROL.test(value)) return MESSAGES.control;
        if (MARKUP.test(value)) return MESSAGES.markup;
        if (SCRIPT_SCHEME.test(value)) return MESSAGES.script;
        return '';
    }

    /** "<label>: <message>" unless the message already names the setting (the server's prefix rule). */
    function labelled(label, message) {
        return message.indexOf(label) === 0 ? message : label + ': ' + message;
    }

    /** A link setting (clean_link): '' when blank or acceptable, else the server's message. */
    function linkError(value, label, maxLength) {
        var link = typeof value === 'string' ? value.trim() : '';
        if (!link) return '';
        if (link.length > (maxLength || 2000)) return label + ' must be at most ' + (maxLength || 2000) + ' characters.';
        if (CONTROL.test(link) || /\s/.test(link) || /[<>]/.test(link)) {
            return label + ' must not contain spaces, markup or control characters.';
        }
        if (link.charAt(0) === '/') {
            return /^\/[/\\]/.test(link) ? label + ' must be a path on this site (starting with a single /) or an https:// URL.' : '';
        }
        if (SCRIPT_SCHEME.test(link)) return labelled(label, MESSAGES.script);
        if (!/^https?:\/\/[^/?#\\]+/i.test(link) || link.indexOf('\\') >= 0) {
            return label + ' must be a path on this site (starting with /) or an http:// or https:// URL.';
        }
        return '';
    }

    /** Check the item's text `keys` (names = their labels): plain text first, then the length limit. */
    function checkTexts(item, keys, names, errors) {
        keys.forEach(function (key) {
            var value = item[key];
            if (typeof value !== 'string') return;
            var problem = plainTextError(value);
            if (problem) errors.push(labelled(names[key], problem));
            else if (value.length > LIMITS[key]) errors.push(names[key] + ' must be at most ' + LIMITS[key] + ' characters.');
        });
    }

    NS.textRules = {
        plainTextError: plainTextError,
        linkError: linkError,
        labelled: labelled,
        checkTexts: checkTexts,
        LIMITS: LIMITS,
        MESSAGES: MESSAGES,
    };
})();
