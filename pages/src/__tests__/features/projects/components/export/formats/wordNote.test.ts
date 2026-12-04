import {describe, expect, it} from 'vitest';
import {createProjectRowsWordBlob} from '@/features/projects/components/export/formats/wordExport';
import type {ProjectGridRow} from '@/features/projects/components/grid/contracts/projectGrid';

const row: ProjectGridRow = {
  semester_label: '2025 Spring',
  class_code: 'CAP',
  team_number: '7',
  team_name: 'Team Example',
  project_title: 'Example Project',
  organization: 'Example Org',
  industry: 'Agriculture',
  abstract: 'An abstract.',
  student_names: 'Ana Example, Ben Example',
  is_presenting: '',
};

const documentXml = async (note: string) => {
  const bytes = new Uint8Array(await createProjectRowsWordBlob([row], {title: 'Probe', note}).arrayBuffer());
  const text = new TextDecoder().decode(bytes);
  const start = text.indexOf('<w:document');
  return text.slice(start, text.indexOf('</w:document>', start));
};

/** The note paragraph's visible text, with <w:br/> as \n. */
const noteParagraphText = (xml: string) => {
  const noteHeading = xml.indexOf('>Note</w:t>');
  const paragraphStart = xml.indexOf('<w:p>', noteHeading);
  const paragraph = xml.slice(paragraphStart, xml.indexOf('</w:p>', paragraphStart) + '</w:p>'.length);
  const W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const doc = new DOMParser().parseFromString(`<root xmlns:w="${W}">${paragraph}</root>`, 'application/xml');
  return Array.from(doc.getElementsByTagNameNS(W, '*'))
    .map((node) => (node.localName === 'br' ? '\n' : node.localName === 't' ? node.textContent ?? '' : ''))
    .join('');
};

describe('Word export note', () => {
  it('keeps line breaks and spaces of a two-line note with emphasis', async () => {
    const xml = await documentXml('<div>Line one</div><div>Line two with <strong>bold</strong> word</div>');
    const text = noteParagraphText(xml);
    expect(text).toBe('Line one\nLine two with bold word');
  });

  it('keeps the inserted-fields layout', async () => {
    const xml = await documentXml(
      '<div><div><strong>Project 1</strong></div><div><strong>Year-Semester:</strong> 2025 Spring</div>' +
        '<div><strong>Team Name:</strong> Team Example</div></div>',
    );
    const text = noteParagraphText(xml);
    expect(text).toBe('Project 1\nYear-Semester: 2025 Spring\nTeam Name: Team Example');
  });
});

