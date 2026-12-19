import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {forgetKeptFiles, rememberKeptFiles} from '@/features/forms/components/uploads/uploadEntries';
import {question} from '../../fixtures/formFixtures';
import {answerOf, renderExtension} from '../../fixtures/renderExtension';

const api = vi.hoisted(() => ({uploadFormFile: vi.fn(), deleteFormUpload: vi.fn()}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));

const pdf = (name = 'a.pdf', size = 3) => new File(['x'.repeat(size)], name, {type: 'application/pdf'});
const item = (config = {}) => question('files', 'file_upload', {label: 'Files', config: {allowed_types: ['pdf', 'png'], max_files: 2, max_file_size_mb: 1, ...config}});
const choose = (...files: File[]) => fireEvent.change(screen.getByLabelText('Files'), {target: {files}});
const uploaded = (id: string) => ({id, name: 'a.pdf', size: 3, content_type: 'application/pdf', expires_at: '', scan_status: 'pending'});

/** Each upload waits until the test settles it. */
function deferUploads(): Array<(value: unknown) => void> {
  const pending: Array<(value: unknown) => void> = [];
  api.uploadFormFile.mockImplementation(() => new Promise((resolve) => pending.push(resolve)));
  return pending;
}

// Editing an earlier response brings its files back as upload ids (with their names when the server sent them):
// they stay in the answer.
describe('FileUploadField with files of an earlier response', () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    forgetKeptFiles();
  });

  it("lists an earlier response's files, keeps them when another is added, and removes one locally", async () => {
    const pending = deferUploads();
    renderExtension({item: item({max_files: 3}), value: ['old-1', 'old-2']});
    expect(screen.getByText('Previously uploaded file 1')).toBeInTheDocument();
    expect(screen.getByText('Previously uploaded file 2')).toBeInTheDocument();
    expect(screen.getAllByText('Already attached to this response.')).toHaveLength(2);
    expect(answerOf()).toEqual(['old-1', 'old-2']);
    // They count towards the question's limit.
    choose(pdf('new.pdf'), pdf('extra.pdf'));
    expect(screen.getByRole('alert')).toHaveTextContent('extra.pdf was not added: you can upload at most 3 files here.');
    expect(answerOf()).toEqual(['old-1', 'old-2', expect.stringMatching(/^pending:/)]);
    await act(async () => pending[0](uploaded('u9')));
    expect(answerOf()).toEqual(['old-1', 'old-2', 'u9']);
    // Attached to the earlier response on the server: removing it only takes it out of this answer.
    await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Remove Previously uploaded file 1'})));
    expect(api.deleteFormUpload).not.toHaveBeenCalled();
    expect(answerOf()).toEqual(['old-2', 'u9']);
    expect(screen.queryByText('Previously uploaded file 1')).toBeNull();
    expect(screen.getByText('Previously uploaded file 2')).toBeInTheDocument();
  });

  it("shows the real names the own response sent, falling back to the old label without metadata", async () => {
    rememberKeptFiles({
      files: [{upload_id: 'old-1', name: 'Budget v2.pdf', size: 2048, content_type: 'application/pdf'}],
      other: [{upload_id: '', name: 'ignored.pdf', size: 1, content_type: ''}],
    });
    renderExtension({item: item(), value: ['old-1', 'old-2']});
    expect(screen.getByText('Budget v2.pdf')).toBeInTheDocument();
    expect(screen.getByText('Previously uploaded file 1')).toBeInTheDocument();
    expect(screen.queryByText('ignored.pdf')).toBeNull();
    await act(async () => fireEvent.click(screen.getByRole('button', {name: 'Remove Budget v2.pdf'})));
    expect(api.deleteFormUpload).not.toHaveBeenCalled();
    expect(answerOf()).toEqual(['old-2']);
  });

  it('shows nothing extra for an answer without upload ids', () => {
    renderExtension({item: item(), value: ['pending:upload-x']});
    expect(screen.queryByText(/Previously uploaded file/)).toBeNull();
  });
});
