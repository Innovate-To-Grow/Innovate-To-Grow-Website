import {useSiteName} from '@/hooks/useLayout';
import type {FormDefinition} from '@/features/forms/api';

/** Only this site's own paths are linked from a frame (an absolute or protocol-relative URL never is). */
function firstPartyUrl(path: string | null): string | null {
  if (!path || !path.startsWith('/') || path.startsWith('//') || path.includes('\\')) return null;
  return `${window.location.origin}${path}`;
}

/**
 * Inside a third-party frame the form is never live (no sign-in, no private data, no submission): it
 * links to the form on the site itself (its own page, else a published page that places it), opened in a new tab.
 */
export const EmbeddedView = ({definition}: {definition: FormDefinition}) => {
  const siteName = useSiteName();
  const href = firstPartyUrl(definition.standalone_url) ?? firstPartyUrl(definition.live_url ?? null);
  return (
    <div className="itg-notice dynamic-form-embedded">
      {href ? (
        <>
          <p>This form opens on the {siteName} website.</p>
          <p>
            <a className="itg-btn itg-btn-primary" href={href} target="_blank" rel="noopener">
              Open form
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
          </p>
        </>
      ) : (
        <>
          <p>This form can only be completed on the {siteName} website.</p>
          <p>
            <a href={`${window.location.origin}/`} target="_blank" rel="noopener">
              Visit the {siteName} website
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
          </p>
        </>
      )}
    </div>
  );
};
