import {Link} from 'react-router';

interface TermsCheckboxProps {
  id: string;
  checked: boolean;
  disabled: boolean;
  onChange: (checked: boolean) => void;
}

/**
 * The terms a member accepts before a phone number is added to the account (the account page asks the same). Text
 * messages are not offered here: adding a number for a form never subscribes it.
 */
export const TermsCheckbox = ({id, checked, disabled, onChange}: TermsCheckboxProps) => (
  <label className="dynamic-form-choice dynamic-form-terms" htmlFor={id}>
    <input id={id} type="checkbox" checked={checked} disabled={disabled} onChange={(event) => onChange(event.target.checked)} />
    <span>
      By checking, I accept the Innovate to Grow{' '}
      <Link to="/privacy" target="_blank" rel="noreferrer">
        Privacy/Legal Notice
      </Link>{' '}
      and the UC Merced{' '}
      <a href="https://www.ucmerced.edu/privacy-statement" target="_blank" rel="noreferrer">
        Privacy Statement
      </a>
      .
    </span>
  </label>
);
