(() => {
  const records = new Map();
  let preview = null;
  // shortcut: this adapter targets Codex's current React media placeholders. If the
  // metadata changes, leave native UI untouched until this adapter is revalidated.
  function sourceFor(button) {
    const key = Object.keys(button).find(key => key.startsWith('__reactFiber$'));
    let fiber = key && button[key], src = null, policy = null, blocked = false;
    for (let depth = 0; fiber && depth < 20; depth++, fiber = fiber.return) {
      const props = fiber.memoizedProps;
      if (!props) continue;
      if (!src && typeof props.src === 'string') src = props.src;
      if (props.externalResourcePolicy != null) {
        if (props.externalResourcePolicy !== 'allow') return null;
        policy = 'allow';
      }
      blocked ||= props.blockRemoteMedia === true;
    }
    // Do not turn a native deny/unknown policy into a network request.
    if (blocked || policy !== 'allow' || !src) return null;
    try {
      const url = new URL(src);
      if (url.protocol !== 'https:' || url.username || url.password) return null;
      const host = url.hostname.toLowerCase();
      if (host === 'localhost' || host.endsWith('.localhost') || host.endsWith('.local') ||
          host.includes(':') || /^\d+(?:\.\d+){3}$/.test(host) || /^\d+$/.test(host)) return null;
      return url.href;
    } catch { return null; }
  }
  function showImage(src, label) {
    if (preview) { preview.close(); preview.remove(); }
    const dialog = document.createElement('dialog');
    dialog.dataset.evaImagePreview = '';
    dialog.setAttribute('aria-label', label || '图片预览');
    dialog.setAttribute('closedby', 'any');
    const header = document.createElement('header');
    const title = document.createElement('strong'); title.textContent = label || '图片预览';
    header.append(title);
    const canvas = document.createElement('div'); canvas.dataset.evaImageCanvas = '';
    const image = document.createElement('img');
    image.alt = label; image.referrerPolicy = 'no-referrer'; image.src = src;
    let scale = null;
    function zoom(factor) {
      scale = Math.min(4, Math.max(.1, (scale || image.clientWidth / image.naturalWidth || 1) * factor));
      image.style.width = `${image.naturalWidth * scale}px`;
      image.style.maxWidth = 'none'; image.style.maxHeight = 'none';
    }
    function control(text, action) {
      const button = document.createElement('button'); button.type = 'button';
      button.textContent = text; button.addEventListener('click', action); header.append(button);
      return button;
    }
    control('缩小', () => zoom(.8));
    control('放大', () => zoom(1.25));
    control('适应窗口', () => { scale = null; image.removeAttribute('style'); });
    control('关闭', () => dialog.close()).autofocus = true;
    canvas.append(image); dialog.append(header, canvas); document.body.append(dialog);
    preview = dialog;
    dialog.addEventListener('close', () => { dialog.remove(); if (preview === dialog) preview = null; }, {once:true});
    dialog.showModal();
  }
  function remove(button, record) {
    clearTimeout(record.timer);
    record.image.onload = record.image.onerror = null;
    record.image.removeAttribute('src');
    record.host.remove(); button.removeAttribute('data-eva-media-replaced'); records.delete(button);
  }
  function refresh() {
    for (const [button, record] of records) {
      if (!button.isConnected || !button.disabled || !record.host.isConnected || sourceFor(button) !== record.src)
        remove(button, record);
    }
    for (const button of document.querySelectorAll('[data-wide-markdown-block-kind=image] button:disabled')) {
      if (records.has(button) || !button.getClientRects().length || button.hasAttribute('data-markdown-media-loading')) continue;
      const src = sourceFor(button);
      if (!src) continue;
      const label = button.getAttribute('aria-label') || '图片';
      const host = document.createElement('span'); host.dataset.evaMediaFallback = '';
      const open = document.createElement('button'); open.type = 'button'; open.hidden = true;
      open.setAttribute('aria-label', `放大查看：${label}`); open.setAttribute('aria-haspopup', 'dialog');
      const image = document.createElement('img'); image.alt = label; image.referrerPolicy = 'no-referrer';
      const status = document.createElement('span'); status.setAttribute('role', 'status'); status.textContent = '正在加载图片…';
      const link = document.createElement('a'); link.href = src; link.target = '_blank';
      link.rel = 'noopener noreferrer'; link.referrerPolicy = 'no-referrer'; link.textContent = '打开图片链接';
      open.append(image); host.append(open, status, link);
      button.after(host); button.dataset.evaMediaReplaced = '';
      const record = {src, image, host, timer:null}; records.set(button, record);
      const fail = () => {
        if (records.get(button) !== record) return;
        status.hidden = false; status.textContent = '图片暂时无法加载，可打开原始链接。';
      };
      record.timer = setTimeout(fail, 15000);
      image.onload = () => {
        if (records.get(button) !== record) return;
        clearTimeout(record.timer); status.hidden = true; open.hidden = false;
      };
      image.onerror = () => { clearTimeout(record.timer); fail(); };
      open.addEventListener('click', () => showImage(src, label));
      image.src = src;
    }
  }
  return {refresh, destroy() {
    for (const [button, record] of records) remove(button, record);
    if (preview) { preview.close(); preview.remove(); preview = null; }
  }};
})()
