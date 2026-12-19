import {createElement} from 'react';
import type {FormLayoutItem} from '@/features/forms/api';

interface FormLayoutBlockProps {
  item: FormLayoutItem;
  /** Heading level of a section title (a heading item sits one level below). */
  level: number;
}

const headingTag = (level: number): string => `h${Math.min(6, Math.max(2, level))}`;

/** Sections, headings, descriptions and dividers: plain text that never produces an answer. */
export const FormLayoutBlock = ({item, level}: FormLayoutBlockProps) => {
  const label = item.label?.trim() ?? '';
  const text = item.text?.trim() ?? '';
  switch (item.type) {
    case 'section':
    case 'heading': {
      if (!label && !text) return null;
      const tag = headingTag(item.type === 'section' ? level : level + 1);
      return (
        <div className={`dynamic-form-${item.type}`}>
          {label ? createElement(tag, {className: `dynamic-form-${item.type}-title`}, label) : null}
          {text ? <p className="dynamic-form-text">{text}</p> : null}
        </div>
      );
    }
    case 'description':
      return text ? <p className="dynamic-form-text dynamic-form-description">{text}</p> : null;
    case 'divider':
      return <hr className="dynamic-form-divider" />;
    default:
      return null;
  }
};
