(function () {
    'use strict';
    /**
     * The builder's question list (window.ITGDynamicFormBuilder.createStore).
     *
     * Holds the ordered `items` of the draft schema (`{"items": [...]}`, section 3 of the dynamic forms contract),
     * creates new items from the field-type metadata (builder_metadata()["field_types"]) and applies the structural
     * edits (add, duplicate, remove, move, change type). Keys the builder does not know are kept untouched.
     */
    var NS = (window.ITGDynamicFormBuilder = window.ITGDynamicFormBuilder || {});
    var LAYOUT_LABELS = {section: 'Untitled section', heading: 'Untitled heading'};
    var UNREADABLE = 'The saved questions could not be read. Saving the builder will replace them.';

    function isLayoutSpec(spec) {
        return Boolean(spec) && spec.category === 'layout';
    }

    function canLink(spec) {
        return Boolean(spec && spec.supports_source && spec.profile_field);
    }

    function parseSchema(raw) {
        if (typeof raw !== 'string' || !raw.trim()) return {items: [], error: ''};
        var data;
        try {
            data = JSON.parse(raw);
        } catch (e) {
            return {items: [], error: UNREADABLE};
        }
        var items = Array.isArray(data) ? data : data && Array.isArray(data.items) ? data.items : null;
        if (!items) return {items: [], error: UNREADABLE};
        return {items: items.filter(NS.util.isPlainObject).map(NS.util.clone), error: ''};
    }

    function createStore(config, textarea) {
        var types = {};
        var typeOrder = [];
        (config.fieldTypes || []).forEach(function (spec) {
            if (!spec || typeof spec.type !== 'string' || types[spec.type]) return;
            types[spec.type] = spec;
            typeOrder.push(spec.type);
        });
        var parsed = parseSchema(textarea ? textarea.value : '');
        var items = parsed.items;
        var itemIds = NS.ids.createItemIds(
            items.map(function (item) { return item.id; }).concat(config.reservedIds || []),
            config.idPrefix
        );
        var optionIds = NS.ids.createOptionIds();
        // Ids of earlier published versions: such a question keeps its export column, so it may only change type
        // within its compatibility group (the registry's export_group), as the server enforces.
        var published = new Set((config.reservedIds || []).filter(function (id) { return typeof id === 'string'; }));

        function specOf(item) {
            return item ? types[item.type] || null : null;
        }

        function ensureShape(item) {
            if (typeof item.id !== 'string' || !item.id) item.id = itemIds.next();
            var spec = specOf(item);
            if (!spec || isLayoutSpec(spec)) return item;
            if (!NS.util.isPlainObject(item.config)) item.config = {};
            if (!NS.util.isPlainObject(item.account)) item.account = {profile_field: null, allow_inline_edit: true};
            if (!NS.util.isPlainObject(item.verification)) item.verification = {mode: 'none', accept_account_verified: true};
            if (!item.source) item.source = 'user_input';
            optionIds.seed(item.id, item.config.options);
            return item;
        }
        items.forEach(ensureShape);

        function defaultConfig(spec, itemId) {
            var result = {};
            (spec.config || []).forEach(function (field) {
                if (field.kind === 'options') result[field.key] = [{id: optionIds.next(itemId, []), label: 'Option 1'}];
                else if (field.default !== undefined && field.default !== null) result[field.key] = NS.util.clone(field.default);
            });
            return result;
        }

        function createItem(typeKey, linked) {
            var spec = types[typeKey];
            var id = itemIds.next();
            if (isLayoutSpec(spec)) return {id: id, type: typeKey, label: LAYOUT_LABELS[typeKey] || '', text: ''};
            var item = {
                id: id, type: typeKey, label: spec.profile_field ? spec.label : 'Untitled question',
                help_text: '', placeholder: '', required: false, default: null, error_message: '',
                config: defaultConfig(spec, id), source: 'user_input',
                account: {profile_field: null, allow_inline_edit: true},
                verification: {mode: 'none', accept_account_verified: true},
            };
            if (linked && canLink(spec)) {
                item.source = 'member_profile';
                item.account.profile_field = spec.profile_field;
            }
            return item;
        }

        function indexOf(id) {
            for (var index = 0; index < items.length; index += 1) if (items[index].id === id) return index;
            return -1;
        }

        /** Whether item `id` may become `typeKey` (always, unless it was published with another export group). */
        function allowsType(id, typeKey) {
            var current = specOf(items[indexOf(id)]);
            var target = types[typeKey];
            if (!published.has(id) || !current || !target || !current.export_group) return true;
            return current.export_group === target.export_group;
        }

        function insertAt(item, index) {
            var at = typeof index === 'number' && index >= 0 && index <= items.length ? index : items.length;
            items.splice(at, 0, item);
            return item;
        }

        return {
            parseError: parsed.error,
            typeOf: function (typeKey) { return types[typeKey] || null; },
            specOf: specOf,
            fieldTypes: function () { return typeOrder.map(function (key) { return types[key]; }); },
            isLayout: function (item) { return isLayoutSpec(specOf(item)); },
            canLink: canLink,
            items: function () { return items; },
            get: function (id) { return items[indexOf(id)] || null; },
            indexOf: indexOf,
            nextOptionId: function (itemId, options) { return optionIds.next(itemId, options); },
            isPublished: function (id) { return published.has(id); },
            allowsType: allowsType,
            serialize: function () { return JSON.stringify({items: items}); },
            /** Add a new item of `typeKey` after `afterId` (or at the end); `linked` prefers the member profile. */
            add: function (typeKey, afterId, linked) {
                if (!types[typeKey]) return null;
                var after = afterId ? indexOf(afterId) : -1;
                return insertAt(createItem(typeKey, linked), after >= 0 ? after + 1 : items.length);
            },
            /** A copy of `id` with a new id (option ids stay: unique per question), after it or at `atIndex`. */
            duplicate: function (id, atIndex) {
                var index = indexOf(id);
                if (index < 0) return null;
                var copy = NS.util.clone(items[index]);
                copy.id = itemIds.next();
                if (copy.config) optionIds.seed(copy.id, copy.config.options);
                return insertAt(copy, typeof atIndex === 'number' ? atIndex : index + 1);
            },
            remove: function (id) {
                var index = indexOf(id);
                if (index < 0) return -1;
                items.splice(index, 1);
                return index;
            },
            /** Move `id` to `toIndex` (its index after the move); returns the new index or -1. */
            move: function (id, toIndex) {
                var from = indexOf(id);
                if (from < 0) return -1;
                var target = Math.max(0, Math.min(items.length - 1, toIndex));
                if (target === from) return from;
                var moved = items.splice(from, 1)[0];
                items.splice(target, 0, moved);
                return target;
            },
            /** Turn a question into another answer type, keeping its wording and (when both have them) its options. */
            changeType: function (id, typeKey) {
                var item = items[indexOf(id)];
                var spec = types[typeKey];
                if (!item || !spec || isLayoutSpec(spec) || isLayoutSpec(specOf(item)) || item.type === typeKey) return false;
                if (!allowsType(id, typeKey)) return false;
                var previousOptions = item.config && Array.isArray(item.config.options) ? item.config.options : null;
                var fresh = defaultConfig(spec, id);
                if (previousOptions && Array.isArray(fresh.options)) fresh.options = previousOptions;
                item.type = typeKey;
                item.config = fresh;
                item.default = null;
                if (!spec.supports_placeholder) item.placeholder = '';
                if (!canLink(spec)) {
                    item.source = 'user_input';
                    item.account.profile_field = null;
                } else if (item.source === 'member_profile') {
                    item.account.profile_field = spec.profile_field;
                }
                if (!spec.supports_verification) item.verification = {mode: 'none', accept_account_verified: true};
                return true;
            },
        };
    }

    NS.createStore = createStore;
    NS.parseSchema = parseSchema;
})();
