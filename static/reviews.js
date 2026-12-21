(() => {
  const byId = id => document.getElementById(id);
  const api = '/api/orders/853933';
  const state = '?state=' + encodeURIComponent(document.body.dataset.state);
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
    const decisions = Object.values(reviews);
    const count = decisions.filter(r => r.decision === 'approved').length;
    byId('progress').textContent = decisions.length
      ? `Подходят — ${count} · На замену — ${decisions.length - count} · Осталось — ${buttons.length - decisions.length}`
      : `Проверьте подобранные товары и укажите, где нужна замена.`;
    for (const button of buttons) {
      const value = reviews[button.dataset.id]?.decision || '';
      button.dataset.choice = value;
      button.textContent = {approved: '✓ Подходит', replace: 'Нужна замена'}[value] || 'Проверить';
      const name = button.closest('tr').querySelector('.product strong').textContent;
      button.setAttribute('aria-label', button.textContent + ' — ' + name);
      button.disabled = false;
      button.onclick = () => openItem(button.dataset.id);
    }
    next.disabled = false;
    next.textContent = decisions.length === buttons.length ? 'Посмотреть решения' :
      (decisions.length ? 'Продолжить проверку' : 'Проверить товары') + ' →';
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
      items = data.items.filter(item => item.status === 'matched');
      render(data);
    } catch {
      byId('progress').textContent = 'Не удалось загрузить решения.';
      next.textContent = 'Повторить';
      next.onclick = load;
      next.disabled = false;
    }
  }

  const money = value => (value / 100).toLocaleString('ru-RU') + ' ₽';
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
    modal.showModal();
  }

  function updateChoice() {
    comment.required = form.elements.choice.value === 'replace';
    byId('reason').hidden = !comment.required;
    comment.disabled = !comment.required;
    comment.setCustomValidity('');
  }
  form.onchange = updateChoice;
  comment.oninput = () => comment.setCustomValidity('');
  byId('dismiss').onclick = () => modal.close();
  modal.oncancel = event => { if (saving) event.preventDefault(); };

  async function save(method) {
    if (saving) return;
    const decision = form.elements.choice.value;
    const note = comment.value.trim();
    if (method === 'PUT' && decision === 'replace' && !note) {
      comment.setCustomValidity('Укажите причину замены');
      comment.reportValidity();
      return;
    }
    const options = {method};
    if (method === 'PUT') {
      options.headers = {'Content-Type': 'application/json'};
      options.body = JSON.stringify({decision, comment: decision === 'replace' ? note : ''});
    }
    saving = true;
    byId('error').textContent = '';
    const controls = [...form.elements].filter(el => !el.disabled);
    controls.forEach(el => el.disabled = true);
    try {
      const result = await request('/items/' + current + '/review', options);
      render(result);
      modal.close();
    } catch {
      byId('error').textContent = 'Не удалось подтвердить сохранение. Повторите попытку или обновите страницу.';
    } finally {
      controls.forEach(el => el.disabled = false);
      saving = false;
    }
  }
  form.onsubmit = event => { event.preventDefault(); save('PUT'); };
  byId('undo').onclick = () => save('DELETE');
  window.addEventListener('pageshow', load);
})();
