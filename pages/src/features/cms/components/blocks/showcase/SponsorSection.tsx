import { safeHref } from '@/lib/security';
import type { SponsorYearSponsor } from './sponsors';

/** One sponsor section ("2025 Sponsors", or a customized wall's title): an optional title and a grid of logo
 * (or first-letter) cards. */
export const SponsorSection = ({
  title,
  sponsors,
  titleLevel = 2,
}: {
  title: string;
  sponsors: SponsorYearSponsor[];
  titleLevel?: 2 | 3;
}) => {
  const Title = titleLevel === 3 ? 'h3' : 'h2';
  const titleClass = titleLevel === 3 ? 'itg-subsection-title' : 'itg-section-title';

  return (
    <section className="cms-sponsor-year">
      {title && <Title className={`cms-sponsor-year-title ${titleClass}`}>{title}</Title>}
      <div className="cms-sponsor-year-grid">
        {/* Names need not be unique (two sponsors may share one), so the position is part of the key. */}
        {sponsors.map((sponsor, index) => {
          const content = (
            <>
              {sponsor.logo_url ? (
                <img
                  src={sponsor.logo_url}
                  alt={sponsor.name}
                  className="cms-sponsor-logo"
                  loading="lazy"
                />
              ) : (
                <div className="cms-sponsor-card-placeholder" aria-hidden="true">
                  {sponsor.name[0]?.toUpperCase() || '?'}
                </div>
              )}
              <span className="cms-sponsor-name">{sponsor.name}</span>
            </>
          );

          if (sponsor.website) {
            return (
              <a
                key={`${index}-${sponsor.name}`}
                href={safeHref(sponsor.website)}
                target="_blank"
                rel="noopener noreferrer"
                className="cms-sponsor-card"
              >
                {content}
              </a>
            );
          }

          return (
            <div key={`${index}-${sponsor.name}`} className="cms-sponsor-card">
              {content}
            </div>
          );
        })}
      </div>
    </section>
  );
};
