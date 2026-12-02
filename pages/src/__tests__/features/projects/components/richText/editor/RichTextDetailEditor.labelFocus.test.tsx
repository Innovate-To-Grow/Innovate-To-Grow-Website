import {fireEvent, render, screen} from '@testing-library/react';
import {describe, expect, it} from 'vitest';

import {RichTextDetailEditor} from '@/features/projects/components/richText/editor/RichTextDetailEditor';

describe('RichTextDetailEditor label', () => {
  it('focuses the editor when its label is clicked', () => {
    render(<RichTextDetailEditor id="note" label="Curation note" value="" onChange={() => {}} />);
    fireEvent.click(screen.getByText('Curation note'));
    expect(screen.getByRole('textbox', {name: /Curation note/})).toBe(document.activeElement);
  });
});
