const products = document.querySelector('#products');
const catalogStatus = document.querySelector('#catalog-status');
const checkout = document.querySelector('#checkout');
const feedback = document.querySelector('#feedback');
const cart = new Map();
const money = new Intl.NumberFormat('pt-BR', {style:'currency', currency:'BRL'});
let submitting = false;
let confirmationKey;

function element(tag, value, className) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function renderCart() {
  const lines = document.querySelector('#lines');
  lines.replaceChildren();
  let count = 0;
  let cents = 0;
  for (const {product, quantity} of cart.values()) {
    count += quantity;
    cents += Math.round(Number(product.preco) * 100) * quantity;
    const row = element('div', '', 'line');
    const remove = element('button', '−');
    remove.setAttribute('aria-label', 'Remover uma unidade de ' + product.nome);
    remove.disabled = submitting;
    remove.onclick = () => change(product, -1);
    row.append(element('span', quantity + ' × ' + product.nome), remove);
    lines.append(row);
  }
  if (!count) lines.append(element('p', 'Seu pedido está vazio.'));
  document.querySelector('#count').textContent = count;
  document.querySelector('#total').textContent = money.format(cents / 100);
  checkout.disabled = !count || submitting;
  checkout.textContent = submitting ? 'Confirmando…' : 'Confirmar pedido';
  products.querySelectorAll('button').forEach(button => { button.disabled = submitting; });
}

function change(product, delta) {
  if (submitting) return;
  const quantity = (cart.get(product.id)?.quantity || 0) + delta;
  if (quantity > 99) {
    feedback.textContent = 'O limite é de 99 unidades por café.';
    return;
  }
  if (quantity) cart.set(product.id, {product, quantity});
  else cart.delete(product.id);
  confirmationKey = undefined;
  feedback.textContent = '';
  renderCart();
}

async function load() {
  catalogStatus.textContent = 'Carregando catálogo…';
  try {
    const response = await fetch('/produtos');
    if (!response.ok) throw new Error();
    for (const product of await response.json()) {
      const card = element('article', '');
      const details = element('div', '');
      details.append(element('h3', product.nome), element('p', product.perfil + ' · 250 g'),
                     element('p', product.descricao));
      const actions = element('div', '', 'actions');
      const add = element('button', 'Adicionar');
      add.setAttribute('aria-label', 'Adicionar ' + product.nome);
      add.onclick = () => change(product, 1);
      actions.append(element('strong', money.format(product.preco)), add);
      card.append(details, actions);
      products.append(card);
    }
    catalogStatus.textContent = '';
  } catch {
    catalogStatus.textContent = 'Catálogo indisponível. ';
    const retry = element('button', 'Tentar novamente');
    retry.onclick = load;
    catalogStatus.append(retry);
  }
}

function randomId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

checkout.onclick = async () => {
  confirmationKey ||= crypto.randomUUID?.() || randomId();
  submitting = true;
  feedback.textContent = '';
  const itens = [...cart.values()].map(({product, quantity}) => ({produto_id:product.id, quantidade:quantity}));
  renderCart();
  try {
    const response = await fetch('/pedidos', {method:'POST', headers:{'Content-Type':'application/json', 'Idempotency-Key':confirmationKey},
                                             body:JSON.stringify({itens})});
    const order = await response.json().catch(() => ({}));
    if (!response.ok || !order.id) throw new Error(order.erro || 'Não foi possível confirmar o pedido. Tente novamente.');
    cart.clear();
    confirmationKey = undefined;
    feedback.textContent = 'Pedido #' + order.id + ' confirmado. Total ' + money.format(order.total) + '.';
  } catch (error) {
    feedback.textContent = error.message || 'Não foi possível confirmar o pedido.';
  } finally {
    submitting = false;
    renderCart();
  }
};
renderCart();
load();
