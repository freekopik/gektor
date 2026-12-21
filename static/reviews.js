(() => {
  const byId = id => document.getElementById(id);
  const api = '/api/orders/853933';
  const choosing = document.body.dataset.choosing === '1';
  const replacementPage = '/?state=matching&view=replacements';
  const state = '?state=' + encodeURIComponent(document.body.dataset.state)
    + (choosing ? '&view=replacements' : '');
  const buttons = [...document.querySelectorAll('.review-item')];
  const modal = byId('review');
  const form = byId('decision');
  const comment = form.querySelector('textarea');
  const next = byId('next');
  let items, reviews, current, saving = false;

  async function request(path = '', options = {}) {
    const response = await fetch(api + path + state, {
      ...options, signal: AbortSignal.timeout(12000)
    });
    if (response.status === 409) location.replace('/?state=matching');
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

  function render(data) {
    reviews = data.reviews;
    for (const option of document.querySelectorAll('select option')) {
      if (['paid', 'shipped'].includes(option.value)) {
        option.disabled = data.paymentBlocked;
        option.textContent = option.textContent.split(' · ')[0]
          + (data.paymentBlocked ? ' · сначала согласуйте замены' : '');
      }
    }
    byId('bill-label').textContent = data.paymentBlocked ? 'Текущий счёт' : 'Скачать счёт';
    byId('bill-note').textContent = data.paymentBlocked ? 'Оплата недоступна до согласования замен.'
      : (data.step === 1 ? 'За 9 из 10 позиций. Итог может измениться.' : 'За 9 позиций из предложения.');
    document.querySelector('.hero p').textContent = data.processingNote;
    const decisions = Object.values(reviews);
    const count = decisions.filter(r => r.decision === 'approved').length;
    byId('progress').textContent = choosing
      ? 'Выберите аналог или оставьте прежний товар.'
      : decisions.length === buttons.length && data.paymentBlocked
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
      if (choosing) button.textContent = 'Выбрать замену';
      const name = button.closest('tr').querySelector('.product strong').textContent;
      button.setAttribute('aria-label', button.textContent + ' — ' + name);
      button.disabled = false;
      button.onclick = () => openItem(button.dataset.id);
    }
    next.disabled = false;
    if (choosing) {
      next.textContent = 'Выбрать замену →';
      next.onclick = () => openItem(buttons[0].dataset.id);
      return;
    }
    if (decisions.length === buttons.length && data.paymentBlocked) {
      next.textContent = `Выбрать замены (${data.replacementIds.length}) →`;
      next.onclick = () => location.assign(replacementPage);
      return;
    }
    if (decisions.length === buttons.length) {
      next.textContent = data.state === 'offer' ? 'Показать оплату в демо →' : 'К предложению →';
      next.onclick = () => location.assign('/?state=' + (data.state === 'offer' ? 'paid' : 'offer'));
      return;
    }
    next.textContent = (decisions.length ? 'Продолжить проверку' : 'Проверить товары') + ' →';
    next.onclick = () => {
      const first = buttons.find(b => !reviews[b.dataset.id]) || buttons[0];
      openItem(first.dataset.id);
    };
  }

  async function load() {
    next.disabled = true;
    buttons.forEach(b => b.disabled = true);
    try {
      const data = await request();
      if (data.choosingReplacements !== choosing ||
          (choosing && (data.replacementIds.length !== buttons.length ||
            buttons.some(b => !data.replacementIds.includes(+b.dataset.id))))) {
        location.reload();
        return;
      }
      items = data.items.filter(item => item.status === 'matched' && (!choosing || item.options));
      render(data);
      if (choosing && location.hash === '#continue') {
        history.replaceState(null, '', location.pathname + location.search);
        openItem(buttons[0].dataset.id);
      }
    } catch {
      byId('progress').textContent = 'Не удалось загрузить решения.';
      next.hidden = false;
      next.textContent = 'Повторить';
      next.onclick = load;
      next.disabled = false;
    }
  }

  const money = value => (value / 100).toLocaleString('ru-RU') + ' ₽';
  function nextUnchecked(id) {
    const start = items.findIndex(item => String(item.id) === id) + 1;
    return [...items.slice(start), ...items.slice(0, start)].find(item => !reviews[item.id]);
  }

  function openItem(id) {
    current = id;
    const item = items.find(i => String(i.id) === id);
    form.reset();
    byId('ordinal').textContent = `Позиция ${items.indexOf(item) + 1} из ${items.length}`;
    byId('requested').textContent = item.clientName;
    byId('offered').textContent = item.supplierName;
    byId('price').textContent = `${item.quantity} ${item.unit} × ${money(item.unitPriceKopecks)} = ${money(item.lineTotalKopecks)}`;
    form.elements.choice.value = reviews[id]?.decision || '';
    comment.value = reviews[id]?.comment || '';
    byId('error').textContent = '';
    byId('undo').hidden = !reviews[id];
    updateChoice();
    if (choosing) {
      byId('choices').hidden = true;
      for (const radio of form.elements.choice) radio.disabled = true;
      comment.disabled = true;
      byId('reason').hidden = true;
      byId('undo').hidden = true;
      byId('history').hidden = false;
      byId('history').textContent = 'Ваш запрос — ' + reviews[id].comment;
      const group = byId('options');
      group.hidden = false;
      group.querySelectorAll('label').forEach(label => label.remove());
      for (const option of item.options) {
        const label = document.createElement('label');
        const radio = document.createElement('input');
        Object.assign(radio, {type: 'radio', name: 'sku', value: option.sku, required: true});
        label.append(radio, option.sku === item.supplierSku ? 'Оставить прежний товар' : option.name);
        group.append(label);
      }
      byId('save').textContent = 'Подтвердить выбор';
    } else {
      byId('save').textContent = nextUnchecked(id) ? 'Сохранить и продолжить →' : 'Сохранить решение';
    }
    if (!modal.open) modal.showModal();
    else byId('dismiss').focus({preventScroll: true});
    modal.scrollTop = 0;
  }

  function updateChoice() {
    comment.required = form.elements.choice.value === 'replace';
    byId('reason').hidden = !comment.required;
    comment.disabled = !comment.required;
    comment.setCustomValidity('');
  }
  if (!choosing) form.onchange = updateChoice;
  comment.oninput = () => comment.setCustomValidity('');
  byId('dismiss').onclick = () => modal.close();
  modal.oncancel = event => { if (saving) event.preventDefault(); };

  async function save(method) {
    if (saving) return;
    const decision = choosing ? 'approved' : form.elements.choice.value;
    const note = comment.value.trim();
    if (method === 'PUT' && decision === 'replace' && !note) {
      comment.setCustomValidity('Укажите причину замены');
      comment.reportValidity();
      return;
    }
    const options = {method};
    if (method === 'PUT') {
      options.headers = {'Content-Type': 'application/json'};
      options.body = JSON.stringify(choosing ? {decision, sku: form.elements.sku.value}
        : {decision, comment: decision === 'replace' ? note : ''});
    }
    saving = true;
    byId('error').textContent = '';
    const controls = [...form.elements].filter(el => !el.disabled);
    controls.forEach(el => el.disabled = true);
    let following;
    try {
      const result = await request('/items/' + current + '/review', options);
      if (choosing) {
        if (result.choosingReplacements) {
          history.replaceState(null, '', replacementPage + '#continue');
          location.reload();
        } else {
          location.replace('/?state=offer');
        }
        return;
      }
      // Only the last previously unchecked line of the initial pass starts selection.
      if (result.state === 'matching' && !reviews[current] && result.paymentBlocked &&
          Object.keys(result.reviews).length === buttons.length) {
        location.assign(replacementPage);
        return;
      }
      if (result.items.some((item, i) => items[i] && item.supplierSku !== items[i].supplierSku) ||
          result.invoice.url !== document.querySelector('a.download').getAttribute('href')) {
        location.reload();
        return;
      }
      render(result);
      if (method === 'PUT') following = nextUnchecked(current);
      if (!following) modal.close();
    } catch {
      byId('error').textContent = 'Не удалось подтвердить сохранение. Повторите попытку или обновите страницу.';
    } finally {
      controls.forEach(el => el.disabled = false);
      saving = false;
    }
    if (following) openItem(String(following.id));
  }
  form.onsubmit = event => { event.preventDefault(); save('PUT'); };
  byId('undo').onclick = () => save('DELETE');
  window.addEventListener('pageshow', load);
})();
