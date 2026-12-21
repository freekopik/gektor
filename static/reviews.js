(() => {
  const byId = id => document.getElementById(id);
  const api = '/api/orders/853933';
  const group = byId('options');
  const state = '?state=' + encodeURIComponent(document.body.dataset.state);
  const buttons = [...document.querySelectorAll('.review-item')];
  const modal = byId('review');
  const form = byId('decision');
  const next = byId('next');
  let items, total, reviews, current, saving = false;

  async function request(path = '', options = {}) {
    const response = await fetch(api + path + state, {
      ...options, signal: AbortSignal.timeout(12000)
    });
    if (response.status === 409) throw new Error((await response.json()).error);
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.json();
  }

  // Preserve native keyboard activation and text selection inside the table.
  for (const button of buttons) {
    const row = button.closest('tr');
    row.addEventListener('click', event => {
      if (button.disabled || event.target.closest('button, a, input')) return;
      const selection = window.getSelection();
      if (selection && !selection.isCollapsed && row.contains(selection.anchorNode)) return;
      button.focus({preventScroll: true});
      button.click();
    });
  }

  function renderApproval(data) {
    const action = byId('approve');
    const error = byId('approval-error');
    error.textContent = '';
    action.disabled = data.replacementIds.length > 0;
    action.textContent = data.offerApproved ? 'Перейти к оплате' : 'Согласовать предложение';
    action.onclick = async () => {
      if (data.offerApproved) {
        byId('pay-total').textContent = money(data.totalKopecks);
        byId('checkout').showModal();
        return;
      }
      action.disabled = true;
      buttons.forEach(b => b.disabled = true);
      next.disabled = true;
      try {
        const confirmed = await request('/approval', {
          method: 'PUT', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({version: data.offerVersion})
        });
        render(confirmed);
      } catch (e) {
        await load();
        error.textContent = e.message.startsWith('Предложение') ? e.message :
          'Не удалось подтвердить согласование. Проверьте состав и повторите попытку.';
      }
    };
  }

  function render(data) {
    reviews = data.reviews;
    items = data.items.filter(item => item.status === 'matched');
    total = data.totalKopecks;
    document.querySelector('.money').textContent = money(total);
    document.querySelector('.bill strong').textContent = data.invoice.preliminary
      ? 'Предварительный счёт' : 'Счёт № ' + data.invoice.number;
    document.querySelector('.bill a.download').href = data.invoice.url;
    byId('difference').hidden = !data.priceChangeKopecks;
    byId('difference').textContent = signed(data.priceChangeKopecks) + ' к исходному счёту';
    for (const option of document.querySelectorAll('select option')) {
      if (['paid', 'shipped'].includes(option.value)) {
        option.disabled = data.paymentBlocked;
        option.textContent = option.textContent.split(' · ')[0]
          + (data.paymentBlocked ? ' · через предложение' : '');
      }
    }
    byId('bill-note').textContent = data.invoice.preliminary
      ? 'За 9 из 10 позиций. Итог может измениться.'
      : data.offerApproved ? 'Согласовано · 9 позиций' : 'Согласование охватывает все 9 позиций.';
    document.querySelector('.hero h2').textContent = data.title;
    if (data.state === 'offer') renderApproval(data);
    document.querySelector('.hero p').textContent = data.processingNote;
    const decisions = Object.values(reviews);
    const count = decisions.filter(r => r.decision === 'approved').length;
    byId('progress').textContent = decisions.length === buttons.length && data.replacementIds.length
      ? `Подходят — ${count} · На замену — ${data.replacementIds.length}`
      : decisions.length === buttons.length
      ? `Проверка завершена · Подходят — ${count} · На замену — ${decisions.length - count}`
      : decisions.length
      ? `Подходят — ${count} · На замену — ${decisions.length - count} · Осталось — ${buttons.length - decisions.length}`
      : `Проверьте подобранные товары и укажите, где нужна замена.`;
    for (const button of buttons) {
      const value = reviews[button.dataset.id]?.decision || '';
      button.dataset.choice = value;
      button.textContent = {approved: '✓ Подходит', replace: 'Нужна замена'}[value] || 'Проверить';
      const row = button.closest('tr');
      const item = items.find(i => String(i.id) === button.dataset.id);
      row.querySelector('.supplier span').textContent = item.supplierName;
      row.querySelector('.sku').textContent = item.supplierSku +
        (item.substituted ? ' · Согласованная замена' : '');
      row.cells[2].textContent = money(item.unitPriceKopecks);
      row.cells[3].querySelector('strong').textContent = money(item.lineTotalKopecks);
      const name = item.clientName;
      button.setAttribute('aria-label', button.textContent + ' — ' + name);
      button.disabled = false;
      button.onclick = () => openItem(button.dataset.id);
    }
    next.disabled = false;
    next.hidden = false;
    if (decisions.length === buttons.length && data.replacementIds.length) {
      next.textContent = 'Проверить замену →';
      next.onclick = () => openItem(String(data.replacementIds[0]));
      return;
    }
    if (decisions.length === buttons.length) {
      next.hidden = data.state === 'offer';
      next.textContent = 'К предложению →';
      next.onclick = () => location.assign('/?state=offer');
      return;
    }
    next.textContent = (decisions.length ? 'Продолжить проверку' : 'Проверить товары') + ' →';
    next.onclick = () => {
      const first = buttons.find(b => !reviews[b.dataset.id]) || buttons[0];
      openItem(first.dataset.id);
    };
  }

  async function load() {
    if (byId('approve')) byId('approve').disabled = true;
    next.disabled = true;
    buttons.forEach(b => b.disabled = true);
    try {
      render(await request());
    } catch {
      byId('progress').textContent = 'Не удалось загрузить решения.';
      next.hidden = false;
      next.textContent = 'Повторить';
      next.onclick = load;
      next.disabled = false;
    }
  }

  const money = value => (value / 100).toLocaleString('ru-RU') + ' ₽';
  const signed = value => (value > 0 ? '+' : '') + money(value);
  function nextUnchecked(id) {
    const start = items.findIndex(item => String(item.id) === id) + 1;
    return [...items.slice(start), ...items.slice(0, start)].find(item => !reviews[item.id]);
  }

  function buildOptions(item) {
    group.querySelectorAll('label').forEach(label => label.remove());
    for (const option of item.options || []) {
      if (option.sku === item.supplierSku) continue;
      const label = document.createElement('label');
      const radio = document.createElement('input');
      Object.assign(radio, {type: 'radio', name: 'sku', value: option.sku, required: true});
      const info = document.createElement('span');
      const price = document.createElement('strong');
      price.textContent = money(option.unitPriceKopecks) + ' / ' + item.unit;
      info.append(option.name, price);
      label.append(radio, info);
      group.append(label);
    }
  }

  function openItem(id, saved = false) {
    current = id;
    const item = items.find(i => String(i.id) === id);
    form.reset();
    buildOptions(item);
    byId('saved-total').hidden = !saved;
    byId('saved-total').textContent = 'Замена сохранена · Счёт ' + money(total);
    byId('ordinal').textContent = `Позиция ${items.indexOf(item) + 1} из ${items.length}`;
    byId('requested').textContent = item.clientName;
    byId('offered').textContent = item.supplierName;
    byId('price').textContent = `${item.quantity} ${item.unit} × ${money(item.unitPriceKopecks)} = ${money(item.lineTotalKopecks)}`;
    form.elements.choice.value = reviews[id]?.decision || '';
    const previous = reviews[id]?.comment;
    byId('history').hidden = !previous;
    byId('history').textContent = previous ? 'Ваш запрос — ' + previous : '';
    byId('error').textContent = '';
    byId('undo').hidden = !reviews[id];
    updateChoice();
    byId('save').textContent = nextUnchecked(id) ? 'Сохранить и продолжить →' : 'Сохранить решение';
    if (!modal.open) modal.showModal();
    else byId('dismiss').focus({preventScroll: true});
    modal.scrollTop = 0;
  }

  function updateChoice() {
    const replacing = form.elements.choice.value === 'replace';
    group.hidden = group.disabled = !replacing;
    const preview = byId('preview');
    preview.hidden = true;
    if (!group.hidden) {
      const item = items.find(i => String(i.id) === current);
      const option = item.options.find(v => v.sku === form.elements.sku.value);
      if (option) {
        const line = option.unitPriceKopecks * item.quantity;
        const diff = line - item.lineTotalKopecks;
        preview.textContent = `За ${item.quantity} ${item.unit} — ${money(line)}
Счёт после выбора — ${money(total + diff)} (${signed(diff)})`;
        preview.hidden = false;
      }
    }
  }
  form.onchange = updateChoice;
  byId('dismiss').onclick = () => modal.close();
  modal.oncancel = event => { if (saving) event.preventDefault(); };

  async function save(method) {
    if (saving) return;
    const useSku = form.elements.choice.value === 'replace';
    const options = {method};
    if (method === 'PUT') {
      options.headers = {'Content-Type': 'application/json'};
      const body = {decision: 'approved'};
      if (useSku) body.sku = form.elements.sku.value;
      options.body = JSON.stringify(body);
    }
    saving = true;
    byId('error').textContent = '';
    const controls = [...form.elements].filter(el => !el.disabled);
    controls.forEach(el => el.disabled = true);
    let following;
    try {
      const result = await request('/items/' + current + '/review', options);
      render(result);
      if (method === 'PUT') following = nextUnchecked(current);
      if (!following) modal.close();
    } catch {
      byId('error').textContent = 'Не удалось подтвердить сохранение. Повторите попытку или обновите страницу.';
    } finally {
      controls.forEach(el => el.disabled = false);
      saving = false;
    }
    if (following) openItem(String(following.id), useSku);
  }
  form.onsubmit = event => { event.preventDefault(); save('PUT'); };
  byId('undo').onclick = () => save('DELETE');
  window.addEventListener('pageshow', load);
})();
