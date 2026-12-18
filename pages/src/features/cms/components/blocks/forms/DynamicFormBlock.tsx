import {DynamicForm, type FormDefinition, type FormPlacement} from '@/features/forms';

export interface DynamicFormBlockData {
  /** The form's portable slug (CMS > Dynamic Forms); the form itself is fetched from its own API. */
  form_slug?: string;
  show_title?: boolean;
  show_description?: boolean;
  width?: 'narrow' | 'standard' | 'wide' | string;
  /** Page n of N and a progress bar on multi-page forms. */
  show_progress?: boolean;
  /** Admin previews only: the draft definition being edited (never stored with the page). */
  preview_definition?: unknown;
}

const SLUG_RE = /^[a-z0-9][a-z0-9_-]{0,79}$/;
const WIDTHS = new Set(['narrow', 'standard', 'wide']);

const isRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === 'object' && !Array.isArray(value);

/** A dynamic form placed on a CMS page: the block stores only the form's slug and presentation options. */
export const DynamicFormBlock = ({data, previewMode = false, placement}: {
  data: DynamicFormBlockData;
  previewMode?: boolean;
  placement?: FormPlacement;
}) => {
  const slug = typeof data?.form_slug === 'string' ? data.form_slug.trim().toLowerCase() : '';
  const previewDefinition = previewMode && isRecord(data?.preview_definition)
    ? (data.preview_definition as unknown as FormDefinition)
    : undefined;
  // The form builder previews a draft whose slug may not be typed yet: its definition is all it needs.
  if (!SLUG_RE.test(slug) && !previewDefinition) {
    return (
      <section className="cms-dynamic-form cms-dynamic-form--invalid itg-notice" aria-label="Dynamic form">
        <p>{previewMode ? 'Choose a form to show in this block.' : 'This form is no longer available.'}</p>
      </section>
    );
  }
  const width = typeof data.width === 'string' && WIDTHS.has(data.width) ? (data.width as 'narrow' | 'standard' | 'wide') : 'standard';
  return (
    <div className="cms-dynamic-form">
      <DynamicForm
        slug={slug}
        placement={placement}
        mode="page"
        previewMode={previewMode}
        previewDefinition={previewDefinition}
        showTitle={data.show_title !== false}
        showDescription={data.show_description !== false}
        width={width}
        showProgress={data.show_progress !== false}
      />
    </div>
  );
};
