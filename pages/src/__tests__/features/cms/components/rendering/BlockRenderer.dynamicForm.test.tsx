import {cleanup, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

import type {CMSBlock} from '@/features/cms/api';

const received = vi.hoisted(() => ({props: [] as Array<Record<string, unknown>>}));

vi.mock('@/features/forms', () => ({
  DynamicForm: (props: Record<string, unknown>) => {
    received.props.push(props);
    return <div data-testid="dynamic-form">{String(props.slug)}</div>;
  },
}));

import {BlockRenderer} from '@/features/cms/components/rendering/BlockRenderer';

const block = (sortOrder: number, slug = 'feedback'): CMSBlock => ({
  block_type: 'dynamic_form',
  sort_order: sortOrder,
  data: {form_slug: slug, width: 'wide', show_progress: false},
});

describe('BlockRenderer dynamic_form blocks', () => {
  afterEach(() => {
    cleanup();
    received.props = [];
  });

  it('places each form block on its page with its position', () => {
    render(<BlockRenderer blocks={[block(2), block(5, 'apply')]} pageRoute="/about" />);
    expect(screen.getAllByTestId('dynamic-form')).toHaveLength(2);
    expect(received.props[0]).toMatchObject({
      slug: 'feedback',
      placement: {route: '/about', sortOrder: 2},
      mode: 'page',
      previewMode: false,
      width: 'wide',
      showProgress: false,
    });
    expect(received.props[1]).toMatchObject({slug: 'apply', placement: {route: '/about', sortOrder: 5}});
  });

  it('passes preview mode, and no placement outside a CMS page', () => {
    render(<BlockRenderer blocks={[block(0)]} previewMode />);
    expect(received.props[0]).toMatchObject({previewMode: true, placement: undefined});
  });
});
