import {Link} from 'react-router';
import type {FormDefinition} from '@/features/forms/api';

function restrictionText(definition: FormDefinition): string | null {
  if (definition.access.mode !== 'restricted') return null;
  const domains = definition.access.allowed_email_domains.map((domain) => `@${domain}`);
  if (!domains.length) return 'Only eligible members can respond to this form.';
  const list = domains.length > 1 ? `${domains.slice(0, -1).join(', ')} or ${domains.at(-1)}` : domains[0];
  return `Only members with a verified email address ending in ${list} can respond to this form.`;
}

interface SignInPromptProps {
  definition: FormDefinition;
  /** /login with a return path back to this form instance. */
  loginPath: string;
  message?: string;
  /** Runs before leaving for the sign-in page (keeps the answers typed so far). */
  onSignIn?: () => void;
}

/** Login Required and Restricted forms: sign in first (and, when restricted, which emails qualify). */
export const SignInPrompt = ({definition, loginPath, message, onSignIn}: SignInPromptProps) => {
  const restriction = restrictionText(definition);
  return (
    <div className="itg-notice dynamic-form-gate" role="status">
      <p>{message ?? 'Sign in to respond to this form.'}</p>
      {restriction ? <p>{restriction}</p> : null}
      <p>
        <Link className="itg-btn itg-btn-primary" to={loginPath} onClick={onSignIn}>
          Sign in
        </Link>
      </p>
    </div>
  );
};

/** A signed-in member this form does not accept. */
export const NotEligible = ({definition, detail}: {definition: FormDefinition; detail: string}) => {
  const restriction = restrictionText(definition);
  return (
    <div className="itg-notice itg-notice-warning dynamic-form-gate" role="status">
      <p>{detail.trim() || 'Your account is not eligible to respond to this form.'}</p>
      {restriction && !detail.trim() ? <p>{restriction}</p> : null}
    </div>
  );
};
