import {afterEach, describe, expect, it} from 'vitest';

import {readRepoFile} from '@/__tests__/core/adminStatic';

afterEach(() => {
  document.body.replaceChildren();
});

function runWidget(selectId: string, eventField: string) {
  const source = readRepoFile('src/apps/mail/templates/admin/mail/widgets/ticket_select.html');
  const script = (/<script nonce="[^"]*">([\s\S]*?)<\/script>/.exec(source) as RegExpExecArray)[1]
    .replace('{{ widget.attrs.id }}', selectId)
    .replace('{{ event_field|default:"event" }}', eventField);
  window.eval(script);
}

describe('ticket_select.html', () => {
  it('filters the exclusion ticket by the exclusion event, not the main audience event', () => {
    document.body.innerHTML = `
      <select id="id_event"><option value="">-</option><option value="EVT-A" selected>A</option></select>
      <select id="id_exclude_event"><option value="">-</option><option value="EVT-B" selected>B</option><option value="EVT-A">A</option></select>
      <select id="id_exclude_ticket" name="exclude_ticket">
        <option value="">---------</option>
        <option value="TKT-A" data-event="EVT-A">Fall General</option>
        <option value="TKT-B" data-event="EVT-B" selected>Spring Judge</option>
      </select>`;
    runWidget('id_exclude_ticket', 'exclude_event');
    const select = document.getElementById('id_exclude_ticket') as HTMLSelectElement;
    const judge = select.querySelector('option[value="TKT-B"]') as HTMLOptionElement;
    const fall = select.querySelector('option[value="TKT-A"]') as HTMLOptionElement;
    expect(select.value).toBe('TKT-B');
    expect(judge.hidden).toBe(false);
    expect(fall.hidden).toBe(true);

    const eventSel = document.getElementById('id_exclude_event') as HTMLSelectElement;
    eventSel.value = 'EVT-A';
    eventSel.dispatchEvent(new Event('change'));
    expect(judge.hidden).toBe(true);
    expect(fall.hidden).toBe(false);
  });
});
