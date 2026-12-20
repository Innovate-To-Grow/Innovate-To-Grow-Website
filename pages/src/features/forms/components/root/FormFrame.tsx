import type {ReactNode} from 'react';
import type {FormWidth} from './formInstance';

interface FormFrameProps {
  anchor: string;
  width: FormWidth;
  title: string;
  description: string;
  showTitle: boolean;
  showDescription: boolean;
  /** The form's own page: its title is the page's h1. */
  standalone: boolean;
  children: ReactNode;
}

/** The instance's root section: anchor id, width, and the form's title and description (plain text). */
export const FormFrame = ({anchor, width, title, description, showTitle, showDescription, standalone, children}: FormFrameProps) => {
  const titleId = `${anchor}-title`;
  const Heading = standalone ? 'h1' : 'h2';
  const visibleTitle = showTitle && title ? title : '';
  return (
    <section
      id={anchor}
      className={`dynamic-form dynamic-form--${width}`}
      aria-labelledby={visibleTitle ? titleId : undefined}
      aria-label={!visibleTitle && title ? title : undefined}
    >
      {visibleTitle ? (
        <Heading
          id={titleId}
          className={standalone ? 'itg-page-title dynamic-form-title' : 'section-title itg-section-title dynamic-form-title'}
        >
          {visibleTitle}
        </Heading>
      ) : null}
      {showDescription && description.trim() ? <p className="dynamic-form-intro">{description}</p> : null}
      {children}
    </section>
  );
};
