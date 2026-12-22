// A subset of builder_metadata()["field_types"] (src/apps/dynamic_forms/services/schema/registry/metadata.py), in the
// same shape, for the dynamic form builder tests.

const cfg = (key: string, label: string, kind: string, extra: Record<string, unknown> = {}) =>
  ({key, label, kind, default: null, required: false, help: '', ...extra});

const question = (type: string, label: string, category: string, extra: Record<string, unknown> = {}) => ({
  type, label, category, description: `${label} question.`, has_answer: true, supports_placeholder: false,
  supports_default: false, default_kind: null, supports_source: false, profile_field: null, supports_verification: false,
  layout_fields: [], required_layout_fields: [], config: [], ...extra,
});

const layout = (type: string, label: string, fields: string[], required: string[]) => ({
  ...question(type, label, 'layout'), has_answer: false, layout_fields: fields, required_layout_fields: required,
});

const optionsKey = cfg('options', 'Options', 'options', {default: [], required: true, max_items: 100});

/** A subset of builder_metadata()["field_types"] (services/schema/registry/metadata.py), same shape. */
export const FIELD_TYPES = [
  question('short_text', 'Short answer', 'text', {
    export_group: 'text', category_label: 'Text and identity', supports_placeholder: true, supports_default: true, default_kind: 'text',
    config: [
      cfg('min_length', 'Minimum length', 'int', {min: 0, max: 500}),
      cfg('max_length', 'Maximum length', 'int', {default: 300, min: 1, max: 500}),
      cfg('pattern', 'Allowed characters', 'select', {choices: [{value: null, label: 'Any text'}, {value: 'digits', label: 'Digits only'}]}),
    ],
  }),
  question('first_name', 'First name', 'text', {
    export_group: 'text', supports_placeholder: true, supports_source: true, profile_field: 'first_name',
    config: [cfg('max_length', 'Maximum length', 'int', {default: 150, min: 1, max: 255})],
  }),
  question('email', 'Email', 'text', {
    export_group: 'email', supports_placeholder: true, supports_source: true, profile_field: 'email', supports_verification: true,
    config: [cfg('allowed_domains', 'Allowed email domains', 'domains', {default: [], max_items: 20})],
  }),
  question('number', 'Number', 'choice', {
    export_group: 'number', category_label: 'Numeric and choice', supports_placeholder: true, supports_default: true, default_kind: 'number',
    config: [
      cfg('min', 'Minimum', 'number', {min: -1e9, max: 1e9}), cfg('max', 'Maximum', 'number', {min: -1e9, max: 1e9}),
      cfg('integer_only', 'Whole numbers only', 'bool', {default: false}),
    ],
  }),
  question('single_choice', 'Single choice', 'choice', {export_group: 'choice', supports_default: true, default_kind: 'option', config: [optionsKey]}),
  question('checkboxes', 'Checkboxes', 'choice', {
    export_group: 'choice', supports_default: true, default_kind: 'options',
    config: [optionsKey, cfg('min_selections', 'Minimum selections', 'int', {min: 0, max: 100}),
      cfg('max_selections', 'Maximum selections', 'int', {min: 1, max: 100})],
  }),
  question('linear_scale', 'Linear scale', 'choice', {
    export_group: 'scale', supports_default: true, default_kind: 'int',
    config: [cfg('min', 'Scale starts at', 'select', {default: 1, choices: [{value: 0, label: '0'}, {value: 1, label: '1'}]}),
      cfg('max', 'Scale ends at', 'int', {default: 5, min: 2, max: 10})],
  }),
  question('datetime', 'Date and time', 'temporal', {
    export_group: 'datetime', config: [cfg('min_datetime', 'Earliest allowed', 'datetime'), cfg('max_datetime', 'Latest allowed', 'datetime')],
  }),
  question('time', 'Time', 'temporal', {
    export_group: 'time', supports_default: true, default_kind: 'time',
    config: [cfg('min_time', 'Earliest allowed', 'time'), cfg('max_time', 'Latest allowed', 'time')],
  }),
  question('file_upload', 'File upload', 'other', {
    export_group: 'file', config: [
      cfg('allowed_types', 'Allowed file types', 'filetypes', {default: ['pdf', 'docx', 'png', 'jpeg'],
        choices: ['pdf', 'docx', 'xlsx', 'pptx', 'png', 'jpeg', 'txt', 'csv'].map((value) => ({value, label: value.toUpperCase()}))}),
      cfg('max_files', 'Maximum number of files', 'int', {default: 1, min: 1, max: 10}),
    ],
  }),
  question('consent', 'Consent / agreement', 'other', {
    export_group: 'consent', config: [cfg('statement', 'Statement', 'textarea', {required: true, max_length: 2000}),
      cfg('link_url', 'Link URL', 'text', {default: '', max_length: 500, format: 'link'}),
      cfg('link_label', 'Link text', 'text', {default: '', max_length: 100})],
  }),
  layout('section', 'Section', ['label', 'text'], []),
  layout('page_break', 'Page break', [], []),
  layout('heading', 'Heading', ['label', 'text'], ['label']),
  layout('description', 'Description', ['text'], ['text']),
  layout('divider', 'Divider', [], []),
];
