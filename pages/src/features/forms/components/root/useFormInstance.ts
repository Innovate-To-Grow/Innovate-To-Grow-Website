import {useEffect, useId, useState} from 'react';
import {useLocation} from 'react-router';
import {buildLoginPath, useAuth} from '@/features/auth';
import {usePageTitle} from '@/hooks/usePageTitle';
import {useFormDefinition} from '../state/loading/useFormDefinition';
import {useMemberContext} from '../state/loading/useMemberContext';
import {instanceAnchor, resolveOptions, resolveView, type DynamicFormProps} from './formInstance';

/** The last member signed in while this instance was open; kept through a sign-out, replaced by another member. */
function useLastMember(memberId: string | null): string | null {
  const [last, setLast] = useState(memberId);
  if (memberId && memberId !== last) {
    setLast(memberId);
    return memberId;
  }
  return last;
}

/** Scrolls back to this instance after a sign-in that returned to `#<anchor>`. */
function useReturnAnchor(anchor: string, hash: string, ready: boolean) {
  useEffect(() => {
    if (ready && hash === `#${anchor}`) document.getElementById(anchor)?.scrollIntoView?.({block: 'start'});
  }, [anchor, hash, ready]);
}

/**
 * Everything one form instance decides before rendering: options, ids, the definition, who is signed in,
 * the member's private context and therefore which view to show.
 */
export function useFormInstance(props: DynamicFormProps) {
  const options = resolveOptions(props);
  const {slug, placement, previewMode, embedded} = options;
  const auth = useAuth();
  const location = useLocation();
  const anchor = instanceAnchor(slug ?? 'form', placement);
  const prefix = `df-${useId().replace(/[^A-Za-z0-9_-]/g, '')}-${slug ?? 'form'}-${placement?.sortOrder ?? options.mode}`;

  const definitionState = useFormDefinition(slug, previewMode ? props.previewDefinition : undefined);
  const load = definitionState.load;
  const definition = load.status === 'ready' ? load.definition : null;
  const memberId = auth.isAuthenticated ? (auth.user?.member_uuid ?? null) : null;
  const lastMemberId = useLastMember(memberId);
  const needsMember = definition?.status === 'open' && definition.access.requires_login && !embedded;
  const memberState = useMemberContext(slug, lastMemberId, needsMember, previewMode);

  const view = resolveView({
    definition: load,
    member: memberState.load,
    embedded,
    preview: previewMode,
    standalone: options.mode === 'standalone',
    authResolved: !auth.isInitializing,
    memberKnown: lastMemberId !== null,
  });
  usePageTitle(options.mode === 'standalone' ? definition?.title : null);
  useReturnAnchor(anchor, location.hash, view.kind !== 'loading');

  return {
    options,
    view,
    definition,
    anchor,
    prefix,
    loginPath: buildLoginPath(`${location.pathname}${location.search}#${anchor}`),
    isAuthenticated: auth.isAuthenticated,
    authResolved: !auth.isInitializing,
    memberId,
    lastMemberId,
    retryDefinition: definitionState.retry,
    reloadDefinition: definitionState.reload,
    retryMember: memberState.retry,
    reloadMember: memberState.reload,
  };
}

export type FormInstance = ReturnType<typeof useFormInstance>;
