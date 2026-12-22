(function () {
    'use strict';
    /**
     * Stable identifiers (window.ITGDynamicFormBuilder.ids).
     *
     * Item ids are `<idPrefix>` + 8 hex characters (default `q_1a2b3c4d`), unique within the form and never handed out
     * twice: every id seen in the saved schema, every reserved id (ids of earlier published versions, when the admin
     * page passes them) and every id generated in this session stays taken, even after its question is deleted.
     * Option ids are `opt_` + 6 hex characters, unique within their question and likewise never reused there.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var ITEM_ID_PATTERN = /^[a-z][a-z0-9_]{2,39}$/;
    var MAX_ATTEMPTS = 1000;

    function uniqueId(prefix, length, taken) {
        for (var attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
            var candidate = prefix + NS.util.randomHex(length);
            if (!taken.has(candidate)) {
                taken.add(candidate);
                return candidate;
            }
        }
        throw new Error('Could not generate a unique identifier.');
    }

    /** The registry of item ids for one builder instance. */
    function createItemIds(seedIds, prefix) {
        var taken = new Set();
        (seedIds || []).forEach(function (id) {
            if (typeof id === 'string' && id) taken.add(id);
        });
        var safePrefix = typeof prefix === 'string' && /^[a-z][a-z0-9_]{0,20}$/.test(prefix) ? prefix : 'q_';
        return {
            next: function () {
                return uniqueId(safePrefix, 8, taken);
            },
            reserve: function (id) {
                if (typeof id === 'string' && id) taken.add(id);
            },
            isTaken: function (id) {
                return taken.has(id);
            },
        };
    }

    /** Option ids already used by one question (current and removed during this session). */
    function createOptionIds() {
        var byItem = {};
        function takenFor(itemId) {
            if (!byItem[itemId]) byItem[itemId] = new Set();
            return byItem[itemId];
        }
        return {
            seed: function (itemId, options) {
                var taken = takenFor(itemId);
                (options || []).forEach(function (option) {
                    if (option && typeof option.id === 'string') taken.add(option.id);
                });
            },
            next: function (itemId, options) {
                this.seed(itemId, options);
                return uniqueId('opt_', 6, takenFor(itemId));
            },
        };
    }

    function isValidItemId(id) {
        return typeof id === 'string' && ITEM_ID_PATTERN.test(id);
    }

    NS.ids = {
        createItemIds: createItemIds,
        createOptionIds: createOptionIds,
        isValidItemId: isValidItemId,
    };
})();
