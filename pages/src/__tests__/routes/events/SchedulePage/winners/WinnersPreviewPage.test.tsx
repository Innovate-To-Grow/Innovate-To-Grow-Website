import {act, cleanup, render, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {WinnersPreviewPage} from '@/routes/events/SchedulePage/winners/WinnersPreviewPage';
import {winnerSections, winnersData} from './winnersFixtures';

/**
 * The admin's Winners display preview frame (/_winners-preview): it announces itself, renders the winners section the
 * trusted parent posts, acknowledges the seq it shows, and reports its height so the frame can grow and shrink.
 */
const NONCE = 'winners-preview-nonce';

const PAYLOAD = {
  ...winnersData({show_winners: true}),
  sections: winnerSections().map((section, index) => ({...section, display_order: index})),
  winners_display: {version: 1, heading: 'Winners!', grand: {show: true, style: 'card'}},
};

const message = (data: Record<string, unknown>, init: MessageEventInit = {}) =>
  new MessageEvent('message', {
    origin: window.location.origin,
    source: window.parent,
    ...init,
    data: {type: 'schedule-winners-preview', nonce: NONCE, seq: 1, payload: PAYLOAD, context: {}, ...data},
  });

const post = (event: MessageEvent) =>
  act(() => {
    window.dispatchEvent(event);
  });

describe('WinnersPreviewPage', () => {
  let postMessageSpy: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    window.history.replaceState({}, '', `/_winners-preview?nonce=${NONCE}`);
    postMessageSpy = vi.fn();
    Object.defineProperty(window, 'parent', {configurable: true, value: {postMessage: postMessageSpy}});
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    Object.defineProperty(window, 'parent', {configurable: true, value: window});
    window.history.replaceState({}, '', '/');
  });

  it('waits for the winners, announces itself and keeps out of search indexes', () => {
    render(<WinnersPreviewPage />);

    expect(screen.getByRole('status')).toHaveTextContent('Waiting for the winners…');
    expect(postMessageSpy).toHaveBeenCalledWith(
      {type: 'schedule-winners-preview-ready', nonce: NONCE},
      window.location.origin,
    );
    expect(document.querySelector('meta[name="robots"]')).toHaveAttribute('content', 'noindex');
  });

  it('renders the posted settings and acknowledges the seq it shows', async () => {
    render(<WinnersPreviewPage />);

    post(message({seq: 4}));

    expect(await screen.findByText('CAP-202: Once Upon a Spine')).toBeInTheDocument();
    expect(document.querySelector('.schedule-page-section-winners')).toHaveAttribute('data-grand-style', 'card');
    expect(document.querySelector('.schedule-winners-preview-banner')).toBeNull();
    expect(postMessageSpy).toHaveBeenCalledWith(
      {type: 'schedule-winners-preview-rendered', nonce: NONCE, seq: 4},
      window.location.origin,
    );
  });

  it('drops a message older than the one shown', async () => {
    render(<WinnersPreviewPage />);

    post(message({seq: 3, payload: {...PAYLOAD, winners_display: {heading: 'Newest'}}}));
    post(message({seq: 2, payload: {...PAYLOAD, winners_display: {heading: 'Older'}}}));

    expect(await screen.findByText('Newest')).toBeInTheDocument();
    expect(screen.queryByText('Older')).toBeNull();
    const acks = postMessageSpy.mock.calls.filter(([data]) => data.type === 'schedule-winners-preview-rendered');
    expect(acks.map(([data]) => data.seq)).toEqual([3]);
  });

  it.each([
    ['a wrong nonce', message({nonce: 'other'})],
    ['another window', message({}, {source: null})],
    ['an untrusted origin', message({}, {origin: 'https://evil.example'})],
    ['another message type', message({type: 'cms-footer-preview'})],
    ['no seq', message({seq: 'one'})],
    ['no payload', message({payload: null})],
  ])('ignores %s', (_label, event) => {
    render(<WinnersPreviewPage />);

    post(event);

    expect(screen.getByRole('status')).toHaveTextContent('Waiting for the winners…');
    expect(postMessageSpy).not.toHaveBeenCalledWith(
      expect.objectContaining({type: 'schedule-winners-preview-rendered'}),
      expect.anything(),
    );
  });

  it('says above the section when visitors would not see it', async () => {
    render(<WinnersPreviewPage />);

    post(message({payload: {...PAYLOAD, show_winners: false}}));

    const banner = await screen.findByText(/Preview only/);
    expect(banner.parentElement).toHaveTextContent('Show winners is off: visitors see no winners section.');
    expect(screen.getByText('CAP-202: Once Upon a Spine')).toBeInTheDocument();
  });

  it('renders the custom HTML blocks being edited at their positions, even while visitors would not see them', async () => {
    const blocks = [
      {id: 'end', position: 'end_of_section', html: '<p>Thanks to our judges</p>', enabled: true},
      {id: 'top', position: 'before_heading', html: '<p class="itg-well">Congratulations!</p>', enabled: true},
    ];
    const winnersDisplay = {...PAYLOAD.winners_display, custom_html: blocks};
    render(<WinnersPreviewPage />);

    post(message({payload: {...PAYLOAD, show_winners: false, winners_display: winnersDisplay}}));

    expect(await screen.findByText('Congratulations!')).toHaveClass('itg-well');
    const section = document.querySelector('.schedule-page-section-winners') as HTMLElement;
    expect(section.firstElementChild).toHaveAttribute('data-custom-html-position', 'before_heading');
    expect(section.lastElementChild).toHaveTextContent('Thanks to our judges');
    expect(screen.getByText(/Preview only/)).toBeInTheDocument();
  });

  it('applies the text sizes being edited and follows each newer message, on top of the chosen style', async () => {
    const sized = (seq: number, sizes: Record<string, string>) =>
      message({seq, payload: {...PAYLOAD, winners_display: {...PAYLOAD.winners_display, sizes}}});
    const section = () => document.querySelector('.schedule-page-section-winners') as HTMLElement;
    const scale = (property: string) => section().style.getPropertyValue(property);
    render(<WinnersPreviewPage />);

    post(sized(1, {heading: 'large', track: 'small'}));

    await screen.findByText('CAP-202: Once Upon a Spine');
    expect(section().dataset).toMatchObject({grandStyle: 'card', headingSize: 'large', trackSize: 'small'});
    expect([scale('--winners-heading-scale'), scale('--winners-track-scale')]).toEqual(['1.25', '0.875']);

    post(sized(2, {grand_winner: 'extra_large'}));

    await waitFor(() => expect(section().dataset.grandWinnerSize).toBe('extra_large'));
    expect(section().dataset.headingSize).toBeUndefined();
    expect(section().dataset.trackSize).toBeUndefined();
    expect([scale('--winners-heading-scale'), scale('--winners-grand-winner-scale')]).toEqual(['', '1.5']);

    post(sized(3, {}));

    await waitFor(() => expect(section().dataset.grandWinnerSize).toBeUndefined());
    expect(scale('--winners-grand-winner-scale')).toBe('');
    const acks = () =>
      postMessageSpy.mock.calls
        .filter(([data]) => data.type === 'schedule-winners-preview-rendered')
        .map(([data]) => data.seq);
    await waitFor(() => expect(acks()).toEqual([1, 2, 3]));
  });

  it('reports the height of its content, so the frame can also shrink', async () => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({bottom: 321} as DOMRect);
    render(<WinnersPreviewPage />);

    post(message({}));

    await waitFor(() =>
      expect(postMessageSpy).toHaveBeenCalledWith(
        {type: 'schedule-winners-preview-resize', nonce: NONCE, height: 321},
        window.location.origin,
      ),
    );
  });
});
