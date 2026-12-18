import {cleanup, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';
import {FormLayoutBlock} from '@/features/forms/components/fields/shell/FormLayoutBlock';
import {joinIds, questionIds} from '@/features/forms/components/fields/shell/fieldTypes';
import {layout} from '../fixtures/formFixtures';

describe('layout blocks', () => {
  afterEach(cleanup);

  it('renders sections and headings at the right levels, with plain-text descriptions', () => {
    render(
      <>
        <FormLayoutBlock item={layout('s', 'section', {label: 'Part A', text: '<b>Not bold</b>'})} level={2} />
        <FormLayoutBlock item={layout('h', 'heading', {label: 'Detail'})} level={6} />
        <FormLayoutBlock item={layout('d', 'description', {text: 'Read this.'})} level={2} />
        <FormLayoutBlock item={layout('v', 'divider')} level={2} />
      </>,
    );
    expect(screen.getByRole('heading', {level: 2, name: 'Part A'})).toBeInTheDocument();
    expect(screen.getByText('<b>Not bold</b>')).toBeInTheDocument();
    expect(screen.getByRole('heading', {level: 6, name: 'Detail'})).toBeInTheDocument();
    expect(screen.getByText('Read this.')).toHaveClass('dynamic-form-description');
    expect(screen.getByRole('separator')).toBeInTheDocument();
  });

  it('renders nothing for empty or structural items', () => {
    const {container} = render(
      <>
        <FormLayoutBlock item={layout('s', 'section', {label: ' ', text: ''})} level={2} />
        <FormLayoutBlock item={layout('d', 'description')} level={2} />
        <FormLayoutBlock item={layout('p', 'page_break')} level={2} />
        <FormLayoutBlock item={layout('t', 'text_block' as never, {text: 'x'})} level={2} />
      </>,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('builds per-instance ids and skips empty describedby parts', () => {
    expect(questionIds('df-1', 'q')).toEqual({
      input: 'df-1-q',
      label: 'df-1-q-label',
      help: 'df-1-q-help',
      error: 'df-1-q-error',
      field: 'df-1-q-field',
    });
    expect(joinIds('a', false, null, undefined, 'b')).toBe('a b');
    expect(joinIds(false)).toBeUndefined();
  });
});
