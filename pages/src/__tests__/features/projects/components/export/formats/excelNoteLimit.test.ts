import ExcelJS from 'exceljs';
import {describe, expect, it} from 'vitest';

import {buildProjectsWorksheet} from '@/features/projects/components/export/formats/excelExport';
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
  student_names: 'Ana Example',
  is_presenting: '',
};

describe('Excel note cell limit', () => {
  it('keeps every cell within 32,767 characters for a long note', () => {
    const note = Array.from({length: 800}, (_, index) => `<div>${'word '.repeat(10)}${index}</div>`).join('');
    const sheet = buildProjectsWorksheet(new ExcelJS.Workbook(), [row], {title: 'Test', note});
    let longest = 0;
    let sawNotice = false;
    sheet.eachRow((sheetRow) => {
      const value = sheetRow.getCell(1).value as string | {richText?: Array<{text: string}>} | null;
      const text = typeof value === 'string' ? value : (value?.richText ?? []).map((run) => run.text).join('');
      longest = Math.max(longest, text.length);
      sawNotice ||= text.includes('note continues');
    });
    expect(longest).toBeGreaterThan(30000);
    expect(longest).toBeLessThanOrEqual(32767);
    expect(sawNotice).toBe(true);
  });
});
