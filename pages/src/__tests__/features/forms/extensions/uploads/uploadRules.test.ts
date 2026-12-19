import {describe, expect, it} from 'vitest';
import {
  acceptAttribute,
  checkFiles,
  formatSize,
  previewable,
  restrictionsText,
  typeAllowed,
  uploadLimits,
} from '@/features/forms/components/uploads/uploadRules';
import {question} from '../../fixtures/formFixtures';

describe('upload rules', () => {
  it('reads limits with safe defaults', () => {
    expect(uploadLimits(question('f', 'file_upload'))).toEqual({types: ['pdf', 'docx', 'png', 'jpeg'], maxFiles: 1, maxFileBytes: 10 * 1024 * 1024});
    expect(uploadLimits(question('f', 'file_upload', {config: {allowed_types: ['zip', 'csv'], max_files: 2.7, max_file_size_mb: -1}}))).toEqual({
      types: ['csv'],
      maxFiles: 2,
      maxFileBytes: 10 * 1024 * 1024,
    });
  });

  it('describes the limits', () => {
    const limits = {types: ['jpeg', 'xlsx', 'pptx', 'txt'], maxFiles: 1, maxFileBytes: 512 * 1024};
    expect(acceptAttribute(['jpeg'])).toBe('.jpg,.jpeg,image/jpeg');
    expect(restrictionsText(limits, 0)).toBe('Allowed types: JPEG, XLSX, PPTX, TXT. Up to 1 file, 512 KB each.');
    expect(formatSize(12)).toBe('12 B');
    expect(formatSize(1536)).toBe('2 KB');
    expect(formatSize(1.5 * 1024 * 1024)).toBe('1.5 MB');
    expect(formatSize(25 * 1024 * 1024)).toBe('25 MB');
  });

  it('checks the type by the name extension only, like the server', () => {
    expect(typeAllowed(new File(['x'], 'Photo.JPG'), ['jpeg'])).toBe(true);
    expect(typeAllowed(new File(['x'], 'scan.jpeg'), ['jpeg'])).toBe(true);
    expect(typeAllowed(new File(['x'], 'report.pdf.exe'), ['pdf'])).toBe(false);
    // The server refuses a name without an extension whatever the browser claims, so the client does too.
    expect(typeAllowed(new File(['x'], 'noextension', {type: 'application/pdf'}), ['pdf'])).toBe(false);
    expect(typeAllowed(new File(['x'], '.pdf', {type: 'text/html'}), ['pdf'])).toBe(true);
    expect(typeAllowed(new File(['x'], 'notes.txt', {type: 'application/pdf'}), ['pdf'])).toBe(false);
  });

  it('counts files already held', () => {
    const limits = {types: ['pdf'], maxFiles: 2, maxFileBytes: 1024};
    const result = checkFiles({files: [new File(['x'], 'b.pdf'), new File(['y'], 'c.pdf')], limits, held: 1, usedBytes: 0, maxTotalBytes: 0});
    expect(result.accepted.map((file) => file.name)).toEqual(['b.pdf']);
    expect(result.problems).toEqual(['c.pdf was not added: you can upload at most 2 files here.']);
    expect(checkFiles({files: [new File(['x'], 'b.pdf')], limits: {...limits, maxFiles: 1}, held: 1, usedBytes: 0, maxTotalBytes: 0}).problems).toEqual([
      'b.pdf was not added: you can upload at most 1 file here.',
    ]);
  });

  it('previews only PNG and JPEG images', () => {
    expect(previewable(new File(['x'], 'a.png', {type: 'image/png'}))).toBe(true);
    expect(previewable(new File(['x'], 'a.jpg', {type: 'image/jpeg'}))).toBe(true);
    expect(previewable(new File(['x'], 'a.svg', {type: 'image/svg+xml'}))).toBe(false);
    expect(previewable(null)).toBe(false);
  });
});
