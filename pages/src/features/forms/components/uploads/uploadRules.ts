import type {FormQuestionItem} from '@/features/forms/api';

const DEFAULT_TYPES = ['pdf', 'docx', 'png', 'jpeg'];
const MB = 1024 * 1024;

/** File name extensions and MIME types of each allowed type (the server checks the content itself). */
const TYPES: Record<string, {extensions: string[]; mime: string[]; label: string}> = {
  pdf: {extensions: ['pdf'], mime: ['application/pdf'], label: 'PDF'},
  docx: {
    extensions: ['docx'],
    mime: ['application/vnd.openxmlformats-officedocument.wordprocessingml.document'],
    label: 'DOCX',
  },
  xlsx: {extensions: ['xlsx'], mime: ['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'], label: 'XLSX'},
  pptx: {
    extensions: ['pptx'],
    mime: ['application/vnd.openxmlformats-officedocument.presentationml.presentation'],
    label: 'PPTX',
  },
  png: {extensions: ['png'], mime: ['image/png'], label: 'PNG'},
  jpeg: {extensions: ['jpg', 'jpeg'], mime: ['image/jpeg'], label: 'JPEG'},
  txt: {extensions: ['txt'], mime: ['text/plain'], label: 'TXT'},
  csv: {extensions: ['csv'], mime: ['text/csv', 'application/vnd.ms-excel'], label: 'CSV'},
};

export interface UploadLimits {
  types: string[];
  maxFiles: number;
  maxFileBytes: number;
}

const positive = (value: unknown, fallback: number): number =>
  typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : fallback;

export function uploadLimits(item: FormQuestionItem): UploadLimits {
  const configured = (item.config?.allowed_types ?? []).filter((type) => type in TYPES);
  return {
    types: configured.length ? configured : DEFAULT_TYPES,
    maxFiles: Math.floor(positive(item.config?.max_files, 1)),
    maxFileBytes: positive(item.config?.max_file_size_mb, 10) * MB,
  };
}

/** The file input's `accept` list: extensions and MIME types of the allowed types. */
export function acceptAttribute(types: string[]): string {
  return types.flatMap((type) => [...TYPES[type].extensions.map((extension) => `.${extension}`), ...TYPES[type].mime]).join(',');
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < MB) return `${Math.round(bytes / 1024)} KB`;
  const megabytes = bytes / MB;
  return `${megabytes >= 10 ? Math.round(megabytes) : Math.round(megabytes * 10) / 10} MB`;
}

export function restrictionsText(limits: UploadLimits, maxTotalBytes: number): string {
  const types = limits.types.map((type) => TYPES[type].label).join(', ');
  const count = `Up to ${limits.maxFiles} ${limits.maxFiles === 1 ? 'file' : 'files'}`;
  const total = maxTotalBytes > 0 ? ` All files in this form together: up to ${formatSize(maxTotalBytes)}.` : '';
  return `Allowed types: ${types}. ${count}, ${formatSize(limits.maxFileBytes)} each.${total}`;
}

/**
 * Whether a chosen file is one of the allowed types, by its name extension: the server decides the claimed type the
 * same way (a name without an extension is refused) and then checks the content.
 */
export function typeAllowed(file: File, types: string[]): boolean {
  const dot = file.name.lastIndexOf('.');
  if (dot < 0) return false;
  const extension = file.name.slice(dot + 1).trim().toLowerCase();
  return types.some((type) => TYPES[type].extensions.includes(extension));
}

export interface FileCheck {
  accepted: File[];
  problems: string[];
}

interface CheckInput {
  files: File[];
  limits: UploadLimits;
  /** Files this question already holds (uploaded or uploading). */
  held: number;
  /** Bytes all file questions of this form instance already hold, and the form's total allowance (0: none). */
  usedBytes: number;
  maxTotalBytes: number;
}

/** Checks done before anything is uploaded: type, size, count and the form's total (the server checks again). */
export function checkFiles({files, limits, held, usedBytes, maxTotalBytes}: CheckInput): FileCheck {
  const accepted: File[] = [];
  const problems: string[] = [];
  let used = usedBytes;
  for (const file of files) {
    if (!typeAllowed(file, limits.types)) {
      problems.push(`${file.name}: this type of file is not accepted.`);
    } else if (file.size === 0) {
      problems.push(`${file.name} is empty.`);
    } else if (file.size > limits.maxFileBytes) {
      problems.push(`${file.name} is larger than ${formatSize(limits.maxFileBytes)}.`);
    } else if (held + accepted.length >= limits.maxFiles) {
      problems.push(`${file.name} was not added: you can upload at most ${limits.maxFiles} ${limits.maxFiles === 1 ? 'file' : 'files'} here.`);
    } else if (maxTotalBytes > 0 && used + file.size > maxTotalBytes) {
      problems.push(`${file.name} was not added: all files in this form together may be at most ${formatSize(maxTotalBytes)}.`);
    } else {
      accepted.push(file);
      used += file.size;
    }
  }
  return {accepted, problems};
}

/** A PNG or JPEG the browser can show safely as an image (never SVG or HTML). */
export const previewable = (file: File | null): file is File =>
  file !== null && (file.type === 'image/png' || file.type === 'image/jpeg');
