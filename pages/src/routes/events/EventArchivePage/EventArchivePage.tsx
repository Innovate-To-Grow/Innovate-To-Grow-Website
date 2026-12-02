import {useState, useCallback, useMemo} from 'react';
import {useParams, Link} from 'react-router';
import {usePastProjectsData} from '@/features/projects/hooks/data/usePastProjectsData';
import {ScheduleGrid} from '@/features/events/components/ScheduleGrid';
import {SheetsDataTable} from '@/components/SheetsDataTable';
import {usePageTitle} from '@/hooks/usePageTitle';
import {formatSemesterLabel} from '@/lib/format';
import {EVENT_CONFIGS} from './eventConfigs';

export const EventArchivePage = () => {
    const {eventSlug} = useParams<{ eventSlug: string }>();
    // Own-property lookup: URL segments like "constructor" must not resolve to Object.prototype members.
    const config = eventSlug && Object.hasOwn(EVENT_CONFIGS, eventSlug) ? EVENT_CONFIGS[eventSlug] : undefined;
    usePageTitle(config?.title ?? 'Event Not Found', config ? undefined : {noindex: true});

    const archiveQuery = useMemo(() => {
        const match = eventSlug?.match(/^(\d{4})-(spring|fall)$/i);
        if (!match) return {};
        return {year: Number(match[1]), season: (match[2].toLowerCase() === 'spring' ? 1 : 2) as 1 | 2};
    }, [eventSlug]);
    const {rows, loading, error} = usePastProjectsData(archiveQuery);
    const trackInfos: { name: string; room: string; zoomLink: string }[] = [];

    const filteredRows = useMemo(() => {
        if (!eventSlug) {
            return rows;
        }

        const match = eventSlug.match(/^(\d{4})-(spring|fall)$/i);
        if (!match) {
            return rows;
        }

        const [, year, seasonRaw] = match;
        const season = seasonRaw.toLowerCase() === 'spring' ? 'Spring' : 'Fall';
        // Rows arrive as "2025 Fall" (usePastProjectsData formats "2025-2 Fall"); normalise either form.
        const allowedLabels = new Set([`${year} ${season}`, `${season} ${year}`]);

        return rows.filter((row) => allowedLabels.has(formatSemesterLabel(String(row['Year-Semester'] || '').trim())));
    }, [eventSlug, rows]);

    const [teamSearch, setTeamSearch] = useState('');

    const handleTeamClick = useCallback((teamNum: string) => {
        setTeamSearch(teamNum);
        document.getElementById('projects')?.scrollIntoView({behavior: 'smooth'});
    }, []);

    if (!config) {
        return (
            <div className="ea-page ea-not-found">
                <Link to="/past-events" className="itg-back-link ea-back-link">
                    <span aria-hidden="true">‹&nbsp;</span>Back to Past Events
                </Link>
                <section className="itg-empty-state" aria-labelledby="ea-not-found-title">
                    <h1 id="ea-not-found-title" className="itg-empty-state-title ea-title">Event Not Found</h1>
                    <p className="itg-empty-state-text">
                        The event archive &quot;{eventSlug}&quot; does not exist.
                    </p>
                    <div className="itg-empty-state-actions">
                        <Link to="/past-events" className="itg-btn itg-btn-primary">
                            View all past events
                        </Link>
                    </div>
                </section>
            </div>
        );
    }

    const hasSchedule = config.classes.length > 0;

    return (
        <div className="ea-page">
            <header className="ea-header">
                <Link to="/past-events" className="itg-back-link ea-back-link">
                    <span aria-hidden="true">‹&nbsp;</span>Back to Past Events
                </Link>
                <h1 className="itg-page-title ea-title">{config.title}</h1>
                <p className="itg-page-meta ea-subtitle">{config.semester} · Innovate to Grow</p>
            </header>

            {hasSchedule && (
                <section className="ea-section">
                    <h2 className="itg-section-title ea-section-title">Presentation Schedule</h2>
                    <ScheduleGrid
                        classes={config.classes}
                        rows={filteredRows}
                        trackInfos={trackInfos}
                        loading={loading}
                        error={error}
                        onTeamClick={handleTeamClick}
                    />
                </section>
            )}

            <section className="ea-section">
                <h2 className="itg-section-title ea-section-title">Projects &amp; Teams</h2>
                <SheetsDataTable
                    key={teamSearch || 'all-projects'}
                    rows={filteredRows}
                    loading={loading}
                    error={error}
                    initialSearch={teamSearch}
                />
            </section>
        </div>
    );
};
