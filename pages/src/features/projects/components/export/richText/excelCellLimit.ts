import type {StyledRun} from './exportRichText';

/** Excel stores at most 32,767 characters in a cell. */
const EXCEL_CELL_LIMIT = 32767;
const NOTE_TRUNCATION_NOTICE = '\n… The note continues in the PDF and Word exports.';

/** Cut the note's runs to fit one Excel cell, ending with a notice when anything was dropped. */
export const fitRunsToExcelCell = (runs: StyledRun[]): StyledRun[] => {
  if (runs.reduce((total, run) => total + run.text.length, 0) <= EXCEL_CELL_LIMIT) {
    return runs;
  }
  let remaining = EXCEL_CELL_LIMIT - NOTE_TRUNCATION_NOTICE.length;
  const kept: StyledRun[] = [];
  for (const run of runs) {
    if (remaining <= 0) {
      break;
    }
    kept.push(run.text.length > remaining ? {...run, text: run.text.slice(0, remaining)} : run);
    remaining -= run.text.length;
  }
  return [...kept, {text: NOTE_TRUNCATION_NOTICE}];
};
