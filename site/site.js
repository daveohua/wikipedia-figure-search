const node = (id) => document.getElementById(id);
const button = node('shuffle');
const seen = new Set();
const storageKey = 'figure-shuffle:favorites:v1';
let favorites = readFavorites();
const history = [];
let position = -1;
let busy = false;

function readFavorites() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || '[]');
    return new Map(saved.map(entry => [favoriteKey(entry), entry]));
  } catch { return new Map(); }
}

function favoriteKey({figure, variant}) { return figure.images[variant][1]; }
function current() { return history[position]; }

function refreshControls() {
  button.disabled = busy;
  node('back').disabled = busy || position < 1;
  node('forward').disabled = busy || position >= history.length - 1;
  node('open-saved').disabled = busy;
  node('open-saved').textContent = `Saved (${favorites.size})`;
  const saved = current() && favorites.has(favoriteKey(current()));
  node('favorite').setAttribute('aria-pressed', String(Boolean(saved)));
  node('favorite').textContent = saved ? '★ Favorited' : '☆ Favorite';
}

async function navigate(message, action) {
  if (busy) return;
  busy = true;
  refreshControls();
  node('status').textContent = message;
  try {
    node('status').textContent = await action() || '';
  } catch {
    node('status').textContent = 'Couldn’t load the figure. Try again.';
  } finally {
    busy = false;
    refreshControls();
  }
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    const timer = setTimeout(() => {
      image.onload = image.onerror = null;
      image.removeAttribute('src');
      reject(new Error('Image timed out'));
    }, 5000);
    image.onload = () => { clearTimeout(timer); resolve(image); };
    image.onerror = () => { clearTimeout(timer); reject(new Error('Image unavailable')); };
    image.src = url;
  });
}

async function showFigure(figure, preferred) {
  const choices = [...figure.images.keys()];
  if (choices.includes(preferred)) choices.unshift(...choices.splice(preferred, 1));
  for (const variant of choices) {
    const [imageUrl, fileUrl] = figure.images[variant];
    let image;
    try { image = await loadImage(imageUrl); } catch { continue; }
    image.alt = figure.alt || '';
    node('figure-image').replaceChildren(image);
    node('caption').textContent = figure.caption;
    node('article-source').hidden = !figure.article;
    if (figure.article) {
      node('article').href = figure.article;
      node('article').textContent = `${figure.title} ↗`;
    }
    node('file').href = fileUrl;
    node('download').href = `/download/${figure.id}/${variant}`;
    const share = new URL('https://x.com/intent/tweet');
    const caption = Array.from(figure.caption);
    share.searchParams.set('text', caption.length > 100 ? `${caption.slice(0, 99).join('')}…` : figure.caption);
    share.searchParams.set('url', fileUrl);
    node('share-x').href = share.href;
    node('figure-view').hidden = false;
    node('count').textContent = `${figure.count.toLocaleString()} figures in this sample`;
    return {figure, variant};
  }
  return null;
}

function pushFigure(entry) {
  history.splice(position + 1, history.length, entry);
  if (history.length > 128) history.shift();
  position = history.length - 1;
}

function shuffle() {
  return navigate('Finding a figure…', async () => {
    if (seen.size > 512) seen.clear();
    for (let tries = 0; tries < 8; tries++) {
      const response = await fetch('/api/random');
      if (!response.ok) throw new Error('Could not load the catalog');
      const figure = await response.json();
      if (seen.has(figure.id) || figure.id === current()?.figure.id) continue;
      seen.add(figure.id);
      const entry = await showFigure(figure);
      if (entry) { pushFigure(entry); return; }
    }
    return 'Couldn’t load a new image. Try again.';
  });
}

function step(offset) {
  const target = position + offset;
  if (!history[target]) return;
  return navigate('Loading figure…', async () => {
    const {figure, variant} = history[target];
    const entry = await showFigure(figure, variant);
    if (!entry) return 'This image is unavailable.';
    history[target] = entry;
    position = target;
  });
}

function toggleFavorite(entry, status = node('status')) {
  if (!entry) return;
  const key = favoriteKey(entry);
  const next = new Map(favorites);
  if (next.has(key)) next.delete(key);
  else next.set(key, entry);
  try {
    localStorage.setItem(storageKey, JSON.stringify([...next.values()]));
    favorites = next;
    status.textContent = next.has(key) ? 'Saved in this browser.' : 'Removed from favorites.';
  } catch {
    status.textContent = 'Couldn’t update favorites in this browser.';
  }
  refreshControls();
}

function renderSaved() {
  const items = [...favorites.values()].reverse().map(entry => {
    const {figure} = entry;
    const item = document.createElement('li');
    const open = document.createElement('button');
    open.type = 'button';
    open.className = 'action saved-open';
    open.textContent = figure.title ? `${figure.title} — ${figure.caption}` : figure.caption;
    open.addEventListener('click', () => {
      node('saved').close();
      navigate('Opening saved figure…', async () => {
        if (current() && favoriteKey(current()) === favoriteKey(entry)) return;
        const loaded = await showFigure(figure, entry.variant);
        if (!loaded) return 'This saved image is unavailable.';
        pushFigure(loaded);
      });
    });
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'action';
    remove.textContent = 'Remove';
    remove.setAttribute('aria-label', `Remove favorite: ${figure.title || figure.filename}`);
    remove.addEventListener('click', () => {
      toggleFavorite(entry, node('saved-status'));
      if (!favorites.has(favoriteKey(entry))) {
        renderSaved();
        (node('saved-list').querySelector('button') || node('saved').querySelector('button')).focus();
      }
    });
    item.append(open, remove);
    return item;
  });
  node('saved-list').replaceChildren(...items);
  node('saved-empty').hidden = items.length > 0;
}

button.addEventListener('click', shuffle);
node('back').addEventListener('click', () => step(-1));
node('forward').addEventListener('click', () => step(1));
node('favorite').addEventListener('click', () => { if (!busy) toggleFavorite(current()); });
node('open-saved').addEventListener('click', () => {
  node('saved-status').textContent = '';
  renderSaved();
  node('saved').showModal();
});
window.addEventListener('storage', event => {
  if (event.key !== storageKey && event.key !== null) return;
  favorites = readFavorites();
  refreshControls();
  if (node('saved').open) renderSaved();
});

node('add-arena').addEventListener('click', () => {
  const {figure, variant} = current();
  node('arena-url').value = figure.images[variant][0];
  node('arena-status').textContent = '';
  node('arena').showModal();
});
node('arena-copy').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(node('arena-url').value);
    node('arena-status').textContent = 'Copied.';
  } catch {
    node('arena-url').select();
    node('arena-status').textContent = 'Copy the selected URL.';
  }
});

node('download').addEventListener('click', async (event) => {
  event.preventDefault();
  const control = event.currentTarget;
  if (control.getAttribute('aria-disabled') === 'true') return;
  control.setAttribute('aria-disabled', 'true');
  control.textContent = 'Preparing PNG…';
  try {
    const response = await fetch(control.href);
    if (!response.ok) throw new Error('Download failed');
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || 'wikipedia-figure.png';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch {
    control.textContent = 'Retry download';
  } finally {
    if (control.textContent !== 'Retry download') control.textContent = 'Download PNG';
    control.removeAttribute('aria-disabled');
  }
});

refreshControls();
shuffle();
