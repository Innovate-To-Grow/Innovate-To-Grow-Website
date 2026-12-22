import {useState, useEffect} from 'react';
import {fetchAllPastProjectArchive} from '@/features/projects/api';
import type {CompactPastProjectRow, PastProjectArchiveQuery} from '@/features/projects/api';
import type {SheetRow} from '@/components/SheetsDataTable';
import {formatSemesterLabel} from '@/lib/format';

function projectToSheetRow(p: CompactPastProjectRow): SheetRow {
    return {
        Track: String(p.track ?? ''),
        Order: String(p.presentation_order ?? ''),
        'Year-Semester': formatSemesterLabel(p.semester_label),
        Class: p.class_code,
        'Team#': p.team_number,
        TeamName: p.team_name,
        'Project Title': p.project_title,
        Organization: p.organization,
        Industry: p.industry,
        Abstract: '',
        'Student Names': p.student_names ?? '',
        'Showcase Participation': '',
        NameTitle: '',
    };
}

interface UsePastProjectsDataResult {
    rows: SheetRow[];
    loading: boolean;
    error: string | null;
}

export function usePastProjectsData(query: Pick<PastProjectArchiveQuery, 'year' | 'season'> = {}): UsePastProjectsDataResult {
    const {year, season} = query;
    const requestKey = `${year ?? ''}:${season ?? ''}`;
    // The outcome is keyed by the query that produced it, so a year/season change reports loading (and no
    // stale rows or error) until the new request settles.
    const [settled, setSettled] = useState<{key: string; rows: SheetRow[]; error: string | null} | null>(null);

    useEffect(() => {
        const controller = new AbortController();

        fetchAllPastProjectArchive({year, season}, controller.signal)
            .then((projects) => {
                if (controller.signal.aborted) return;
                setSettled({key: requestKey, rows: projects.map(projectToSheetRow), error: null});
            })
            .catch((err) => {
                if (controller.signal.aborted) return;
                setSettled({
                    key: requestKey,
                    rows: [],
                    error: err instanceof Error ? err.message : 'Failed to load past projects',
                });
            });

        return () => {
            controller.abort();
        };
    }, [season, year, requestKey]);

    const current = settled?.key === requestKey ? settled : null;
    return {rows: current?.rows ?? [], loading: !current, error: current?.error ?? null};
}
