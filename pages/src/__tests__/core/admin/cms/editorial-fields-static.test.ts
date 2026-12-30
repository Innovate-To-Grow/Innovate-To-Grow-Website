import {afterEach, beforeAll, describe, expect, it, vi} from 'vitest';
import {readRepoFile} from '@/__tests__/core/adminStatic';

const script = (name: string) => window.eval(readRepoFile('src/apps/cms/static/' + name + '.js'));
const field = (id: string) => document.getElementById(id) as HTMLInputElement;
const type = (id: string, value: string) => {
  const input = field(id);
  input.value = value;
  input.dispatchEvent(new Event('input', {bubbles: true}));
};

beforeAll(() => {
  window.eval(readRepoFile('src/apps/core/static/admin/js/csp-actions.js'));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

describe('editable content in Django admin', () => {
  it('round-trips plain text, cleared labels and a false checkbox through the form and preview', async () => {
    vi.useFakeTimers();
    const post = vi.fn();
    document.body.innerHTML = '<div id="cms-blocks-container"></div><textarea id="id_blocks_json"></textarea>';
    vi.stubGlobal('CMS_INITIAL_BLOCKS', [
      {block_type: 'contact_info', data: {intro: 'Contact us', items: [{type: 'link', value: '/visit'}]}},
      {block_type: 'proposal_cards', data: {proposals: [{title: 'Project', problem: '</textarea><strong>text'}]}},
      {block_type: 'sponsor_wall', data: {}},
      {block_type: 'cta_group', data: {items: [{label: 'Home', href: '', url: '/home'}]}},
      {block_type: 'image_text', data: {body_html: 'Text'}},
    ]);
    vi.stubGlobal('ITGCmsBlockLivePreview', {isActive: () => false, isInlineVisible: () => true, post});
    for (const name of ['primitives', 'renderers', 'cms-block-editor']) script('cms/js/block-editor/' + name);

    expect(field('cms-field-0-intro').value).toBe('Contact us');
    expect(document.querySelector<HTMLSelectElement>('[data-index="0"] select')?.value).toBe('url');
    expect(field('cms-field-1-problem_label').value).toBe('Problem');
    expect(field('cms-text-field-1-proposals-0-problem').value).toBe('</textarea><strong>text');
    expect(field('cb-1-open_first').checked).toBe(true);
    expect(field('cms-field-2-year_heading').value).toBe('{year} Sponsors');
    expect(field('cms-field-3-items-0-href').value).toBe('/home');
    expect(document.querySelector<HTMLSelectElement>('[data-index="4"] select')?.value).toBe('right');

    type('cms-field-0-intro', '');
    type('cms-field-1-problem_label', 'Question');
    type('cms-text-field-1-proposals-0-problem', 'Can we help?');
    field('cb-1-open_first').click();
    type('cms-field-2-year_heading', 'Thanks to our {year} partners');
    type('cms-field-3-items-0-href', '');
    const blocks = JSON.parse(field('id_blocks_json').value);
    expect(blocks[0].data.intro).toBe('');
    expect(blocks[1].data).toMatchObject({
      open_first: false, problem_label: 'Question', proposals: [{title: 'Project', problem: 'Can we help?'}],
    });
    expect(blocks[2].data.year_heading).toBe('Thanks to our {year} partners');
    expect(blocks[3].data.items[0]).toEqual({label: 'Home', href: ''});
    await vi.advanceTimersByTimeAsync(500);
    expect(post).toHaveBeenLastCalledWith(blocks);
  });

  it('moves the social links, reveals the last heading and previews the saved footer JSON', () => {
    const updatePreview = vi.fn();
    vi.stubGlobal('ITGFooterPreview', {updatePreview});
    document.body.innerHTML = [
      '<textarea id="id_content"></textarea><textarea id="json-editor"></textarea>',
      '<textarea id="contact-html-input"></textarea><input id="copyright-input">',
      '<div id="cta-list"></div><div id="columns-list"></div><div id="social-list"></div>',
      '<div id="footer-links-list"></div>',
    ].join('');
    field('id_content').value = JSON.stringify({
      columns: [{title: 'Contact'}, {title: 'Programs', show_social_links: true, hide_title: true}],
      social_links: [{href: '/network', aria_label: 'Community', icon_class: ''}],
    });
    script('layout/js/footer/sections');
    script('layout/js/footer/footer-editor');

    const options = () => [...document.querySelectorAll<HTMLInputElement>('#columns-list input[type=checkbox]')];
    expect(options().map(el => el.checked)).toEqual([false, false, true, true]);
    options()[1].click();
    options()[2].click();
    type('copyright-input', '© {year} Alumni');
    const name = document.querySelector<HTMLInputElement>('#social-list input[type=text]')!;
    name.value = 'Our network';
    name.dispatchEvent(new Event('change', {bubbles: true}));
    const saved = JSON.parse(field('id_content').value);
    expect(saved.columns).toEqual([
      {title: 'Contact', show_social_links: true},
      {title: 'Programs', show_social_links: false, hide_title: false},
    ]);
    expect(saved.copyright).toBe('© {year} Alumni');
    expect(saved.social_links[0].aria_label).toBe('Our network');
    expect(JSON.parse(field('json-editor').value)).toEqual(saved);
    expect(updatePreview.mock.calls.at(-1)?.[2]).toEqual(saved);
  });
});
