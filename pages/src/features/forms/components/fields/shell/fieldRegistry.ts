import type {FormQuestionItem, FormQuestionType} from '@/features/forms/api';
import {FIELD_EXTENSIONS, resolveExtensionField} from '../../extensions/fieldExtensions';
import {CheckboxesField} from '../choice/CheckboxesField';
import {ChoiceGroupField} from '../choice/ChoiceGroupField';
import {ConsentField} from '../choice/ConsentField';
import {DropdownField} from '../choice/DropdownField';
import {FullNameField} from '../text/FullNameField';
import {TextInputField} from '../text/TextInputField';
import type {FieldEntry} from './fieldTypes';

const TEXT: FieldEntry = {component: TextInputField, group: false};
const RADIOS: FieldEntry = {component: ChoiceGroupField, group: true};

/** Question type -> the control that renders it (account-linked, verified and upload questions excepted). */
export const FIELD_COMPONENTS: Record<FormQuestionType, FieldEntry> = {
  short_text: TEXT,
  paragraph: TEXT,
  first_name: TEXT,
  middle_name: TEXT,
  last_name: TEXT,
  organization: TEXT,
  job_title: TEXT,
  email: TEXT,
  phone: TEXT,
  url: TEXT,
  number: TEXT,
  date: TEXT,
  time: TEXT,
  datetime: TEXT,
  full_name: {component: FullNameField, group: true},
  single_choice: RADIOS,
  yes_no: RADIOS,
  rating: RADIOS,
  linear_scale: RADIOS,
  checkboxes: {component: CheckboxesField, group: true},
  dropdown: {component: DropdownField, group: false},
  consent: {component: ConsentField, group: true},
  file_upload: FIELD_EXTENSIONS.fileUpload,
};

/** The control for a question: an extension first (account, verification, uploads), else the registry. */
export function resolveField(item: FormQuestionItem): FieldEntry | null {
  return resolveExtensionField(item) ?? FIELD_COMPONENTS[item.type] ?? null;
}
