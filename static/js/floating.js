/**
 * Tributo em Vida — Motor de Fotografias Flutuantes (Seção 4)
 * - requestAnimationFrame com colisão nas 4 bordas da arena
 * - Velocidades individuais não sincronizadas
 * - Zona segura central para nunca cobrir texto/botões
 * - Responsivo (3-5 no celular, 8-12 no desktop) e ResizeObserver
 * - Respeita prefers-reduced-motion e desacelera no hover
 */

export function mountFloatingArena({
  container,
  items,
  isIllustrative,
  onSelect,
  toggleButton,
}) {
  if (!container || !items || items.length === 0) return () => {};

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let paused = reducedMotion;
  let rafId = null;
  let lastTs = 0;

  const isMobile = () => window.innerWidth < 768;
  const targetCount = isMobile() ? Math.min(5, items.length) : Math.min(12, Math.max(8, items.length));

  // Repete apenas quando composição ilustrativa possui 6 categorias para preencher 8-12 no desktop
  const pool = [];
  for (let i = 0; i < targetCount; i++) {
    pool.push(items[i % items.length]);
  }

  const bubbles = [];
  const arenaRect = () => container.getBoundingClientRect();

  // Limpa bolhas anteriores preservando .floating-safe-center
  container.querySelectorAll('.floating-bubble').forEach((el) => el.remove());

  pool.forEach((item, idx) => {
    const size = isMobile()
      ? 62 + ((idx * 9) % 16)
      : 78 + ((idx * 13) % 28);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `floating-bubble ${idx % 2 === 0 ? 'tone-gold' : 'tone-green'}`;
    btn.style.width = `${size}px`;
    btn.style.height = `${size}px`;
    btn.style.opacity = String(0.86 + ((idx % 3) * 0.05));
    btn.setAttribute('aria-label', `${item.full_name} — ${item.profession}`);

    const ring = document.createElement('div');
    ring.className = 'floating-bubble-ring';
    ring.style.width = `${size}px`;
    ring.style.height = `${size}px`;

    const img = document.createElement('img');
    img.src = item.photo_url;
    img.alt = `${item.full_name} (${item.profession})`;
    img.loading = 'lazy';
    ring.appendChild(img);

    const tag = document.createElement('span');
    tag.className = 'floating-bubble-tag';
    tag.textContent = item.profession;

    btn.appendChild(ring);
    btn.appendChild(tag);

    const rect = arenaRect();
    const maxW = Math.max(200, rect.width - size - 8);
    const maxH = Math.max(160, rect.height - size - 24);

    // Distribuição inicial escalonada para evitar sobreposição inicial
    const cols = isMobile() ? 3 : 4;
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    const x = Math.min(maxW, Math.max(8, (col + 0.25) * (maxW / cols)));
    const y = Math.min(maxH, Math.max(8, (row + 0.2) * (maxH / Math.ceil(pool.length / cols))));

    // Velocidades únicas não sincronizadas (px/s)
    const speedBase = isMobile() ? 22 : 30;
    const angle = (idx * 1.17 + 0.45) % (Math.PI * 2);
    const speed = speedBase + (idx % 5) * 6.5;

    const state = {
      el: btn,
      size,
      x,
      y,
      vx: Math.cos(angle) * speed || 24,
      vy: Math.sin(angle) * speed || 19,
      hovered: false,
    };

    btn.addEventListener('mouseenter', () => { state.hovered = true; });
    btn.addEventListener('mouseleave', () => { state.hovered = false; });
    btn.addEventListener('click', () => {
      if (onSelect) onSelect(item, isIllustrative);
    });

    btn.style.transform = `translate3d(${state.x}px, ${state.y}px, 0)`;
    container.appendChild(btn);
    bubbles.push(state);
  });

  const safeCenterEl = container.querySelector('.floating-safe-center');

  function step(ts) {
    if (!lastTs) lastTs = ts;
    const dt = Math.min(0.05, (ts - lastTs) / 1000);
    lastTs = ts;

    const rect = arenaRect();
    const width = rect.width;
    const height = rect.height;

    let safeBox = null;
    if (safeCenterEl) {
      const s = safeCenterEl.getBoundingClientRect();
      safeBox = {
        left: s.left - rect.left - 8,
        right: s.right - rect.left + 8,
        top: s.top - rect.top - 8,
        bottom: s.bottom - rect.top + 8,
      };
    }

    if (!paused) {
      for (let i = 0; i < bubbles.length; i++) {
        const b = bubbles[i];
        const factor = b.hovered ? 0.2 : 1.0;
        b.x += b.vx * factor * dt;
        b.y += b.vy * factor * dt;

        // Colisão nas 4 bordas
        if (b.x <= 4) {
          b.x = 4;
          b.vx = Math.abs(b.vx);
        } else if (b.x + b.size >= width - 4) {
          b.x = Math.max(4, width - b.size - 4);
          b.vx = -Math.abs(b.vx);
        }

        const bottomLimit = height - b.size - 16;
        if (b.y <= 4) {
          b.y = 4;
          b.vy = Math.abs(b.vy);
        } else if (b.y >= bottomLimit) {
          b.y = Math.max(4, bottomLimit);
          b.vy = -Math.abs(b.vy);
        }

        // Desvio suave da caixa central de texto para não cobrir textos/botões
        if (safeBox) {
          const cx = b.x + b.size / 2;
          const cy = b.y + b.size / 2;
          const insideX = b.x + b.size > safeBox.left && b.x < safeBox.right;
          const insideY = b.y + b.size > safeBox.top && b.y < safeBox.bottom;
          if (insideX && insideY) {
            const dxLeft = Math.abs(cx - safeBox.left);
            const dxRight = Math.abs(safeBox.right - cx);
            const dyTop = Math.abs(cy - safeBox.top);
            const dyBottom = Math.abs(safeBox.bottom - cy);
            const minD = Math.min(dxLeft, dxRight, dyTop, dyBottom);
            if (minD === dxLeft) {
              b.x = Math.max(4, safeBox.left - b.size);
              b.vx = -Math.abs(b.vx);
            } else if (minD === dxRight) {
              b.x = Math.min(width - b.size - 4, safeBox.right);
              b.vx = Math.abs(b.vx);
            } else if (minD === dyTop) {
              b.y = Math.max(4, safeBox.top - b.size);
              b.vy = -Math.abs(b.vy);
            } else {
              b.y = Math.min(bottomLimit, safeBox.bottom);
              b.vy = Math.abs(b.vy);
            }
          }
        }

        b.el.style.transform = `translate3d(${b.x.toFixed(1)}px, ${b.y.toFixed(1)}px, 0)`;
      }
    }
    rafId = window.requestAnimationFrame(step);
  }

  const ro = new ResizeObserver(() => {
    const rect = arenaRect();
    bubbles.forEach((b) => {
      b.x = Math.min(b.x, Math.max(4, rect.width - b.size - 4));
      b.y = Math.min(b.y, Math.max(4, rect.height - b.size - 16));
      b.el.style.transform = `translate3d(${b.x.toFixed(1)}px, ${b.y.toFixed(1)}px, 0)`;
    });
  });
  ro.observe(container);

  if (toggleButton) {
    const updateLabel = () => {
      toggleButton.textContent = paused ? 'Retomar movimento' : 'Pausar movimento';
      toggleButton.setAttribute('aria-pressed', String(paused));
    };
    updateLabel();
    toggleButton.onclick = () => {
      paused = !paused;
      lastTs = 0;
      updateLabel();
    };
  }

  rafId = window.requestAnimationFrame(step);

  return () => {
    if (rafId) window.cancelAnimationFrame(rafId);
    ro.disconnect();
  };
}
