import type {FormQuestionItem} from '@/features/forms/api';
import {AccountContactField} from '../account/contacts/AccountContactField';
import {AccountValueField} from '../account/profile/AccountValueField';
import type {FieldEntry} from '../fields/shell/fieldTypes';
import {needsVerification} from '../state/model/items';
import {FileUploadField} from '../uploads/FileUploadField';
import {VerifiedContactField} from '../verification/VerifiedContactField';

/**
 * The extension point for questions that need more than a plain control: account-linked values
 * (`source: member_profile`) with inline verified account edits, the member's own emails/phones (choose, verify, add),
 * respondent emails/phones that must be verified with a form-scoped code, and private file uploads.
 * The field registry asks here first; replacing an entry swaps that behaviour everywhere.
 */
export const FIELD_EXTENSIONS = {
  memberProfileValue: {component: AccountValueField, group: false},
  // A list of radio buttons (one per contact), so the question is a fieldset with a legend.
  memberProfileContact: {component: AccountContactField, group: true},
  verifiedContact: {component: VerifiedContactField, group: false},
  fileUpload: {component: FileUploadField, group: false},
} satisfies Record<string, FieldEntry>;

export function resolveExtensionField(item: FormQuestionItem): FieldEntry | null {
  if (item.source === 'member_profile') {
    return item.type === 'email' || item.type === 'phone'
      ? FIELD_EXTENSIONS.memberProfileContact
      : FIELD_EXTENSIONS.memberProfileValue;
  }
  if (needsVerification(item)) return FIELD_EXTENSIONS.verifiedContact;
  if (item.type === 'file_upload') return FIELD_EXTENSIONS.fileUpload;
  return null;
}
