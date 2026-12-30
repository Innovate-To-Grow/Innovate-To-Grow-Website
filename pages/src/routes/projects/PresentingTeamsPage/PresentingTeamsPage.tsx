import {useAppPage} from '@/hooks/useAppPage';
import {useMemo} from 'react';
import {Link} from 'react-router';
import {CurrentProjectsView} from '@/features/projects/components/views/pages/CurrentProjectsView';
import {useCurrentProjectGridData} from '@/features/projects/hooks/data/useProjectGridData.ts';

/** Names the teams, as the page's count and empty state do, where the hook's message says "projects". */
const PRESENTING_TEAMS_LOAD_ERROR = "We couldn't load the presenting teams. Please try again.";

export const PresentingTeamsPage = () => {
  const {title: pastTitle} = useAppPage('/past-projects');
  const {title, intro, empty_heading, empty_message, search_placeholder} = useAppPage('/presenting-teams');
  const {rows, loading, error, refetch, classLabels} = useCurrentProjectGridData();
  const presentingRows = useMemo(() => rows.filter((row) => row.is_presenting === 'Yes'), [rows]);

  return (
    <CurrentProjectsView
      title={title}
      lede={intro}
      rows={presentingRows}
      loading={loading}
      error={error ? PRESENTING_TEAMS_LOAD_ERROR : null}
      onRetry={refetch}
      classLabels={classLabels}
      namespace="presenting-teams"
      searchPlaceholder={search_placeholder}
      emptyTitle={empty_heading || 'No presenting teams yet'}
      emptyMessage={empty_message || ''}
      emptyActions={
        <Link className="itg-btn itg-btn-outline" to="/past-projects">
          {`Search ${pastTitle}`}
        </Link>
      }
      countLabel="teams"
    />
  );
};
