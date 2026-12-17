'use strict';

const theme = document.querySelector('#theme');
theme.value = document.documentElement.dataset.theme || 'system';
theme.addEventListener('change', () => {
  if (theme.value === 'system') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme.value;
  try { localStorage.setItem('marketplace-theme', theme.value); } catch {}
});

for (const pre of document.querySelectorAll('article pre')) {
  const code = pre.querySelector('code');
  const toolbar = document.createElement('div');
  toolbar.className = 'toolbar';
  const lang = code.className.replace('language-', '');
  toolbar.textContent = lang === 'sh' || lang === 'bash' ? 'Shell' : lang.toUpperCase();
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = '复制代码';
  button.setAttribute('aria-live', 'polite');
  let timer;
  button.addEventListener('click', async () => {
    clearTimeout(timer);
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = '已复制';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = '已选中，请手动复制';
    }
    timer = setTimeout(() => { button.textContent = '复制代码'; }, 2200);
  });
  toolbar.append(button);
  pre.before(toolbar);
}

const menus = document.querySelectorAll('aside details');
const narrow = matchMedia('(max-width: 960px)');
function layout() {
  for (const menu of menus) menu.open = !narrow.matches;
}
layout();
narrow.addEventListener('change', layout);
const links = [...document.querySelectorAll('.outline a')];
const sections = links.map(link => document.getElementById(decodeURIComponent(link.hash.slice(1))));
for (const link of links) link.addEventListener('click', () => {
  if (narrow.matches) layout();
});
let active;
function trackHeading() {
  const index = window.innerHeight + scrollY >= document.documentElement.scrollHeight - 2
    ? sections.length - 1 : sections.findLastIndex(section => section.getBoundingClientRect().top <= 112);
  if (active === links[index]) return;
  active?.removeAttribute('aria-current');
  active = links[index];
  active?.setAttribute('aria-current', 'location');
}
trackHeading();
window.addEventListener('scroll', trackHeading, { passive: true });
