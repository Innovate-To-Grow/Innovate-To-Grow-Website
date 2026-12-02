import {act, cleanup, renderHook} from '@testing-library/react';
import type {ChangeEvent} from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';

import {useProfileEditor} from '@/features/auth/components/pages/account/profile/useProfileEditor';

const mocks = vi.hoisted(() => ({upload: vi.fn()}));

vi.mock('@/features/auth/api', async () => {
  const actual = await vi.importActual<typeof import('@/features/auth/api')>('@/features/auth/api');
  return {...actual, uploadProfileImage: mocks.upload, getProfile: vi.fn(async () => ({}))};
});

afterEach(cleanup);

const pick = async (handle: (e: ChangeEvent<HTMLInputElement>) => Promise<void>, file: File) => {
  const input = document.createElement('input');
  input.type = 'file';
  Object.defineProperty(input, 'files', {value: [file], configurable: true});
  let value = 'C:\\fakepath\\photo.png';
  Object.defineProperty(input, 'value', {get: () => value, set: (v: string) => (value = v), configurable: true});
  await act(async () => {
    await handle({target: input} as unknown as ChangeEvent<HTMLInputElement>);
  });
  return input;
};

describe('profile image upload retry', () => {
  it('clears the file input after a failed upload so the same file can be chosen again', async () => {
    mocks.upload.mockRejectedValue({response: {status: 500, data: {detail: 'Profile image could not be processed.'}}});
    const {result} = renderHook(() => useProfileEditor(false));
    const input = await pick(result.current.handleImageChange, new File(['x'], 'photo.png', {type: 'image/png'}));
    expect(result.current.imageError).toBeTruthy();
    expect(input.value).toBe('');
  });

  it('clears the file input after a rejected non-image file', async () => {
    const {result} = renderHook(() => useProfileEditor(false));
    const input = await pick(result.current.handleImageChange, new File(['x'], 'doc.txt', {type: 'text/plain'}));
    expect(result.current.imageError).toBe('Please select an image file.');
    expect(input.value).toBe('');
  });
});
