import { apiFetch, esc, formatBRL, safeUrl, showToast } from './utils.js';

export const TIERS = [
  { cents: 100, label: 'R$ 1,00', desc: 'Um pequeno gesto.' },
  { cents: 200, label: 'R$ 2,00', desc: 'Faça parte da homenagem.' },
  { cents: 500, label: 'R$ 5,00', desc: 'Ajude a transformar uma história em reconhecimento.' },
  { cents: 1000, label: 'R$ 10,00', desc: 'Sua contribuição fortalece essa homenagem.' },
];

export function renderContributionWidgetHtml(campaignId, defaultCents = 500) {
  if (!campaignId) {
    return `
      <div class="alert-box">
        Esta homenagem ainda não possui campanha aberta para contribuições via Pix.
      </div>
    `;
  }
  return `
    <div class="tiers-box" data-campaign-id="${campaignId}">
      <h3 style="margin:0 0 4px;font-family:var(--font-serif);color:var(--green-dark);">ESCOLHA SUA CONTRIBUIÇÃO</h3>
      <p class="muted-text">Cada contribuição representa um gesto de gratidão.</p>
      <div class="tiers-grid" role="radiogroup" aria-label="Escolha o valor da contribuição">
        ${TIERS.map((t) => `
          <button
            type="button"
            class="tier-card ${t.cents === defaultCents ? 'selected' : ''}"
            data-tier-cents="${t.cents}"
            role="radio"
            aria-checked="${t.cents === defaultCents ? 'true' : 'false'}"
          >
            <span class="tier-amount">${t.label}</span>
            <span class="tier-desc">${esc(t.desc)}</span>
          </button>
        `).join('')}
      </div>
      <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;">
        <button type="button" class="btn btn-primary" data-submit-pix="${campaignId}" style="flex:1;min-width:220px;">
          CONTRIBUIR AGORA VIA PIX
        </button>
        <span class="muted-text" style="font-size:0.8rem;">95% para o homenageado • 5% manutenção</span>
      </div>
      <div class="pix-feedback" style="margin-top:12px;"></div>
    </div>
  `;
}

export function bindContributionWidgets(rootEl, onConfirmed) {
  rootEl.querySelectorAll('.tiers-box').forEach((box) => {
    let selectedCents = 500;
    const cards = box.querySelectorAll('.tier-card');
    cards.forEach((card) => {
      card.addEventListener('click', () => {
        selectedCents = Number(card.getAttribute('data-tier-cents'));
        cards.forEach((c) => {
          const active = c === card;
          c.classList.toggle('selected', active);
          c.setAttribute('aria-checked', String(active));
        });
      });
    });

    const submitBtn = box.querySelector('[data-submit-pix]');
    const feedback = box.querySelector('.pix-feedback');
    if (submitBtn) {
      submitBtn.addEventListener('click', async () => {
        const campaignId = Number(submitBtn.getAttribute('data-submit-pix'));
        submitBtn.disabled = true;
        const originalText = submitBtn.textContent;
        submitBtn.textContent = 'Gerando cobrança Pix individual...';
        if (feedback) feedback.innerHTML = '';

        try {
          const idemKey = `tev_${campaignId}_${selectedCents}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
          const charge = await apiFetch('/api/v1/contributions/pix', {
            method: 'POST',
            body: JSON.stringify({
              campaign_id: campaignId,
              amount_cents: selectedCents,
              idempotency_key: idemKey,
            }),
          });
          openPixModal(charge, onConfirmed);
        } catch (err) {
          if (feedback) {
            const missingList = err.details && Array.isArray(err.details.missing_env) && err.details.missing_env.length
              ? `<br><small>Variáveis necessárias: <code>${err.details.missing_env.map(esc).join(', ')}</code></small>`
              : '';
            feedback.innerHTML = `<div class="alert-box error">${esc(err.message)}${missingList}</div>`;
          }
        } finally {
          submitBtn.disabled = false;
          submitBtn.textContent = originalText;
        }
      });
    }
  });
}

let pollTimer = null;

export function closePixModal() {
  if (pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
  const modal = document.getElementById('pix-modal');
  if (modal) modal.hidden = true;
}

export function openPixModal(charge, onConfirmed) {
  const modal = document.getElementById('pix-modal');
  const body = document.getElementById('pix-modal-body');
  if (!modal || !body) return;

  const photoHtml = charge.honoree_photo_url
    ? `<img src="${esc(safeUrl(charge.honoree_photo_url))}" alt="${esc(charge.honoree_name)}" style="width:56px;height:56px;border-radius:50%;object-fit:cover;border:2px solid var(--gold);">`
    : '';

  body.innerHTML = `
    <div style="display:flex;align-items:center;gap:12px;margin-bottom:12px;">
      ${photoHtml}
      <div>
        <span class="eyebrow" style="margin-bottom:2px;">Pagamento Pix Individual</span>
        <h2 id="pix-modal-title" style="margin:0;font-family:var(--font-serif);font-size:1.25rem;color:var(--green-dark);">
          ${esc(charge.honoree_name)}
        </h2>
        <span class="muted-text">${esc(charge.honoree_profession)} • Valor: <strong>${formatBRL(charge.amount_cents)}</strong></span>
      </div>
    </div>

    <div class="pix-qr-box" id="pix-qr-container" aria-label="QR Code Pix dinâmico"></div>

    <label style="display:block;font-size:0.82rem;font-weight:700;color:var(--green-dark);margin-bottom:6px;">
      Código Pix Copia e Cola
    </label>
    <div class="pix-code-box" id="pix-copy-text">${esc(charge.pix_copy_paste)}</div>

    <div style="display:flex;gap:10px;margin-top:12px;flex-wrap:wrap;">
      <button type="button" class="btn btn-primary" id="btn-copy-pix" style="flex:1;">COPIAR CÓDIGO PIX</button>
    </div>

    <div style="margin-top:14px;padding:12px;border-radius:12px;background:var(--bg-light);border:1px solid var(--border);font-size:0.85rem;">
      <div><strong>Identificador da transação:</strong> <code>${esc(charge.tx_id)}</code></div>
      <div style="margin-top:4px;"><strong>Situação do pagamento:</strong> <span id="pix-status-badge">${renderStatusLabel(charge.status)}</span></div>
      <p class="muted-text" style="margin:6px 0 0;font-size:0.78rem;">
        A confirmação ocorre automaticamente após validação do webhook autenticado do provedor Pix.
      </p>
    </div>
  `;

  // Render QR SVG safely via DOMParser
  const qrContainer = document.getElementById('pix-qr-container');
  if (qrContainer && charge.qr_code_svg) {
    const parser = new DOMParser();
    const doc = parser.parseFromString(charge.qr_code_svg, 'image/svg+xml');
    const svgEl = doc.documentElement;
    if (svgEl && svgEl.nodeName.toLowerCase() === 'svg') {
      qrContainer.appendChild(document.importNode(svgEl, true));
    }
  }

  const copyBtn = document.getElementById('btn-copy-pix');
  if (copyBtn) {
    copyBtn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(charge.pix_copy_paste);
        showToast('Código Pix copiado!');
      } catch {
        showToast('Selecione e copie o código Pix exibido acima.');
      }
    });
  }

  modal.hidden = false;

  if (pollTimer) window.clearInterval(pollTimer);
  if (charge.status === 'pending') {
    pollTimer = window.setInterval(async () => {
      try {
        const latest = await apiFetch(`/api/v1/contributions/${encodeURIComponent(charge.tx_id)}`);
        const badge = document.getElementById('pix-status-badge');
        if (badge) badge.innerHTML = renderStatusLabel(latest.status);
        if (latest.status === 'confirmed') {
          window.clearInterval(pollTimer);
          pollTimer = null;
          showToast('Contribuição confirmada! Muito obrigado pelo seu gesto.');
          if (onConfirmed) onConfirmed(latest);
        } else if (['refunded', 'disputed', 'expired', 'failed'].includes(latest.status)) {
          window.clearInterval(pollTimer);
          pollTimer = null;
        }
      } catch {
        // silencioso durante polling
      }
    }, 4000);
  }
}

function renderStatusLabel(status) {
  const map = {
    pending: 'Aguardando pagamento no aplicativo bancário...',
    confirmed: '<strong style="color:var(--success);">Confirmado! Obrigado pela sua homenagem.</strong>',
    refunded: '<strong style="color:var(--danger);">Estornado</strong>',
    disputed: '<strong style="color:var(--danger);">Contestado</strong>',
    expired: 'Expirado',
    failed: 'Falhou',
  };
  return map[status] || esc(status);
}
