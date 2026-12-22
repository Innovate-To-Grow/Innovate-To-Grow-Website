import { useEffect, useState } from 'react';
import { fetchCMSSponsors, type CMSSponsorsResponse } from '@/features/cms/api';

/** The sponsor wall (`GET /cms/sponsors/`); null while loading or after a failed request. */
export function useSponsorWall(): CMSSponsorsResponse | null {
  const [response, setResponse] = useState<CMSSponsorsResponse | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchCMSSponsors(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setResponse(result);
      })
      .catch(() => {
        // Loading or failed: the block simply renders nothing.
      });
    return () => controller.abort();
  }, []);

  return response;
}
