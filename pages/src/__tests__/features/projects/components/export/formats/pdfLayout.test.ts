import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {exportProjectRowsPdf} from '@/features/projects/components/export/formats/pdfExport';
import type {ProjectGridRow} from '@/features/projects/components/grid/contracts/projectGrid';

const recorded = vi.hoisted(() => ({
  drawn: [] as Array<{page: number; size: number; text: string}>,
}));

vi.mock('jspdf', async (importOriginal) => {
  const actual = await importOriginal<typeof import('jspdf')>();
  function RecordingJsPdf(options: ConstructorParameters<typeof actual.jsPDF>[0]) {
    const pdf = new actual.jsPDF(options);
    const draw = pdf.text.bind(pdf) as (...args: unknown[]) => unknown;
    pdf.text = ((value: string | string[], ...rest: unknown[]) => {
      for (const text of Array.isArray(value) ? value : [value]) {
        recorded.drawn.push({page: pdf.getCurrentPageInfo().pageNumber, size: pdf.getFontSize(), text});
      }
      return draw(value, ...rest);
    }) as unknown as typeof pdf.text;
    pdf.save = (() => pdf) as unknown as typeof pdf.save;
    return pdf;
  }
  return {...actual, jsPDF: RecordingJsPdf};
});

const row = (overrides: Partial<ProjectGridRow> = {}): ProjectGridRow => ({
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
  ...overrides,
});

describe('PDF export layout', () => {
  beforeEach(() => {
    recorded.drawn.length = 0;
    // Logo and Open Sans unavailable: the PDF uses Helvetica (the bug does not depend on the face).
    vi.stubGlobal('fetch', vi.fn(async () => ({ok: false, arrayBuffer: async () => new ArrayBuffer(0)})));
  });
  afterEach(() => vi.unstubAllGlobals());

  it('draws every note line at the note size (9pt), also after a page break', async () => {
    const lines = Array.from({length: 60}, (_, index) => `<div>NoteLine${String(index + 1).padStart(2, '0')} text</div>`);
    await exportProjectRowsPdf([row()], 'probe', {title: 'Probe', note: lines.join('')});
    const noteTokens = recorded.drawn.filter((entry) => entry.text.startsWith('NoteLine'));
    expect(noteTokens).toHaveLength(60);
    expect(new Set(noteTokens.map((entry) => entry.size))).toEqual(new Set([9]));
  });

  it('prints the whole project title', async () => {
    const title =
      'Design and Field Validation of a Low-Cost Autonomous Irrigation Scheduling Platform Using Soil Moisture ' +
      'Sensing and Weather Forecasts for Small Almond and Pistachio Orchards in the Central Valley ENDMARKER';
    await exportProjectRowsPdf([row({project_title: title})], 'probe', {title: 'Probe'});
    expect(recorded.drawn.some((entry) => entry.text.includes('ENDMARKER'))).toBe(true);
  });
});
