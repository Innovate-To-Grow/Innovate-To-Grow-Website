import type {FormDefinition, FormMemberContext} from '@/features/forms/api';
import {FormExtensionProvider} from '../extensions/FormExtensionProvider';
import {NotEligible, SignInPrompt} from '../views/AccessGate';
import {EmbeddedView} from '../views/EmbeddedView';
import {FormLoadError, FormLoading, FormUnavailable, StatusView} from '../views/StatusView';
import {FormSessionView} from './FormSessionView';
import {placementKey, submissionSource} from './formInstance';
import type {FormInstance} from './useFormInstance';

interface SessionBodyProps {
  instance: FormInstance;
  definition: FormDefinition;
  member: FormMemberContext | null;
}

/** The open form: preview and account notices above the live session. */
const SessionBody = ({instance, definition, member}: SessionBodyProps) => {
  const {options, lastMemberId, memberId, authResolved} = instance;
  const requiresLogin = definition.access.requires_login;
  const preview = options.previewMode;
  return (
    <>
      {preview ? (
        <p className="itg-notice itg-notice-warning dynamic-form-preview-note">
          Preview — responses are not recorded.{requiresLogin ? ' Visitors must sign in to respond.' : ''}
        </p>
      ) : null}
      {!preview && !requiresLogin && instance.isAuthenticated ? (
        <p className="itg-field-hint dynamic-form-linked-note">Responses to this form are not linked to your account.</p>
      ) : null}
      <FormExtensionProvider
        // Another member gets a fresh session: nothing typed by one member is shown to the next.
        key={lastMemberId ?? 'guest'}
        slug={options.slug ?? ''}
        versionId={definition.version.id}
        preview={preview}
        instanceId={instance.prefix}
        memberId={memberId}
        maxTotalUploadMb={definition.settings.max_total_upload_mb}
        member={member}
        reloadMember={instance.reloadMember}
      >
        {(shown) => (
          <FormSessionView
            setup={{
              slug: options.slug ?? '',
              definition,
              // The member context with this form's own account changes applied (E2's account questions).
              member: shown,
              preview,
              source: preview ? null : submissionSource(options.mode, options.placement),
              placementKey: placementKey(options.mode, options.placement),
              stashPrincipal: authResolved ? (memberId ?? 'anonymous') : null,
              owner: lastMemberId ?? 'anonymous',
              reloadDefinition: instance.reloadDefinition,
              reloadMember: instance.reloadMember,
            }}
            prefix={instance.prefix}
            showProgress={options.showProgress}
            sectionLevel={options.mode === 'standalone' || !options.showTitle ? 2 : 3}
            signedOut={requiresLogin && !preview && authResolved && !instance.isAuthenticated}
            loginPath={instance.loginPath}
          />
        )}
      </FormExtensionProvider>
    </>
  );
};

/** What the instance shows below its title: loading, an unavailable or status message, a gate, or the form. */
export const FormViewBody = ({instance}: {instance: FormInstance}) => {
  const {view} = instance;
  switch (view.kind) {
    case 'loading':
      return <FormLoading />;
    case 'unavailable':
      return <FormUnavailable preview={instance.options.previewMode} />;
    case 'load_error':
      return <FormLoadError message="We couldn't load this form." onRetry={instance.retryDefinition} />;
    case 'member_error':
      return <FormLoadError message="We couldn't load your account information for this form." onRetry={instance.retryMember} />;
    case 'embedded':
      return <EmbeddedView definition={view.definition} />;
    case 'status':
      return <StatusView definition={view.definition} />;
    case 'sign_in':
      return <SignInPrompt definition={view.definition} loginPath={instance.loginPath} />;
    case 'not_eligible':
      return <NotEligible definition={view.definition} detail={view.detail} />;
    case 'session':
      return <SessionBody instance={instance} definition={view.definition} member={view.member} />;
  }
};
