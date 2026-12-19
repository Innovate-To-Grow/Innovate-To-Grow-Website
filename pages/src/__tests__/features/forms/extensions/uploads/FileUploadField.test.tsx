import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {question} from '../../fixtures/formFixtures';
import {answerOf, errorOf, renderExtension} from '../../fixtures/renderExtension';
import {apiError, networkError} from '../../fixtures/formFixtures';

const api = vi.hoisted(() => ({uploadFormFile: vi.fn(), deleteFormUpload: vi.fn()}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));

const pdf = (name = 'a.pdf', size = 3) => new File(['x'.repeat(size)], name, {type: 'application/pdf'});
const item = (config = {}) => question('files', 'file_upload', {label: 'Files', config: {allowed_types: ['pdf', 'png'], max_files: 2, max_file_size_mb: 1, ...config}});
const choose = (...files: File[]) => fireEvent.change(screen.getByLabelText('Files'), {target: {files}});

interface Pending {
  resolve: (value: unknown) => void;
  reject: (error: unknown) => void;
  progress: (fraction: number) => void;
  signal: AbortSignal;
}

/** Each upload waits until the test settles it. */
function deferUploads(): Pending[] {
  const pending: Pending[] = [];
  api.uploadFormFile.mockImplementation(
    (_slug: string, _input: unknown, progress: (fraction: number) => void, signal: AbortSignal) =>
      new Promise((resolve, reject) => pending.push({resolve, reject, progress, signal})),
  );
  return pending;
}

const uploaded = (id: string) => ({id, name: 'a.pdf', size: 3, content_type: 'application/pdf', expires_at: '', scan_status: 'pending'});

describe('FileUploadField', () => {
  beforeEach(() => {
    api.deleteFormUpload.mockResolvedValue(undefined);
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('states the restrictions and sets accept and multiple on the picker', () => {
    renderExtension({item: item()});
    const input = screen.getByLabelText('Files');
    expect(input).toHaveAttribute('accept', '.pdf,application/pdf,.png,image/png');
    expect(input).toHaveAttribute('multiple');
    expect(input).toHaveAccessibleDescription('Allowed types: PDF, PNG. Up to 2 files, 1 MB each. All files in this form together: up to 10 MB.');
  });

  it('refuses wrong types, empty, too large and too many files before uploading anything', () => {
    deferUploads();
    renderExtension({item: item(), maxTotalUploadMb: 0});
    choose(
      new File(['x'], 'evil.svg', {type: 'image/svg+xml'}),
      new File([], 'empty.pdf', {type: 'application/pdf'}),
      new File([new Uint8Array(2 * 1024 * 1024)], 'big.pdf', {type: 'application/pdf'}),
      pdf('one.pdf'),
      pdf('two.pdf'),
      pdf('three.pdf'),
    );
    const problems = screen.getByRole('alert');
    expect(problems).toHaveTextContent('evil.svg: this type of file is not accepted.');
    expect(problems).toHaveTextContent('empty.pdf is empty.');
    expect(problems).toHaveTextContent('big.pdf is larger than 1 MB.');
    expect(problems).toHaveTextContent('three.pdf was not added: you can upload at most 2 files here.');
    expect(api.uploadFormFile).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText('Files')).toBeDisabled();
    expect(screen.getByText('Remove a file to choose a different one.')).toBeInTheDocument();
  });

  it("keeps the form's total upload allowance across questions", () => {
    deferUploads();
    renderExtension({item: item({max_file_size_mb: 5}), maxTotalUploadMb: 1});
    choose(new File([new Uint8Array(700 * 1024)], 'a.pdf', {type: 'application/pdf'}), new File([new Uint8Array(700 * 1024)], 'b.pdf', {type: 'application/pdf'}));
    expect(screen.getByRole('alert')).toHaveTextContent('b.pdf was not added: all files in this form together may be at most 1 MB.');
    choose(new File([new Uint8Array(400 * 1024)], 'c.pdf', {type: 'application/pdf'}));
    expect(screen.getByRole('alert')).toHaveTextContent('c.pdf was not added');
  });

  it('uploads with progress, blocks submitting until done, then holds the upload id; Remove deletes it', async () => {
    const pending = deferUploads();
    renderExtension({item: item({max_files: 1})});
    choose(pdf());
    expect(api.uploadFormFile).toHaveBeenCalledWith('feedback', {version_id: 'v1', field_id: 'files', file: expect.any(File)}, expect.any(Function), expect.any(AbortSignal));
    expect(screen.getByLabelText('Files')).not.toHaveAttribute('multiple');
    expect(errorOf()).toBe('Wait for your files to finish uploading.');
    act(() => pending[0].progress(0.4));
    expect(screen.getByRole('progressbar', {name: 'Uploading a.pdf'})).toHaveValue(40);
    expect(screen.getByText(/Uploading… 40%/)).toBeInTheDocument();
    await act(async () => pending[0].resolve(uploaded('u1')));
    expect(answerOf()).toEqual(['u1']);
    expect(screen.getByText(/Uploaded\./)).toBeInTheDocument();
    expect(errorOf()).toBe('');
    await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Remove a.pdf'})));
    expect(api.deleteFormUpload).toHaveBeenCalledWith('feedback', 'u1');
    expect(answerOf()).toEqual([]);
    expect(screen.queryByText('a.pdf')).toBeNull();
  });

  it('cancels an upload in flight and ignores its late result', async () => {
    const pending = deferUploads();
    renderExtension({item: item()});
    choose(pdf());
    fireEvent.click(screen.getByRole('button', {name: 'Cancel a.pdf'}));
    expect(pending[0].signal.aborted).toBe(true);
    expect(answerOf()).toEqual([]);
    await act(async () => pending[0].reject(Object.assign(new Error('canceled'), {code: 'ERR_CANCELED'})));
    expect(screen.queryByText('a.pdf')).toBeNull();
    expect(api.deleteFormUpload).not.toHaveBeenCalled();
  });

  it('shows server refusals, offers Retry after a network failure, and blocks submitting meanwhile', async () => {
    const pending = deferUploads();
    renderExtension({item: item()});
    choose(pdf('big.pdf'), pdf('net.pdf'));
    await act(async () => pending[0].reject(apiError(400, {code: 'file_too_large', detail: 'This file is too large.'})));
    await act(async () => pending[1].reject(networkError()));
    expect(screen.getByText('This file is too large.')).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Retry big.pdf'})).toBeNull();
    expect(errorOf()).toBe('Remove or retry the files that could not be uploaded.');
    fireEvent.click(screen.getByRole('button', {name: 'Retry net.pdf'}));
    expect(api.uploadFormFile).toHaveBeenCalledTimes(3);
    await act(async () => pending[2].resolve(uploaded('u2')));
    fireEvent.click(screen.getByRole('button', {name: 'Remove big.pdf'}));
    expect(answerOf()).toEqual(['u2']);
    expect(api.deleteFormUpload).not.toHaveBeenCalled();
  });

  it('keeps a file whose removal failed, and treats an already-gone upload as removed', async () => {
    const pending = deferUploads();
    renderExtension({item: item()});
    choose(pdf('a.pdf'), pdf('b.pdf'));
    await act(async () => pending[0].resolve(uploaded('u1')));
    await act(async () => pending[1].resolve(uploaded('u2')));
    api.deleteFormUpload.mockRejectedValueOnce(apiError(500));
    await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Remove a.pdf'})));
    expect(screen.getByText("We couldn't remove this file. Please try again.")).toBeInTheDocument();
    expect(answerOf()).toEqual(['u1', 'u2']);
    api.deleteFormUpload.mockRejectedValueOnce(apiError(404));
    await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Remove b.pdf'})));
    expect(answerOf()).toEqual(['u1']);
  });

  it('shows PNG and JPEG previews from local object URLs and revokes them on removal', async () => {
    const createObjectURL = vi.fn(() => 'blob:local-1');
    const revokeObjectURL = vi.fn();
    vi.stubGlobal('URL', Object.assign(URL, {createObjectURL, revokeObjectURL}));
    deferUploads();
    const {container} = renderExtension({item: item()});
    choose(new File(['png'], 'photo.png', {type: 'image/png'}), pdf());
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(container.querySelector('img')).toHaveAttribute('src', 'blob:local-1');
    fireEvent.click(screen.getByRole('button', {name: 'Cancel photo.png'}));
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:local-1');
    expect(container.querySelector('img')).toBeNull();
    vi.unstubAllGlobals();
  });

  it('lists files in a preview without any network request', () => {
    renderExtension({item: item(), preview: true});
    choose(pdf('resume.pdf'));
    expect(screen.getByText('resume.pdf')).toBeInTheDocument();
    expect(screen.getByText('Preview: files are listed here but not uploaded.')).toBeInTheDocument();
    expect(answerOf()).toEqual([expect.stringMatching(/^preview-upload-/)]);
    fireEvent.click(screen.getByRole('button', {name: 'Remove resume.pdf'}));
    expect(answerOf()).toEqual([]);
    expect(api.uploadFormFile).not.toHaveBeenCalled();
    expect(api.deleteFormUpload).not.toHaveBeenCalled();
  });

  it('cancels uploads in flight when the form goes away', () => {
    const pending = deferUploads();
    const view = renderExtension({item: item()});
    choose(pdf());
    view.unmount();
    expect(pending[0].signal.aborted).toBe(true);
  });

  it('ignores an empty choice', () => {
    renderExtension({item: item()});
    fireEvent.change(screen.getByLabelText('Files'), {target: {files: null}});
    expect(api.uploadFormFile).not.toHaveBeenCalled();
    expect(answerOf()).toEqual([]);
  });
});
