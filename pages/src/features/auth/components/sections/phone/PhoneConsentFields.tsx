import {usePrivacyLinks} from '@/hooks/usePrivacyLinks';
import {PrivacyTerms} from '@/components/PrivacyTerms/PrivacyTerms';

interface PhoneConsentFieldsProps {
  idPrefix: string;
  smsConsent: boolean;
  termsAccepted: boolean;
  disabled?: boolean;
  onSmsConsentChange: (checked: boolean) => void;
  onTermsAcceptedChange: (checked: boolean) => void;
}

export const PhoneConsentFields = ({
  idPrefix,
  smsConsent,
  termsAccepted,
  disabled = false,
  onSmsConsentChange,
  onTermsAcceptedChange,
}: PhoneConsentFieldsProps) => {
  const {siteName, organizationName} = usePrivacyLinks();
  return (
    <div className="phone-add-consent-group" aria-label="Phone consent options">
      <label className="phone-add-consent-option" htmlFor={`${idPrefix}-sms-consent`}>
        <input
          id={`${idPrefix}-sms-consent`}
          type="checkbox"
          checked={smsConsent}
          onChange={(event) => onSmsConsentChange(event.target.checked)}
          disabled={disabled}
        />
        <span>
          {`By checking, you agree to receive text messages from ${siteName} at ${organizationName}: event updates and ` +
            'reminders, and program announcements. Message frequency varies. Message and data rates may apply. Reply HELP ' +
            'for help or STOP to opt out.'}
        </span>
      </label>
      <label className="phone-add-consent-option" htmlFor={`${idPrefix}-terms`}>
        <input
          id={`${idPrefix}-terms`}
          type="checkbox"
          checked={termsAccepted}
          onChange={(event) => onTermsAcceptedChange(event.target.checked)}
          disabled={disabled}
          required
        />
        <PrivacyTerms linkClassName="phone-add-consent-link" />
      </label>
    </div>
  );
};
