import {afterEach, describe, expect, it, vi} from 'vitest';
import {clearLayoutCache, readLayoutCache, writeLayoutCache} from '@/features/layout/api';

describe('layout cache with blocked site data', () => {
  afterEach(() => vi.restoreAllMocks());

  it('does not throw when window.sessionStorage access throws', () => {
    vi.spyOn(window, 'sessionStorage', 'get').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    expect(() => writeLayoutCache({menus: [], footer: null})).not.toThrow();
    expect(readLayoutCache()).toBeNull();
    expect(() => clearLayoutCache()).not.toThrow();
  });
});
