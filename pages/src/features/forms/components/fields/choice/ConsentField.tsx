import {safeHref} from '@/lib/security';
import {joinIds, type FieldControlProps} from '../shell/fieldTypes';

/** A site-relative path or an http(s) URL; anything else is not linked. */
function consentLink(raw: unknown): string | null {
  const href = safeHref(raw);
  if (href === '#' || href.startsWith('#') || /^(mailto|tel):/i.test(href)) return null;
  if (href.startsWith('/') || /^https?:\/\//i.test(href)) return href;
  return null;
}

/** An agreement: the statement, an optional link to the full terms, and an "I agree" checkbox. */
export const ConsentField = ({item, value, onChange, inputId, describedBy, invalid, disabled}: FieldControlProps) => {
  const statement = item.config?.statement?.trim() ?? '';
  const statementId = `${inputId}-statement`;
  const href = consentLink(item.config?.link_url);
  const external = href !== null && !href.startsWith('/');
  return (
    <div className="dynamic-form-consent">
      {statement ? (
        <p className="dynamic-form-consent-statement" id={statementId}>
          {statement}
        </p>
      ) : null}
      {href ? (
        <p className="dynamic-form-consent-link">
          <a href={href} target="_blank" rel={external ? 'noopener noreferrer' : 'noopener'}>
            {item.config?.link_label?.trim() || 'Read the full terms'}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        </p>
      ) : null}
      <label className="dynamic-form-choice" htmlFor={inputId}>
        <input
          id={inputId}
          type="checkbox"
          checked={value === true}
          required={item.required}
          disabled={disabled}
          aria-describedby={joinIds(statement && statementId, describedBy)}
          aria-invalid={invalid || undefined}
          onChange={(event) => onChange(event.target.checked)}
        />
        <span>I agree</span>
      </label>
    </div>
  );
};
