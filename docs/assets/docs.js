/* Theme, mobile menu, copy buttons, section tracking and search for the documentation pages. */
(function () {
  'use strict';

  const rootPath = document.currentScript.dataset.root;
  const root = document.documentElement;

  document.getElementById('theme').addEventListener('click', () => {
    const dark = root.classList.toggle('dark');
    localStorage.setItem('rtfs-theme', dark ? 'dark' : 'light');
  });

  const menu = document.getElementById('menu');
  const sidebar = document.getElementById('sidebar');
  function toggleMenu(open) {
    sidebar.classList.toggle('open', open);
    menu.setAttribute('aria-expanded', String(open));
  }
  menu.addEventListener('click', () => toggleMenu(!sidebar.classList.contains('open')));
  addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !sidebar.classList.contains('open')) return;
    toggleMenu(false);
    menu.focus();
  });

  for (const block of document.querySelectorAll('.code')) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Copy';
    button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(block.querySelector('code').textContent);
        button.textContent = 'Copied';
      } catch {
        button.textContent = 'Copy failed';
      }
      setTimeout(() => { button.textContent = 'Copy'; }, 1600);
    });
    block.append(button);
  }

  const tocLinks = new Map(
    Array.from(document.querySelectorAll('.toc a'), (a) => [decodeURIComponent(a.hash.slice(1)), a])
  );
  const headings = Array.from(tocLinks.keys(), (id) => document.getElementById(id)).filter(Boolean);
  function markSection() {
    const current = headings.filter((h) => h.getBoundingClientRect().top < 140).pop();
    for (const [id, link] of tocLinks) {
      if (current && id === current.id) link.setAttribute('aria-current', 'true');
      else link.removeAttribute('aria-current');
    }
  }
  if (headings.length) {
    new IntersectionObserver(markSection, { rootMargin: '-140px 0px 0px' }).observe(headings[0]);
    addEventListener('scroll', () => requestAnimationFrame(markSection), { passive: true });
  }

  const dialog = document.getElementById('search');
  const input = dialog.querySelector('input');
  const list = dialog.querySelector('ul');
  const status = dialog.querySelector('p');
  let index = null;

  async function openSearch() {
    if (!dialog.open) dialog.showModal();
    input.select();
    if (index) return;
    status.textContent = 'Loading the index.';
    try {
      const response = await fetch(`${rootPath}search-index.json`);
      if (!response.ok) throw new Error(String(response.status));
      index = await response.json();
      status.textContent = '';
      search();
    } catch {
      status.textContent = 'The search index did not load. Close this and try again.';
    }
  }

  function search() {
    const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
    list.replaceChildren();
    status.textContent = '';
    if (!index || !words.length) return;
    const hits = [];
    for (const entry of index) {
      const title = `${entry.p} ${entry.h}`.toLowerCase();
      const body = entry.b.toLowerCase();
      if (!words.every((w) => title.includes(w) || body.includes(w))) continue;
      const score = words.reduce((sum, w) => sum + (title.includes(w) ? 10 : 1), 0);
      hits.push({ entry, body, score });
    }
    hits.sort((a, b) => b.score - a.score);
    for (const { entry, body } of hits.slice(0, 12)) {
      const link = document.createElement('a');
      link.href = rootPath + entry.u;
      const page = document.createElement('span');
      page.textContent = entry.p;
      const heading = document.createElement('strong');
      heading.textContent = entry.h;
      const excerpt = document.createElement('p');
      const at = Math.max(0, body.indexOf(words[0]) - 40);
      excerpt.textContent = (at ? '… ' : '') + entry.b.slice(at, at + 140);
      link.append(page, heading, excerpt);
      const item = document.createElement('li');
      item.append(link);
      list.append(item);
    }
    if (!hits.length) status.textContent = 'No page mentions that.';
  }

  input.addEventListener('input', search);
  document.getElementById('search-open').addEventListener('click', openSearch);
  dialog.addEventListener('click', (event) => {
    // A click on the backdrop targets the dialog itself; a same-page result only moves the hash.
    if (event.target === dialog || event.target.closest('a')) dialog.close();
  });
  dialog.addEventListener('keydown', (event) => {
    const links = Array.from(list.querySelectorAll('a'));
    const at = links.indexOf(document.activeElement);
    if (event.key === 'ArrowDown' && links.length) links[Math.min(at + 1, links.length - 1)].focus();
    else if (event.key === 'ArrowUp' && at >= 0) (at === 0 ? input : links[at - 1]).focus();
    else if (event.key === 'Enter' && document.activeElement === input && links.length) links[0].click();
    else return;
    event.preventDefault();
  });
  addEventListener('keydown', (event) => {
    const typing = event.target.closest?.('input, textarea, select, [contenteditable]');
    const shortcut = event.key === '/' && !typing && !event.metaKey && !event.ctrlKey;
    if (shortcut || (event.key === 'k' && (event.metaKey || event.ctrlKey))) {
      event.preventDefault();
      openSearch();
    }
  });
})();
