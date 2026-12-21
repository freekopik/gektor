(() => {
  const byId = id => document.getElementById(id);
  const api = '/api/orders/853933';
  const state = '?state=' + encodeURIComponent(document.body.dataset.state);
  const editable = document.body.dataset.payment === 'unpaid';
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
    byId('progress').textContent = !editable
      ? (decisions.length ? 'После оплаты решения доступны только для просмотра.' : 'До оплаты решений не было.')
      : decisions.length === buttons.length
      ? `Проверка завершена · Подходят — ${count} · На замену — ${decisions.length - count}`
      : decisions.length
      ? `Подходят — ${count} · На замену — ${decisions.length - count} · Осталось — ${buttons.length - decisions.length}`
      : `Проверьте подобранные товары и укажите, где нужна замена.`;
    for (const button of buttons) {
      const value = reviews[button.dataset.id]?.decision || '';
      button.hidden = !editable && !value;
      button.dataset.choice = value;
      button.textContent = {approved: '✓ Подходит', replace: 'Нужна замена'}[value] || 'Проверить';
      if (!editable && value) button.textContent = value === 'approved' ? 'Одобрено ранее' : 'Запрашивали замену';
      const name = button.closest('tr').querySelector('.product strong').textContent;
      button.setAttribute('aria-label', button.textContent + ' — ' + name);
      button.disabled = button.hidden;
      button.onclick = () => openItem(button.dataset.id);
    }
    next.disabled = false;
    next.hidden = !editable && !decisions.length;
    if (!editable) {
      next.textContent = 'Посмотреть решения';
      next.onclick = () => openItem(Object.keys(reviews)[0]);
      return;
    }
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
    if (editable) {
      byId('save').textContent = nextUnchecked(id) ? 'Сохранить и продолжить →' : 'Сохранить решение';
    } else {
      byId('history').hidden = false;
      byId('history').textContent = reviews[id].decision === 'approved'
        ? 'До оплаты вы отметили «Подходит».'
        : 'До оплаты вы запросили замену. Комментарий — ' + reviews[id].comment;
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
  form.onchange = updateChoice;
  comment.oninput = () => comment.setCustomValidity('');
  byId('dismiss').onclick = () => modal.close();
  modal.oncancel = event => { if (saving) event.preventDefault(); };

  async function save(method) {
    if (saving || !editable) return;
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
    if (following) openItem(String(following.id));
  }
  form.onsubmit = event => { event.preventDefault(); save('PUT'); };
  byId('undo').onclick = () => save('DELETE');
  window.addEventListener('pageshow', load);
})();
