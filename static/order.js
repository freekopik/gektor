const dialog = document.querySelector('dialog');
document.querySelectorAll('[data-open]').forEach(button => {
  button.onclick = () => dialog.showModal();
});
dialog.onclick = event => {
  if (event.target === dialog && !dialog.matches(':hover')) dialog.close();
};
document.querySelector('select').onchange = event => {
  location.assign('/?state=' + event.target.value);
};

const rows = [...document.querySelectorAll('tbody tr')];
const filters = [...document.querySelectorAll('[data-filter]')];
const search = document.querySelector('input[type=search]');
const empty = document.querySelector('#empty');
function update() {
  const status = filters.find(b => b.getAttribute('aria-pressed') === 'true').dataset.filter;
  const term = search.value.trim().toLowerCase();
  for (const row of rows) {
    row.hidden = (status !== 'all' && status !== row.dataset.status)
      || !row.cells[0].textContent.toLowerCase().includes(term);
  }
  empty.hidden = rows.some(row => !row.hidden);
}
filters.forEach(button => button.onclick = () => {
  filters.forEach(b => b.setAttribute('aria-pressed', b === button));
  update();
});
if (search) search.oninput = update;
empty.querySelector('button').onclick = () => {
  search.value = '';
  filters[0].click();
};
if (search) window.addEventListener('pageshow', update);
