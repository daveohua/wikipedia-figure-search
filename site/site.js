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

function selectPanel(name) {
  for (const panel of ['history', 'saved']) {
    node(`open-${panel}`).setAttribute('aria-pressed', String(panel === name));
    node(`${panel}-panel`).hidden = panel !== name;
  }
}

function refreshControls() {
  button.disabled = busy;
  node('open-saved').textContent = `Saved (${favorites.size})`;
  const saved = current() && favorites.has(favoriteKey(current()));
  node('favorite').setAttribute('aria-pressed', String(Boolean(saved)));
  node('favorite').textContent = saved ? '★ Favorited' : '☆ Favorite';
  for (const control of node('sidebar').querySelectorAll('.nav-list button')) control.disabled = busy;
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

async function shareUrl(figure, fallback) {
  if (figure.permalink) return new URL(figure.permalink, location.origin).href;
  // Favorites saved before permalinks were added already contain the same row data.
  try {
    const row = [figure.title, figure.filename, figure.caption, figure.alt];
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(row)));
    const key = Array.from(new Uint8Array(digest).slice(0, 12), byte => byte.toString(16).padStart(2, '0')).join('');
    return new URL(`/figure/${key}`, location.origin).href;
  } catch { return fallback; }
}

function fitFigure() {
  const view = node('figure-view');
  if (view.hidden) return;
  const thumbnail = node('figure');
  const caption = thumbnail.querySelector('figcaption');
  const sources = view.querySelector('.sources');
  const gap = parseFloat(getComputedStyle(view.querySelector('.figure-content')).rowGap) || 0;
  // Give the whole caption its natural height and leave room for a small image.
  const minimum = caption.offsetHeight + sources.offsetHeight + gap + 66;
  view.style.setProperty('--figure-min-height', `${minimum}px`);
}

const figureResize = new ResizeObserver(fitFigure);
figureResize.observe(node('figure').querySelector('figcaption'));
figureResize.observe(node('figure-view').querySelector('.sources'));
window.addEventListener('resize', fitFigure);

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
    share.searchParams.set('url', await shareUrl(figure, fileUrl));
    node('share-x').href = share.href;
    node('figure-view').hidden = false;
    fitFigure();
    node('viewer').scrollTop = 0;
    node('count').textContent = `${figure.count.toLocaleString()} figures in this sample`;
    return {figure, variant};
  }
  return null;
}

function pushFigure(entry) {
  history.push(entry);
  if (history.length > 128) history.shift();
  position = history.length - 1;
  renderLists();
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

function openHistory(target) {
  if (!history[target] || target === position) return;
  return navigate('Loading figure…', async () => {
    const {figure, variant} = history[target];
    const entry = await showFigure(figure, variant);
    if (!entry) return 'This image is unavailable.';
    history[target] = entry;
    position = target;
    renderLists();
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
    renderSaved();
  } catch {
    status.textContent = 'Couldn’t update favorites in this browser.';
  }
  refreshControls();
}

function listButton({figure, variant}, open) {
  const control = document.createElement('button');
  control.type = 'button';
  control.className = 'action nav-item';
  const title = document.createElement('strong');
  title.textContent = figure.title || figure.filename;
  const caption = document.createElement('span');
  caption.textContent = figure.caption;
  const thumbnail = document.createElement('span');
  thumbnail.className = 'nav-thumbnail';
  const image = document.createElement('img');
  image.alt = '';
  image.loading = 'lazy';
  image.decoding = 'async';
  image.src = figure.images[variant][0];
  image.addEventListener('error', () => image.remove(), {once:true});
  thumbnail.append(image);
  const label = document.createElement('span');
  label.className = 'nav-label';
  label.append(title, caption);
  control.append(thumbnail, label);
  control.addEventListener('click', open);
  return control;
}

function renderHistory() {
  const items = history.map((entry, index) => {
    const item = document.createElement('li');
    const open = listButton(entry, async () => {
      const restoreFocus = document.activeElement === open;
      await openHistory(index);
      if (restoreFocus) node('history-list').querySelector(`[data-history-index="${index}"]`)?.focus({preventScroll:true});
    });
    open.dataset.historyIndex = index;
    if (index === position) open.setAttribute('aria-current', 'true');
    item.append(open);
    return item;
  }).reverse();
  node('history-list').replaceChildren(...items);
  node('history-empty').hidden = items.length > 0;
}

function renderSaved() {
  const items = [...favorites.values()].reverse().map(entry => {
    const {figure} = entry;
    const item = document.createElement('li');
    const open = listButton(entry, () => {
      navigate('Opening saved figure…', async () => {
        if (current() && favoriteKey(current()) === favoriteKey(entry)) return;
        const loaded = await showFigure(figure, entry.variant);
        if (!loaded) return 'This saved image is unavailable.';
        pushFigure(loaded);
      });
    });
    if (current() && favoriteKey(current()) === favoriteKey(entry)) open.setAttribute('aria-current', 'true');
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'action remove-saved';
    remove.textContent = '×';
    remove.setAttribute('aria-label', `Remove favorite: ${figure.title || figure.filename}`);
    remove.addEventListener('click', () => {
      toggleFavorite(entry);
      (node('saved-list').querySelector('button') || node('open-saved')).focus();
    });
    item.append(open, remove);
    return item;
  });
  node('saved-list').replaceChildren(...items);
  node('saved-empty').hidden = items.length > 0;
}

function renderLists() { renderHistory(); renderSaved(); }

button.addEventListener('click', () => {
  selectPanel('history');
  shuffle();
});
node('open-history').addEventListener('click', () => selectPanel('history'));
node('open-saved').addEventListener('click', () => selectPanel('saved'));
node('favorite').addEventListener('click', () => { if (!busy) toggleFavorite(current()); });
window.addEventListener('storage', event => {
  if (event.key !== storageKey && event.key !== null) return;
  favorites = readFavorites();
  renderSaved();
  refreshControls();
});

let arenaEntry;
let arenaPage;
let arenaDialogId = 0;
let arenaSubmitting = false;

async function arenaApi(path, body) {
  const options = body === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  };
  const response = await fetch(`/arena/${path}`, options);
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || 'Are.na is unavailable.');
    error.status = response.status;
    throw error;
  }
  return data;
}

function arenaMessage(text) { node('arena-status').textContent = text; }

function arenaDisconnected() {
  node('arena-form').hidden = true;
  node('arena-connect').hidden = false;
}

async function loadArenaChannels(page) {
  const id = arenaDialogId;
  node('arena-more').disabled = true;
  arenaMessage('Loading your channels…');
  try {
    const data = await arenaApi(`channels?page=${page}`);
    if (id !== arenaDialogId) return;
    const select = node('arena-channel');
    for (const channel of data.channels) select.add(new Option(channel.title, channel.id));
    arenaPage = data.nextPage;
    node('arena-more').hidden = !arenaPage;
    arenaMessage(select.options.length > 1 ? 'Choose a channel to save the figure.' : 'No channels found in your account.');
  } catch (error) {
    if (id !== arenaDialogId) return;
    if (error.status === 401) arenaDisconnected();
    arenaMessage(error.message);
  } finally {
    if (id === arenaDialogId) node('arena-more').disabled = false;
  }
}

async function openArena(outcome) {
  arenaEntry = current();
  if (!arenaEntry) return;
  const id = ++arenaDialogId;
  node('arena-url').value = arenaEntry.figure.images[arenaEntry.variant][0];
  node('arena-form').hidden = node('arena-result').hidden = node('arena-connect').hidden = true;
  node('arena-manual').open = false;
  node('arena-more').hidden = true;
  node('arena-channel').replaceChildren(new Option('Select a channel', ''));
  arenaPage = null;
  node('arena').showModal();
  arenaMessage('Checking Are.na connection…');
  try {
    const state = await arenaApi('status');
    if (id !== arenaDialogId) return;
    if (!state.configured) {
      arenaMessage('Direct Are.na posting isn’t configured yet.');
      node('arena-manual').open = true;
    } else if (!state.connected) {
      arenaDisconnected();
      if (outcome === 'failed') arenaMessage('Couldn’t complete Are.na sign-in. Try connecting again.');
      else if (outcome === 'cancelled') arenaMessage('Are.na sign-in was cancelled.');
      else arenaMessage('Connect your Are.na account to add this figure to a channel.');
    } else {
      node('arena-form').hidden = false;
      await loadArenaChannels(1);
    }
  } catch (error) { if (id === arenaDialogId) arenaMessage(error.message); }
}

node('add-arena').addEventListener('click', () => openArena());
node('arena').addEventListener('close', () => { arenaDialogId++; });
node('arena-connect').addEventListener('click', async () => {
  if (!arenaEntry) return;
  const id = arenaDialogId;
  node('arena-connect').disabled = true;
  try {
    const link = await shareUrl(arenaEntry.figure, '');
    const {url} = await arenaApi('connect', {key:link.split('/').pop()});
    if (id === arenaDialogId) location.assign(url);
  } catch (error) { if (id === arenaDialogId) arenaMessage(error.message); }
  finally { node('arena-connect').disabled = false; }
});
node('arena-more').addEventListener('click', () => { if (arenaPage) loadArenaChannels(arenaPage); });
node('arena-disconnect').addEventListener('click', async () => {
  try {
    await arenaApi('disconnect', {});
    if (node('arena').open) {
      arenaDisconnected();
      arenaMessage('Disconnected from Are.na.');
    }
  } catch (error) { arenaMessage(error.message); }
});
node('arena-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (arenaSubmitting || !arenaEntry) return;
  const id = arenaDialogId;
  const {figure, variant} = arenaEntry;
  const channel = node('arena-channel').value;
  if (!channel) return;
  arenaSubmitting = node('arena-submit').disabled = true;
  node('arena-result').hidden = true;
  arenaMessage('Adding the figure…');
  try {
    const link = await shareUrl(figure, '');
    const result = await arenaApi('blocks', {key:link.split('/').pop(), variant, channel});
    if (id !== arenaDialogId) return;
    arenaMessage('Block added to Are.na.');
    if (result.url) {
      node('arena-result').href = result.url;
      node('arena-result').hidden = false;
    }
  } catch (error) {
    if (id !== arenaDialogId) return;
    if (error.status === 401) arenaDisconnected();
    arenaMessage(error.message);
  } finally { arenaSubmitting = node('arena-submit').disabled = false; }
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

renderLists();
refreshControls();
const linkedFigure = /^\/figure\/[a-f0-9]{24}$/.test(location.pathname);
if (linkedFigure) {
  navigate('Opening shared figure…', async () => {
    const response = await fetch(`/api${location.pathname}`);
    if (!response.ok) return 'This shared figure is not available in this catalog.';
    const entry = await showFigure(await response.json());
    if (!entry) return 'This shared image is unavailable.';
    pushFigure(entry);
    const arenaOutcome = new URLSearchParams(location.search).get('arena');
    if (['connected', 'cancelled', 'failed'].includes(arenaOutcome)) {
      window.history.replaceState(null, '', location.pathname);
      openArena(arenaOutcome);
    }
  });
} else {
  shuffle();
}
