// Where a form is placed: several instances on one CMS page (isolated state, unique ids, own source), a CMS
// embed widget (link only), and a Login Required form seen by a guest (sign-in link back to the instance).
import {test, expect} from '../../../helpers/fixtures';
import {cmsEmbedResponse, mockCmsEmbed, mockCmsPage} from '../../../helpers';
import {LOGIN_REQUIRED, formBlock, formDefinition, formPage, instanceSelector, question} from '../support/definitions';
import {mockDynamicForm, recordApiWrites} from '../support/formMocks';

const alpha = formDefinition({
  slug: 'alpha',
  title: 'Alpha form',
  items: [question('name', 'short_text', {label: 'Your name', required: true}), question('topic', 'short_text', {label: 'Topic'})],
});
const beta = formDefinition({slug: 'beta', title: 'Beta form', items: [question('name', 'short_text', {label: 'Your name', required: true})]});

test('two forms and a repeated form on one page keep separate state, ids and sources', async ({page}) => {
  await mockCmsPage(page, 'two-forms', formPage('two-forms', [formBlock('alpha', 0), formBlock('beta', 1), formBlock('alpha', 2)]));
  const alphaMock = await mockDynamicForm(page, alpha);
  const betaMock = await mockDynamicForm(page, beta);
  await page.goto('/two-forms', {waitUntil: 'domcontentloaded'});
  const first = page.locator(instanceSelector('alpha', 0));
  const second = page.locator(instanceSelector('beta', 1));
  const repeat = page.locator(instanceSelector('alpha', 2));
  for (const form of [first, second, repeat]) await expect(form.getByRole('textbox', {name: 'Your name'})).toBeVisible();

  const duplicates = await page.evaluate(() => {
    const ids = Array.from(document.querySelectorAll('.dynamic-form [id]'), (node) => node.id);
    return ids.filter((id, index) => ids.indexOf(id) !== index);
  });
  expect(duplicates).toEqual([]);

  await first.getByRole('textbox', {name: 'Your name'}).fill('Typed in the first');
  await expect(repeat.getByRole('textbox', {name: 'Your name'})).toHaveValue('');
  await expect(second.getByRole('textbox', {name: 'Your name'})).toHaveValue('');

  await repeat.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(repeat.locator('.dynamic-form-summary')).toBeFocused();
  await expect(repeat.getByText('This question is required.').first()).toBeVisible();
  await expect(first.locator('.dynamic-form-summary')).toHaveCount(0);
  await expect(first.locator('.dynamic-form-error')).toHaveCount(0);
  await expect(second.locator('.dynamic-form-error')).toHaveCount(0);
  await expect(first.getByRole('textbox', {name: 'Your name'})).toHaveValue('Typed in the first');

  await first.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(first.locator('.dynamic-form-confirmation')).toBeVisible();
  await expect(repeat.locator('.dynamic-form-summary')).toBeVisible();
  await repeat.getByRole('textbox', {name: 'Your name'}).fill('Typed in the repeat');
  await repeat.getByRole('textbox', {name: 'Topic'}).fill('Robots');
  await repeat.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(repeat.locator('.dynamic-form-confirmation')).toBeVisible();
  await second.getByRole('textbox', {name: 'Your name'}).fill('Typed in beta');
  await second.getByRole('button', {name: 'Submit', exact: true}).click();
  await expect(second.locator('.dynamic-form-confirmation')).toBeVisible();

  expect(alphaMock.submissions.map((payload) => [payload.source, payload.answers])).toEqual([
    [{kind: 'page', route: '/two-forms', sort_order: 0}, {name: 'Typed in the first', topic: null}],
    [{kind: 'page', route: '/two-forms', sort_order: 2}, {name: 'Typed in the repeat', topic: 'Robots'}],
  ]);
  expect(betaMock.submissions.map((payload) => payload.source)).toEqual([{kind: 'page', route: '/two-forms', sort_order: 1}]);
  expect(new Set(alphaMock.submissions.map((payload) => payload.submission_key)).size).toBe(2);
});

test('each form uses its own available width and keeps questions in author order', async ({page}) => {
  const slug = 'visit';
  await mockDynamicForm(page, formDefinition({
    slug,
    title: 'Schedule a campus visit',
    description: 'Choose a visit time and share any questions for our team.',
    items: [
      question('name', 'short_text', {label: 'Your name'}),
      question('team', 'short_text', {label: 'Team'}),
      question('notes', 'paragraph', {label: 'Visit notes'}),
      question('date', 'date', {label: 'Visit date'}),
      question('time', 'time', {label: 'Visit time'}),
      question('size', 'number', {label: 'Group size'}),
    ],
  }));
  await mockCmsPage(page, slug, formPage(slug, [formBlock(slug, 0), formBlock(slug, 1, {width: 'narrow'})]));
  await page.goto('/visit', {waitUntil: 'domcontentloaded'});
  const standard = page.locator(instanceSelector(slug, 0));
  const narrow = page.locator(instanceSelector(slug, 1));
  const bounds = (form: typeof standard, label: string) => form.getByLabel(label, {exact: true}).evaluate((input) => {
    const {left, right, top, bottom} = input.getBoundingClientRect();
    return {left, right, top, bottom};
  });

  const [name, team, notes, date, time, size] = await Promise.all(
    ['Your name', 'Team', 'Visit notes', 'Visit date', 'Visit time', 'Group size'].map((label) => bounds(standard, label)),
  );
  expect(name.top).toBeCloseTo(team.top, 0);
  expect(team.left).toBeGreaterThan(name.right);
  expect(notes.top).toBeGreaterThan(name.bottom);
  expect(notes.left).toBeCloseTo(name.left, 0);
  expect(notes.right).toBeCloseTo(team.right, 0);
  expect(date.top).toBeGreaterThan(notes.bottom);
  expect(date.top).toBeCloseTo(time.top, 0);
  expect(time.left).toBeGreaterThan(date.right);
  expect(size.top).toBeCloseTo(date.top, 0);
  expect(size.left).toBeGreaterThan(time.right);
  expect(size.right).toBeCloseTo(notes.right, 0);

  const first = await bounds(narrow, 'Your name');
  const second = await bounds(narrow, 'Team');
  expect(second.top).toBeGreaterThan(first.bottom);
  expect(second.left).toBeCloseTo(first.left, 0);

  await standard.getByLabel('Your name').focus();
  await page.keyboard.press('Tab');
  await expect(standard.getByLabel('Team')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(standard.getByLabel('Visit notes')).toBeFocused();
});

test('an embedded form shows only a link to the form on the site', async ({page}) => {
  const writes = recordApiWrites(page);
  const meReads: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/me/')) meReads.push(request.url());
  });
  await mockDynamicForm(page, formDefinition({slug: 'workshop', title: 'Workshop sign-up', access: {...LOGIN_REQUIRED, allowed_email_domains: []}}));
  await mockCmsEmbed(page, 'form-widget', cmsEmbedResponse({blocks: [formBlock('workshop', 0)]}));
  await page.goto('/_embed/form-widget', {waitUntil: 'domcontentloaded'});

  // An embed widget has no page route, so the instance has no placement (its anchor has no sort order).
  const form = page.locator('#dynamic-form-workshop');
  await expect(form.getByRole('heading', {name: 'Workshop sign-up'})).toBeVisible();
  await expect(form.getByText('This form opens on the Innovate to Grow website.')).toBeVisible();
  const link = form.getByRole('link', {name: 'Open form (opens in a new tab)'});
  const origin = new URL(page.url()).origin;
  await expect(link).toHaveAttribute('href', `${origin}/forms/workshop`);
  await expect(link).toHaveAttribute('target', '_blank');
  await expect(link).toHaveAttribute('rel', /noopener/);
  await expect(form.locator('input, textarea, select, form')).toHaveCount(0);
  expect(meReads).toEqual([]);
  expect(writes).toEqual([]);
});

test('a guest sees a sign-in link that returns to this form instance', {tag: '@core'}, async ({page}) => {
  const meReads: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/me/')) meReads.push(request.url());
  });
  await mockDynamicForm(page, formDefinition({slug: 'members', title: 'Members only', access: {...LOGIN_REQUIRED, allowed_email_domains: []}}));
  await mockCmsPage(page, 'apply', formPage('apply', [formBlock('members', 3)]));
  await page.goto('/apply?ref=news', {waitUntil: 'domcontentloaded'});

  const form = page.locator(instanceSelector('members', 3));
  await expect(form.getByText('Sign in to respond to this form.')).toBeVisible();
  await expect(form.getByRole('textbox')).toHaveCount(0);
  const signIn = form.getByRole('link', {name: 'Sign in', exact: true});
  const expected = `/login?returnTo=${encodeURIComponent('/apply?ref=news#dynamic-form-members-3')}`;
  await expect(signIn).toHaveAttribute('href', expected);
  await signIn.click();
  await expect(page).toHaveURL((url) => url.pathname === '/login' && url.searchParams.get('returnTo') === '/apply?ref=news#dynamic-form-members-3');
  expect(meReads).toEqual([]);
});
