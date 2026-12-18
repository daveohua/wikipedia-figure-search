const node = (id) => document.getElementById(id);
const button = node('shuffle');
const seen = new Set();
let displayedId;
let currentImageUrl;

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

async function shuffle() {
  button.disabled = true;
  node('status').textContent = 'Finding a figure…';
  try {
    if (seen.size > 512) seen.clear();
    for (let tries = 0; tries < 8; tries++) {
      const response = await fetch('/api/random');
      if (!response.ok) throw new Error('Could not load the catalog');
      const figure = await response.json();
      if (seen.has(figure.id) || figure.id === displayedId) continue;
      seen.add(figure.id);
      for (const [variant, [imageUrl, fileUrl]] of figure.images.entries()) {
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
        currentImageUrl = imageUrl;
        node('figure-view').hidden = false;
        node('count').textContent = `${figure.count.toLocaleString()} figures in this sample`;
        node('status').textContent = '';
        displayedId = figure.id;
        return;
      }
    }
    node('status').textContent = 'Couldn’t load a new image. Try again.';
  } catch {
    node('status').textContent = 'Couldn’t load the catalog. Try again.';
  } finally { button.disabled = false; }
}

button.addEventListener('click', shuffle);
shuffle();

node('add-arena').addEventListener('click', () => {
  node('arena-url').value = currentImageUrl;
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
