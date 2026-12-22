import type {jsPDF} from 'jspdf';
import {
    ACCENT_GOLD_RGB,
    BRAND_BLUE_RGB,
    MUTED_TEXT_RGB,
    TABLE_ALT_FILL_RGB,
    TEXT_COLOR_RGB,
    toDisplayValue,
    type ProjectGridRow,
} from '../support/exportTypes';
import {type StyledRun} from '../richText/exportRichText';
import {drawRunLine, wrapRunsToLines} from '../richText/pdfRichText';
import {type PdfTypeface} from '../support/pdfTypeface';
import type {ExportLogoAsset} from '../support/exportTypes';

const LABEL_RGB = BRAND_BLUE_RGB;
const ALT_FILL_RGB = TABLE_ALT_FILL_RGB;

// Fields shown per project, in the same order as the on-screen expanded row detail.
const detailFieldsFor = (
  row: ProjectGridRow,
  show: (value: string) => string,
): Array<{label: string; value: string}> => [
  {label: 'Year-Semester', value: show(row.semester_label) || 'N/A'},
  {
    label: 'Class / Team#',
    value: [show(row.class_code), show(row.team_number)].filter(Boolean).join(' / ') || 'N/A',
  },
  {label: 'Team Name', value: show(row.team_name) || 'N/A'},
  {label: 'Organization', value: show(row.organization) || 'N/A'},
  {label: 'Industry', value: show(row.industry) || 'N/A'},
  {label: 'Student Names', value: show(row.student_names) || 'N/A'},
  {label: 'Abstract', value: show(row.abstract) || 'N/A'},
];

export const MARGIN = 14;
export const HEADER_BOTTOM_Y = 32;
// One self-contained block per project: a brand title bar (always visible white text on blue),
// then label/value lines on an alternating tint. Every line is page-break aware, so no project
// — including the last — is ever dropped, and headings/fills always render.
const FIELD_FONT = 9;
const FIELD_LINE = FIELD_FONT * 0.5;
const LABEL_GAP = 1.5;
const BLOCK_PADDING = 3;
const TITLE_LINE_HEIGHT = 4.5;
const TITLE_BAR_HEIGHT = 9;

/** The document being written and where the next line goes. */
export interface PdfPage {
  pdf: jsPDF;
  typeface: PdfTypeface;
  logo: ExportLogoAsset | null;
  title: string;
  /** The list's name under the title ("Innovate to Grow Past Projects"). */
  heading: string;
  pageWidth: number;
  pageHeight: number;
  contentWidth: number;
  cursorY: number;
}

const setBrandTextColor = (pdf: jsPDF) => pdf.setTextColor(BRAND_BLUE_RGB[0], BRAND_BLUE_RGB[1], BRAND_BLUE_RGB[2]);
const setBodyTextColor = (pdf: jsPDF) => pdf.setTextColor(TEXT_COLOR_RGB[0], TEXT_COLOR_RGB[1], TEXT_COLOR_RGB[2]);

/** A row value as the page's font can draw it. */
const showValue = (page: PdfPage, value: string | number | null | undefined) =>
  page.typeface.drawable(toDisplayValue(value)).trim();

/** Logo, title (at most two lines) and heading over the gold rule, repeated on every page. */
export const drawPageHeader = ({pdf, typeface, logo, title, heading, pageWidth, contentWidth}: PdfPage) => {
  const logoSize = 16;
  const titleX = logo ? MARGIN + logoSize + 7 : MARGIN;
  const titleWidth = contentWidth - (logo ? logoSize + 7 : 0);

  if (logo) {
    // One alias, so every page's header reuses the same image object.
    pdf.addImage(logo.dataUrl, 'PNG', MARGIN, 8, logoSize, logoSize, 'i2g-logo');
  }

  pdf.setFont(typeface.family, 'bold');
  pdf.setFontSize(14);
  setBrandTextColor(pdf);
  const titleLines = (pdf.splitTextToSize(title, titleWidth) as string[]).slice(0, 2);
  pdf.text(titleLines, titleX, 14);

  pdf.setFont(typeface.family, 'normal');
  pdf.setFontSize(8);
  pdf.setTextColor(MUTED_TEXT_RGB[0], MUTED_TEXT_RGB[1], MUTED_TEXT_RGB[2]);
  pdf.text(heading, titleX, titleLines.length > 1 ? 25 : 21);

  // The gold rule the site draws under page headers and table headings.
  pdf.setDrawColor(ACCENT_GOLD_RGB[0], ACCENT_GOLD_RGB[1], ACCENT_GOLD_RGB[2]);
  pdf.setLineWidth(0.8);
  pdf.line(MARGIN, HEADER_BOTTOM_Y, pageWidth - MARGIN, HEADER_BOTTOM_Y);
  pdf.setLineWidth(0.2);
  setBodyTextColor(pdf);
};

/** Start a new page (with its header) when the next `heightNeeded` would run past the bottom margin. */
const ensureSpace = (page: PdfPage, heightNeeded: number) => {
  if (page.cursorY + heightNeeded > page.pageHeight - MARGIN) {
    page.pdf.addPage();
    drawPageHeader(page);
    page.cursorY = HEADER_BOTTOM_Y + 8;
  }
};

// Draw the share note's styled runs (bold/italic/underline/highlight), wrapped to the page width.
export const addRichText = (page: PdfPage, runs: StyledRun[], fontSize: number, lineHeight: number) => {
  for (const line of wrapRunsToLines(page.pdf, runs, page.contentWidth, fontSize, page.typeface.family)) {
    ensureSpace(page, lineHeight);
    drawRunLine(page.pdf, line, MARGIN, page.cursorY, fontSize, page.typeface.family);
    page.cursorY += lineHeight;
  }
};

export const addSectionHeading = (page: PdfPage, label: string) => {
  const {pdf} = page;
  ensureSpace(page, 12);
  pdf.setFillColor(BRAND_BLUE_RGB[0], BRAND_BLUE_RGB[1], BRAND_BLUE_RGB[2]);
  pdf.rect(MARGIN, page.cursorY - 2, page.contentWidth, 8, 'F');
  pdf.setFont(page.typeface.family, 'bold');
  pdf.setFontSize(10);
  pdf.setTextColor(255, 255, 255);
  pdf.text(label, MARGIN + 3, page.cursorY + 3.5);
  page.cursorY += 12;
  setBodyTextColor(pdf);
};

/** One "Label: value" field, the value wrapped and aligned just past the bold label. */
const drawField = (page: PdfPage, field: {label: string; value: string}, tinted: boolean) => {
  const {pdf, typeface} = page;
  const valueIndent = MARGIN + BLOCK_PADDING;
  const valueWidth = page.contentWidth - BLOCK_PADDING * 2;
  pdf.setFont(typeface.family, 'bold');
  pdf.setFontSize(FIELD_FONT);
  const labelText = `${field.label}: `;
  const labelWidth = pdf.getTextWidth(labelText);
  pdf.setFont(typeface.family, 'normal');
  pdf.setFontSize(FIELD_FONT);
  const wrapped = pdf.splitTextToSize(field.value, valueWidth - labelWidth) as string[];
  const lines = wrapped.length ? wrapped : [''];

  lines.forEach((line, lineIndex) => {
    ensureSpace(page, FIELD_LINE + LABEL_GAP);
    // Row tint behind the line for readability (alternates per project).
    if (tinted) {
      pdf.setFillColor(ALT_FILL_RGB[0], ALT_FILL_RGB[1], ALT_FILL_RGB[2]);
      pdf.rect(MARGIN, page.cursorY, page.contentWidth, FIELD_LINE + LABEL_GAP, 'F');
    }
    const baselineY = page.cursorY + FIELD_FONT * 0.4;
    if (lineIndex === 0) {
      pdf.setFont(typeface.family, 'bold');
      pdf.setFontSize(FIELD_FONT);
      pdf.setTextColor(LABEL_RGB[0], LABEL_RGB[1], LABEL_RGB[2]);
      pdf.text(labelText, valueIndent, baselineY);
    }
    pdf.setFont(typeface.family, 'normal');
    pdf.setFontSize(FIELD_FONT);
    setBodyTextColor(pdf);
    pdf.text(line || ' ', valueIndent + labelWidth, baselineY);
    page.cursorY += FIELD_LINE + LABEL_GAP;
  });
};

export const drawProjectBlock = (page: PdfPage, row: ProjectGridRow, index: number) => {
  const {pdf} = page;
  // Title bar: grows with the wrapped title so a long title is never cut.
  pdf.setFont(page.typeface.family, 'bold');
  pdf.setFontSize(10);
  const titleText = `Project ${index + 1}: ${showValue(page, row.project_title) || 'N/A'}`;
  const titleWidth = page.contentWidth - BLOCK_PADDING * 2;
  const titleLines = pdf.splitTextToSize(titleText, titleWidth) as string[];
  const barHeight = TITLE_BAR_HEIGHT + (titleLines.length - 1) * TITLE_LINE_HEIGHT;
  ensureSpace(page, barHeight + FIELD_LINE * 2);
  pdf.setFillColor(BRAND_BLUE_RGB[0], BRAND_BLUE_RGB[1], BRAND_BLUE_RGB[2]);
  pdf.rect(MARGIN, page.cursorY, page.contentWidth, barHeight, 'F');
  // ensureSpace may have drawn a page header (8pt, its own font): restore the title style.
  pdf.setFont(page.typeface.family, 'bold');
  pdf.setFontSize(10);
  pdf.setTextColor(255, 255, 255);
  titleLines.forEach((titleLine, lineIndex) => {
    pdf.text(titleLine, MARGIN + BLOCK_PADDING, page.cursorY + 6 + lineIndex * TITLE_LINE_HEIGHT);
  });
  page.cursorY += barHeight;

  for (const field of detailFieldsFor(row, (value) => showValue(page, value))) {
    drawField(page, field, index % 2 === 1);
  }
  // Spacing before the next project.
  page.cursorY += 2;
};
