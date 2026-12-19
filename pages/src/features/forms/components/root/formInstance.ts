import type {FormDefinition, FormMemberContext, FormSubmissionSource} from '@/features/forms/api';
import {isIsolatedRoute} from '@/lib/preview/isolatedRoute';
import type {DefinitionLoad} from '../state/loading/useFormDefinition';
import type {MemberLoad} from '../state/loading/useMemberContext';

/** Where a CMS block placed the form: the page's route and the block's position on it. */
export interface FormPlacement {
  route: string;
  sortOrder: number;
}

export type FormWidth = 'narrow' | 'standard' | 'wide';

export interface DynamicFormProps {
  slug: string;
  placement?: FormPlacement;
  /** `page`: a CMS block; `standalone`: the form's own page (/forms/<slug>). */
  mode?: 'page' | 'standalone';
  /** Admin previews: nothing is fetched for the member, sent, stored or submitted. */
  previewMode?: boolean;
  /** The draft definition an admin preview renders instead of the published one. */
  previewDefinition?: FormDefinition;
  showTitle?: boolean;
  showDescription?: boolean;
  width?: FormWidth;
  showProgress?: boolean;
  /** Rendered inside a third-party frame: only a link to the form on this site is shown. */
  embedded?: boolean;
}

const SLUG_RE = /^[a-z0-9][a-z0-9_-]{0,79}$/;
const WIDTHS: FormWidth[] = ['narrow', 'standard', 'wide'];

/** A form slug as stored (trimmed, lower-case), or null when it cannot be one. */
export function normalizeFormSlug(raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  const slug = raw.trim().toLowerCase();
  return SLUG_RE.test(slug) ? slug : null;
}

export function normalizeWidth(raw: unknown): FormWidth {
  return WIDTHS.includes(raw as FormWidth) ? (raw as FormWidth) : 'standard';
}

export interface FormOptions {
  slug: string | null;
  mode: 'page' | 'standalone';
  placement: FormPlacement | undefined;
  previewMode: boolean;
  showTitle: boolean;
  showDescription: boolean;
  showProgress: boolean;
  width: FormWidth;
  embedded: boolean;
}

/** The props with their defaults applied and the slug and width normalized. */
export function resolveOptions(props: DynamicFormProps): FormOptions {
  const previewMode = props.previewMode === true;
  return {
    slug: normalizeFormSlug(props.slug),
    mode: props.mode === 'standalone' ? 'standalone' : 'page',
    placement: props.placement,
    previewMode,
    showTitle: props.showTitle !== false,
    showDescription: props.showDescription !== false,
    showProgress: props.showProgress !== false,
    width: normalizeWidth(props.width),
    embedded: isEmbeddedContext(props.embedded, previewMode),
  };
}

/** The stable id of this form instance's root: the sign-in return link scrolls back to it. */
export function instanceAnchor(slug: string, placement: FormPlacement | undefined): string {
  return `dynamic-form-${slug}${placement ? `-${placement.sortOrder}` : ''}`;
}

/** Identifies one placement of a form (answers kept across a sign-in belong to it). */
export function placementKey(mode: DynamicFormProps['mode'], placement: FormPlacement | undefined): string {
  if (mode === 'standalone') return 'standalone';
  return placement ? `page:${placement.route}:${placement.sortOrder}` : 'inline';
}

/** The `source` a submission reports: the page and block it came from, or the standalone page. */
export function submissionSource(
  mode: DynamicFormProps['mode'],
  placement: FormPlacement | undefined,
): FormSubmissionSource | null {
  if (mode === 'standalone') return {kind: 'standalone'};
  return placement ? {kind: 'page', route: placement.route, sort_order: placement.sortOrder} : null;
}

/** A third-party frame (`/_embed/...` or an isolated page) shows a link to the live form, never the form. */
export function isEmbeddedContext(embedded: boolean | undefined, previewMode: boolean): boolean {
  if (embedded !== undefined) return embedded;
  return !previewMode && isIsolatedRoute();
}

/** What one form instance shows, decided from the definition, the visitor and the member's context. */
export type FormView =
  | {kind: 'loading'}
  | {kind: 'unavailable'}
  | {kind: 'load_error'}
  | {kind: 'member_error'}
  | {kind: 'embedded'; definition: FormDefinition}
  | {kind: 'status'; definition: FormDefinition}
  | {kind: 'sign_in'; definition: FormDefinition}
  | {kind: 'not_eligible'; definition: FormDefinition; detail: string}
  | {kind: 'session'; definition: FormDefinition; member: FormMemberContext | null};

export interface ViewInput {
  definition: DefinitionLoad;
  member: MemberLoad;
  embedded: boolean;
  preview: boolean;
  standalone: boolean;
  /** Sign-in state is known (not while a stored session is still being verified). */
  authResolved: boolean;
  /** A member has been signed in while this instance was open (still true after a sign-out). */
  memberKnown: boolean;
}

const LOADING_VIEW: FormView = {kind: 'loading'};

function memberView(definition: FormDefinition, input: ViewInput): FormView {
  if (!input.memberKnown) return input.authResolved ? {kind: 'sign_in', definition} : LOADING_VIEW;
  if (input.member.status === 'error') return {kind: 'member_error'};
  if (input.member.status !== 'ready') return LOADING_VIEW;
  const {eligibility} = input.member.context;
  if (eligibility && !eligibility.eligible) return {kind: 'not_eligible', definition, detail: eligibility.detail ?? ''};
  return {kind: 'session', definition, member: input.member.context};
}

export function resolveView(input: ViewInput): FormView {
  const load = input.definition;
  if (load.status === 'loading') return LOADING_VIEW;
  if (load.status === 'not_found') return {kind: 'unavailable'};
  if (load.status === 'error') return {kind: 'load_error'};
  const {definition} = load;
  if (input.standalone && !input.preview && !definition.standalone_url) return {kind: 'unavailable'};
  if (definition.status !== 'open') return {kind: 'status', definition};
  if (input.embedded) return {kind: 'embedded', definition};
  if (input.preview) {
    return {kind: 'session', definition, member: input.member.status === 'ready' ? input.member.context : null};
  }
  if (!definition.access.requires_login) return {kind: 'session', definition, member: null};
  return memberView(definition, input);
}
