import {cleanup, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

const received = vi.hoisted(() => ({props: null as Record<string, unknown> | null}));

vi.mock('@/features/forms', () => ({
  DynamicForm: (props: Record<string, unknown>) => {
    received.props = props;
    return <div data-testid="dynamic-form" />;
  },
}));

import {DynamicFormBlock} from '@/features/cms/components/blocks/forms/DynamicFormBlock';

describe('DynamicFormBlock', () => {
  afterEach(() => {
    cleanup();
    received.props = null;
  });

  it('renders the form by slug with its presentation options', () => {
    render(
      <DynamicFormBlock
        data={{form_slug: ' Feedback ', show_title: false, show_description: true, width: 'narrow'}}
        placement={{route: '/about', sortOrder: 1}}
      />,
    );
    expect(screen.getByTestId('dynamic-form').parentElement).toHaveClass('cms-dynamic-form');
    expect(received.props).toEqual({
      slug: 'feedback',
      placement: {route: '/about', sortOrder: 1},
      mode: 'page',
      previewMode: false,
      previewDefinition: undefined,
      showTitle: false,
      showDescription: true,
      width: 'narrow',
      showProgress: true,
    });
  });

  it('uses the draft definition only in previews, and falls back to the standard width', () => {
    const draft = {title: 'Draft'};
    render(<DynamicFormBlock data={{form_slug: 'feedback', width: 'giant', preview_definition: draft}} previewMode />);
    expect(received.props).toMatchObject({previewMode: true, previewDefinition: draft, width: 'standard'});
    cleanup();
    render(<DynamicFormBlock data={{form_slug: 'feedback', preview_definition: draft}} />);
    expect(received.props).toMatchObject({previewMode: false, previewDefinition: undefined});
    cleanup();
    render(<DynamicFormBlock data={{form_slug: 'feedback', preview_definition: ['x']}} previewMode />);
    expect(received.props).toMatchObject({previewDefinition: undefined});
  });

  it('previews a draft from the form builder before its slug is typed, but never live', () => {
    const draft = {title: 'New form'};
    render(<DynamicFormBlock data={{form_slug: '', preview_definition: draft}} previewMode />);
    expect(received.props).toMatchObject({slug: '', previewMode: true, previewDefinition: draft});
    cleanup();
    received.props = null;
    render(<DynamicFormBlock data={{form_slug: '', preview_definition: draft}} />);
    expect(screen.getByText('This form is no longer available.')).toBeInTheDocument();
    expect(received.props).toBeNull();
  });

  it('shows a notice instead of a form for a missing or invalid slug', () => {
    render(<DynamicFormBlock data={{form_slug: '../admin'}} />);
    expect(screen.getByText('This form is no longer available.')).toBeInTheDocument();
    expect(received.props).toBeNull();
    cleanup();
    render(<DynamicFormBlock data={{}} previewMode />);
    expect(screen.getByText('Choose a form to show in this block.')).toBeInTheDocument();
    cleanup();
    render(<DynamicFormBlock data={null as never} />);
    expect(screen.getByRole('region', {name: 'Dynamic form'})).toBeInTheDocument();
  });
});
