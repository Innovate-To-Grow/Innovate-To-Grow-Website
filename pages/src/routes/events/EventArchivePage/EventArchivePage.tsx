import {useState, useCallback, useMemo, useEffect} from 'react';
import {useParams, Link} from 'react-router';
import {fetchEventArchive, type EventArchiveResponse} from '@/features/cms/api';
import {useLayout, useSiteName} from '@/hooks/useLayout';
import {usePastProjectsData} from '@/features/projects/hooks/data/usePastProjectsData';
import {ScheduleGrid} from '@/features/events/components/ScheduleGrid';
import {SheetsDataTable} from '@/components/SheetsDataTable';
import {LoadingIndicator} from '@/components/LoadingIndicator';
import {usePageTitle} from '@/hooks/usePageTitle';
import {formatSemesterLabel} from '@/lib/format';

const useArchiveIndex = () => useLayout().site?.event_archive_index ?? {route: '/past-events', title: 'Past Events'};

const BackLink = () => {
  const index = useArchiveIndex();
  return (
    <Link to={index.route} className="itg-back-link ea-back-link">
      <span aria-hidden="true">‹&nbsp;</span>{`Back to ${index.title}`}
    </Link>
  );
};

const MissingArchive = ({slug}: {slug: string}) => {
  const index = useArchiveIndex();
  usePageTitle('Event Not Found', {noindex: true});
  return (
    <div className="ea-page ea-not-found">
      <BackLink />
      <section className="itg-empty-state" aria-labelledby="ea-not-found-title">
        <h1 id="ea-not-found-title" className="itg-empty-state-title ea-title">Event Not Found</h1>
        <p className="itg-empty-state-text">The event archive &quot;{slug}&quot; does not exist.</p>
        <div className="itg-empty-state-actions">
          <Link to={index.route} className="itg-btn itg-btn-primary">
            {index.route === '/past-events' ? 'View all past events' : index.title}
          </Link>
        </div>
      </section>
    </div>
  );
};

const ArchiveContent = ({archive}: {archive: EventArchiveResponse}) => {
  const {year, season, title} = archive;
  const seasonName = season === 1 ? 'Spring' : 'Fall';
  // Keep the semester in a single text run to preserve the legacy spacing of the year.
  const semesterLabel = `${seasonName} ${year}`;
  const siteName = useSiteName();
  usePageTitle(title);
  const {rows, loading, error} = usePastProjectsData({year, season});
  const filteredRows = useMemo(() => {
    const allowed = new Set([`${year} ${seasonName}`, semesterLabel]);
    return rows.filter(row => allowed.has(formatSemesterLabel(String(row['Year-Semester'] || '').trim())));
  }, [year, seasonName, semesterLabel, rows]);
  const classes = useMemo(() => archive.classes.map(cls => ({
    code: cls.code,
    label: cls.label,
    startTime: cls.start_time,
    slotMinutes: cls.slot_minutes,
    orderCount: cls.order_count,
    trackLabels: cls.track_labels,
    trackCount: cls.track_labels.length,
  })), [archive.classes]);

  const [teamSearch, setTeamSearch] = useState('');
  const handleTeamClick = useCallback((teamNum: string) => {
    setTeamSearch(teamNum);
    document.getElementById('projects')?.scrollIntoView({behavior: 'smooth'});
  }, []);

  return (
    <div className="ea-page">
      <header className="ea-header">
        <BackLink />
        <h1 className="itg-page-title ea-title">{title}</h1>
        <p className="itg-page-meta ea-subtitle">{semesterLabel}{` · ${siteName}`}</p>
      </header>

      {classes.length > 0 && (
        <section className="ea-section">
          <h2 className="itg-section-title ea-section-title">{archive.schedule_heading}</h2>
          <ScheduleGrid classes={classes} rows={filteredRows} trackInfos={[]} loading={loading}
            error={error} onTeamClick={handleTeamClick} />
        </section>
      )}

      <section className="ea-section">
        <h2 className="itg-section-title ea-section-title">{archive.projects_heading}</h2>
        <SheetsDataTable key={teamSearch || 'all-projects'} rows={filteredRows} loading={loading}
          error={error} initialSearch={teamSearch} />
      </section>
    </div>
  );
};

const ArchiveLoader = ({slug}: {slug: string}) => {
  const [result, setResult] = useState<EventArchiveResponse | 'missing' | 'error' | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    fetchEventArchive(slug, controller.signal).then(archive => {
      if (!controller.signal.aborted) setResult(archive);
    }).catch(error => {
      if (!controller.signal.aborted) setResult(error?.response?.status === 404 ? 'missing' : 'error');
    });
    return () => controller.abort();
  }, [slug, attempt]);

  if (!result) return <div role="status"><LoadingIndicator label="Loading event…" /></div>;
  if (result === 'missing') return <MissingArchive slug={slug} />;
  if (result === 'error') {
    return (
      <div className="ea-page" role="alert">
        <BackLink />
        <p>Unable to load this event archive.</p>
        <button type="button" className="itg-btn itg-btn-outline" onClick={() => {
          setResult(null);
          setAttempt(value => value + 1);
        }}>Try again</button>
      </div>
    );
  }
  return <ArchiveContent archive={result} />;
};

export const EventArchivePage = () => {
  const {eventSlug = ''} = useParams<{eventSlug: string}>();
  if (!/^[1-9]\d{3}-(spring|fall)$/.test(eventSlug)) return <MissingArchive slug={eventSlug} />;
  // A route change discards both prior term data and any team search.
  return <ArchiveLoader key={eventSlug} slug={eventSlug} />;
};
