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

const narrowScreen = window.matchMedia('(max-width: 640px)');

function setSidebar(open) {
  const mobile = narrowScreen.matches;
  const drawerOpen = mobile && open;
  node('layout').classList.toggle('sidebar-open', drawerOpen);
  node('browse').setAttribute('aria-expanded', String(drawerOpen));
  node('sidebar').inert = mobile && !drawerOpen;
  node('viewer').inert = drawerOpen;
}

function selectPanel(name) {
  for (const panel of ['history', 'saved']) {
    node(`open-${panel}`).setAttribute('aria-pressed', String(panel === name));
    node(`${panel}-panel`).hidden = panel !== name;
  }
}

function refreshControls() {
  button.disabled = busy;
  node('mobile-shuffle').disabled = busy;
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

function loadImage(url, {cors = false} = {}) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    const timer = setTimeout(() => {
      image.onload = image.onerror = null;
      image.removeAttribute('src');
      reject(new Error('Image timed out'));
    }, 5000);
    image.onload = () => { clearTimeout(timer); resolve(image); };
    image.onerror = () => { clearTimeout(timer); reject(new Error('Image unavailable')); };
    if (cors) image.crossOrigin = 'anonymous';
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
    node('figure-view').hidden = false;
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
      const restoreFocus = !narrowScreen.matches && document.activeElement === open;
      closeMobileSidebar();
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
      closeMobileSidebar();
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

function closeMobileSidebar() {
  if (!node('layout').classList.contains('sidebar-open')) return;
  setSidebar(false);
  node('browse').focus();
}

function shuffleFromSidebar() {
  closeMobileSidebar();
  selectPanel('history');
  return shuffle();
}

button.addEventListener('click', shuffleFromSidebar);
node('mobile-shuffle').addEventListener('click', shuffleFromSidebar);
node('browse').addEventListener('click', () => {
  setSidebar(true);
  node('close-sidebar').focus();
});
node('close-sidebar').addEventListener('click', closeMobileSidebar);
node('sidebar-backdrop').addEventListener('click', closeMobileSidebar);
window.addEventListener('keydown', event => { if (event.key === 'Escape') closeMobileSidebar(); });
narrowScreen.addEventListener('change', () => setSidebar(false));
node('open-history').addEventListener('click', () => selectPanel('history'));
node('open-saved').addEventListener('click', () => selectPanel('saved'));
node('favorite').addEventListener('click', () => { if (!busy) toggleFavorite(current()); });
window.addEventListener('storage', event => {
  if (event.key !== storageKey && event.key !== null) return;
  favorites = readFavorites();
  renderSaved();
  refreshControls();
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

let xPhoto;
let xRequest = 0;

// Encode the photo itself, not the frame or a link preview. Rasterize SVGs too.
async function photoFile(url) {
  const image = await loadImage(url, {cors:true});
  const scale = Math.min(1, 1200 / Math.max(image.naturalWidth, image.naturalHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
  canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
  if (!blob) throw new Error('Could not encode the photo');
  return new File([blob], 'wikipedia-photo.png', {type:'image/png'});
}

node('share-x').addEventListener('click', async () => {
  const entry = current();
  if (!entry) return;
  const {figure, variant} = entry;
  const [imageUrl, fileUrl] = figure.images[variant];
  const caption = Array.from(figure.caption);
  const text = caption.length > 100 ? `${caption.slice(0, 99).join('')}…` : figure.caption;
  const draft = new URL('https://x.com/intent/tweet');
  draft.searchParams.set('text', text);
  draft.searchParams.set('url', fileUrl);
  node('x-compose').href = draft.href;
  const request = ++xRequest;
  xPhoto = null;
  node('x-native').hidden = true;
  node('x-copy').hidden = !navigator.clipboard?.write || !window.ClipboardItem;
  node('x-copy').disabled = node('x-save').disabled = true;
  node('x-status').textContent = 'Preparing photo…';
  node('x-share').showModal();
  try {
    const photo = await photoFile(imageUrl);
    if (request !== xRequest) return;
    xPhoto = {files:[photo], text:`${text}\n${fileUrl}`};
    node('x-copy').disabled = node('x-save').disabled = false;
    node('x-native').hidden = !(navigator.share && navigator.canShare?.({files:[photo]}));
    node('x-status').textContent = node('x-native').hidden ? 'Photo ready.' : 'Choose X if it appears in your share menu.';
  } catch {
    if (request === xRequest) node('x-status').textContent = 'Couldn’t prepare the photo. Close this dialog and try again.';
  }
});
node('x-share').addEventListener('close', () => { xRequest++; xPhoto = null; });
node('x-native').addEventListener('click', async () => {
  if (!xPhoto) return;
  try { await navigator.share(xPhoto); }
  catch (error) {
    if (error.name !== 'AbortError') node('x-status').textContent = 'Use Copy photo or Save photo instead.';
  }
});
node('x-copy').addEventListener('click', async () => {
  if (!xPhoto) return;
  try {
    await navigator.clipboard.write([new ClipboardItem({'image/png':xPhoto.files[0]})]);
    node('x-status').textContent = 'Photo copied. Open the X draft and paste it into the post.';
  } catch { node('x-status').textContent = 'Couldn’t copy the photo. Save it and attach it in X instead.'; }
});
node('x-save').addEventListener('click', () => {
  if (!xPhoto) return;
  saveBlob(xPhoto.files[0], xPhoto.files[0].name);
  node('x-status').textContent = 'Photo saved. Open the X draft and attach the file.';
});

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

node('download').addEventListener('click', async (event) => {
  event.preventDefault();
  const control = event.currentTarget;
  if (control.getAttribute('aria-disabled') === 'true') return;
  control.setAttribute('aria-disabled', 'true');
  control.textContent = 'Preparing PNG…';
  try {
    const response = await fetch(control.href);
    if (!response.ok) throw new Error('Download failed');
    const filename = response.headers.get('Content-Disposition')?.match(/filename="([^"]+)"/)?.[1] || 'wikipedia-figure.png';
    saveBlob(await response.blob(), filename);
  } catch {
    control.textContent = 'Retry download';
  } finally {
    if (control.textContent !== 'Retry download') control.textContent = 'Download PNG';
    control.removeAttribute('aria-disabled');
  }
});

setSidebar(false);
renderLists();
refreshControls();
shuffle();
