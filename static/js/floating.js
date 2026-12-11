/**
 * Tributo em Vida — Motor de Fotografias Flutuantes (Seção 4)
 * - requestAnimationFrame em 60fps com translate3d GPU-composited
 * - Colisão suave nas 4 bordas + separação elástica entre bolhas (evita aglomeração)
 * - No celular: sem caixa central bloqueando a arena, garantindo movimento amplo e fluido
 * - No desktop: desvio suave da caixa central de texto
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
  const targetCount = isMobile() ? Math.min(4, items.length) : Math.min(10, Math.max(8, items.length));

  const pool = [];
  for (let i = 0; i < targetCount; i++) {
    pool.push(items[i % items.length]);
  }

  const bubbles = [];
  let cachedW = container.clientWidth || 320;
  let cachedH = container.clientHeight || 300;
  let cachedSafeBox = null;

  const safeCenterEl = container.querySelector('.floating-safe-center');

  function measureArena() {
    const rect = container.getBoundingClientRect();
    cachedW = rect.width || container.clientWidth || 320;
    cachedH = rect.height || container.clientHeight || 300;
    if (safeCenterEl && !isMobile()) {
      const s = safeCenterEl.getBoundingClientRect();
      cachedSafeBox = {
        left: s.left - rect.left - 10,
        right: s.right - rect.left + 10,
        top: s.top - rect.top - 10,
        bottom: s.bottom - rect.top + 10,
      };
    } else {
      cachedSafeBox = null;
    }
  }

  measureArena();
  container.querySelectorAll('.floating-bubble').forEach((el) => el.remove());

  pool.forEach((item, idx) => {
    const size = isMobile()
      ? 64 + ((idx % 2) * 8)
      : 78 + ((idx % 3) * 14);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `floating-bubble ${idx % 2 === 0 ? 'tone-gold' : 'tone-green'}`;
    btn.style.width = `${size}px`;
    btn.style.height = `${size}px`;
    btn.setAttribute('aria-label', `${item.full_name} — ${item.profession}`);

    const ring = document.createElement('div');
    ring.className = 'floating-bubble-ring';
    ring.style.width = `${size}px`;
    ring.style.height = `${size}px`;

    const img = document.createElement('img');
    img.src = item.photo_url;
    img.alt = `${item.full_name} (${item.profession})`;
    img.loading = 'eager';
    img.decoding = 'async';
    ring.appendChild(img);

    const tag = document.createElement('span');
    tag.className = 'floating-bubble-tag';
    tag.textContent = item.profession;

    btn.appendChild(ring);
    btn.appendChild(tag);

    const pad = 8;
    const maxW = Math.max(120, cachedW - size - pad);
    const maxH = Math.max(120, cachedH - size - 22);

    const cols = isMobile() ? 2 : 4;
    const rows = Math.ceil(pool.length / cols);
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    const x = Math.min(maxW, Math.max(pad, (col + 0.35) * (maxW / cols)));
    const y = Math.min(maxH, Math.max(pad, (row + 0.35) * (maxH / rows)));

    const speedBase = isMobile() ? 34 : 36;
    const angle = (idx * 1.37 + 0.52) % (Math.PI * 2);
    const speed = speedBase + (idx % 4) * 7;

    const state = {
      el: btn,
      size,
      r: size / 2,
      x,
      y,
      vx: Math.cos(angle) * speed || 28,
      vy: Math.sin(angle) * speed || 24,
      hovered: false,
    };

    btn.addEventListener('mouseenter', () => { state.hovered = true; });
    btn.addEventListener('mouseleave', () => { state.hovered = false; });
    btn.addEventListener('click', () => {
      if (onSelect) onSelect(item, isIllustrative);
    });

    btn.style.transform = `translate3d(${state.x.toFixed(1)}px, ${state.y.toFixed(1)}px, 0)`;
    container.appendChild(btn);
    bubbles.push(state);
  });

  function step(ts) {
    if (!lastTs) lastTs = ts;
    const dt = Math.min(0.035, Math.max(0.004, (ts - lastTs) / 1000));
    lastTs = ts;

    if (!paused) {
      const width = cachedW;
      const height = cachedH;
      const bottomLimit = Math.max(20, height - 18);

      for (let i = 0; i < bubbles.length; i++) {
        const b = bubbles[i];
        const factor = b.hovered ? 0.2 : 1.0;
        b.x += b.vx * factor * dt;
        b.y += b.vy * factor * dt;

        // Colisão nas 4 bordas
        if (b.x <= 6) {
          b.x = 6;
          b.vx = Math.abs(b.vx);
        } else if (b.x + b.size >= width - 6) {
          b.x = Math.max(6, width - b.size - 6);
          b.vx = -Math.abs(b.vx);
        }

        if (b.y <= 6) {
          b.y = 6;
          b.vy = Math.abs(b.vy);
        } else if (b.y + b.size >= bottomLimit) {
          b.y = Math.max(6, bottomLimit - b.size);
          b.vy = -Math.abs(b.vy);
        }

        // Desvio da caixa central no desktop
        if (cachedSafeBox) {
          const cx = b.x + b.r;
          const cy = b.y + b.r;
          if (
            b.x + b.size > cachedSafeBox.left &&
            b.x < cachedSafeBox.right &&
            b.y + b.size > cachedSafeBox.top &&
            b.y < cachedSafeBox.bottom
          ) {
            const dxLeft = Math.abs(cx - cachedSafeBox.left);
            const dxRight = Math.abs(cachedSafeBox.right - cx);
            const dyTop = Math.abs(cy - cachedSafeBox.top);
            const dyBottom = Math.abs(cachedSafeBox.bottom - cy);
            const minD = Math.min(dxLeft, dxRight, dyTop, dyBottom);
            if (minD === dxLeft) {
              b.x = Math.max(6, cachedSafeBox.left - b.size);
              b.vx = -Math.abs(b.vx);
            } else if (minD === dxRight) {
              b.x = Math.min(width - b.size - 6, cachedSafeBox.right);
              b.vx = Math.abs(b.vx);
            } else if (minD === dyTop) {
              b.y = Math.max(6, cachedSafeBox.top - b.size);
              b.vy = -Math.abs(b.vy);
            } else {
              b.y = Math.min(bottomLimit - b.size, cachedSafeBox.bottom);
              b.vy = Math.abs(b.vy);
            }
          }
        }
      }

      // Separação suave entre bolhas para evitar sobreposição
      for (let i = 0; i < bubbles.length; i++) {
        for (let j = i + 1; j < bubbles.length; j++) {
          const a = bubbles[i];
          const b = bubbles[j];
          const ax = a.x + a.r;
          const ay = a.y + a.r;
          const bx = b.x + b.r;
          const by = b.y + b.r;
          const dx = bx - ax;
          const dy = by - ay;
          const minDist = a.r + b.r + 12;
          const distSq = dx * dx + dy * dy;
          if (distSq > 0 && distSq < minDist * minDist) {
            const dist = Math.sqrt(distSq);
            const nx = dx / dist;
            const ny = dy / dist;
            const overlap = (minDist - dist) * 0.5;
            a.x -= nx * overlap;
            a.y -= ny * overlap;
            b.x += nx * overlap;
            b.y += ny * overlap;

            const dvx = a.vx - b.vx;
            const dvy = a.vy - b.vy;
            const rel = dvx * nx + dvy * ny;
            if (rel > 0) {
              a.vx -= rel * nx;
              a.vy -= rel * ny;
              b.vx += rel * nx;
              b.vy += rel * ny;
            }
          }
        }
      }

      for (let i = 0; i < bubbles.length; i++) {
        const b = bubbles[i];
        b.el.style.transform = `translate3d(${b.x.toFixed(1)}px, ${b.y.toFixed(1)}px, 0)`;
      }
    }
    rafId = window.requestAnimationFrame(step);
  }

  const ro = new ResizeObserver(() => {
    measureArena();
    bubbles.forEach((b) => {
      b.x = Math.min(b.x, Math.max(6, cachedW - b.size - 6));
      b.y = Math.min(b.y, Math.max(6, cachedH - b.size - 18));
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
