import { BRAZIL_UFS, apiFetch, esc, formatBRL, formatDateBR, safeUrl, showToast } from './utils.js';

export async function renderAdminPage(container) {
  let dashboard = null;
  try {
    dashboard = await apiFetch('/api/v1/admin/dashboard');
  } catch (err) {
    if (err.status !== 401) {
      container.innerHTML = `<section class="section"><div class="container"><div class="alert-box error">${esc(err.message)}</div></div></section>`;
      return;
    }
  }

  if (!dashboard) {
    renderLoginView(container);
    return;
  }

  renderDashboardView(container, dashboard);
}

function renderLoginView(container) {
  container.innerHTML = `
    <section class="section">
      <div class="container" style="max-width:480px;">
        <span class="eyebrow">Área Restrita</span>
        <h1 class="section-title">Painel Administrativo</h1>
        <p class="section-subtitle">Acesso protegido para curadoria, gestão de campanhas e prestação de contas.</p>
        <form class="form-card" id="admin-login-form">
          <div class="form-grid">
            <div class="field">
              <label for="adm-email">E-mail administrativo</label>
              <input id="adm-email" type="email" required autocomplete="username" />
            </div>
            <div class="field">
              <label for="adm-pass">Senha</label>
              <input id="adm-pass" type="password" required autocomplete="current-password" />
            </div>
            <button type="submit" class="btn btn-primary">Entrar no Painel</button>
          </div>
          <div id="adm-login-msg" style="margin-top:12px;"></div>
        </form>
      </div>
    </section>
  `;

  document.getElementById('admin-login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const msg = document.getElementById('adm-login-msg');
    msg.innerHTML = '';
    try {
      await apiFetch('/api/v1/admin/login', {
        method: 'POST',
        body: JSON.stringify({
          email: document.getElementById('adm-email').value,
          password: document.getElementById('adm-pass').value,
        }),
      });
      showToast('Sessão administrativa iniciada.');
      renderAdminPage(container);
    } catch (err) {
      msg.innerHTML = `<div class="alert-box error">${esc(err.message)}</div>`;
    }
  });
}

function renderDashboardView(container, data) {
  let activeTab = 'nominations';

  container.innerHTML = `
    <section class="section">
      <div class="container">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;margin-bottom:18px;">
          <div>
            <span class="eyebrow">Governança • ${esc(data.actor.role)}</span>
            <h1 class="section-title" style="margin-bottom:2px;">Painel Administrativo</h1>
            <p class="muted-text">Conectado como ${esc(data.actor.name)} (${esc(data.actor.email)})</p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline btn-sm" id="btn-admin-backup">Gerar Backup</button>
            <button type="button" class="btn btn-primary btn-sm" id="btn-admin-logout">Sair</button>
          </div>
        </div>

        <div class="admin-tabs" role="tablist">
          <button type="button" class="tab-btn active" data-tab="nominations">Indicações (${data.nominations.length})</button>
          <button type="button" class="tab-btn" data-tab="honorees">Homenageados (${data.honorees.length})</button>
          <button type="button" class="tab-btn" data-tab="campaigns">Campanhas (${data.campaigns.length})</button>
          <button type="button" class="tab-btn" data-tab="finance">Pagamentos & Repasses</button>
          <button type="button" class="tab-btn" data-tab="videos">Vídeos (${data.videos.length})</button>
          <button type="button" class="tab-btn" data-tab="sponsors">Patrocinadores (${(data.sponsors || []).length})</button>
          <button type="button" class="tab-btn" data-tab="contents">Conteúdos & Usuários</button>
          <button type="button" class="tab-btn" data-tab="audit">Auditoria</button>
        </div>

        <div id="admin-tab-panel"></div>
      </div>
    </section>
  `;

  document.getElementById('btn-admin-logout').addEventListener('click', async () => {
    await apiFetch('/api/v1/admin/logout', { method: 'POST' });
    renderAdminPage(container);
  });

  document.getElementById('btn-admin-backup').addEventListener('click', async () => {
    try {
      const b = await apiFetch('/api/v1/admin/backup', { method: 'POST' });
      showToast(`Backup salvo: ${b.filename}`);
    } catch (err) {
      showToast(err.message);
    }
  });

  const panel = document.getElementById('admin-tab-panel');
  const tabs = container.querySelectorAll('.tab-btn');
  tabs.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeTab = btn.getAttribute('data-tab');
      tabs.forEach((t) => t.classList.toggle('active', t === btn));
      drawTab();
    });
  });

  async function refreshAll() {
    const fresh = await apiFetch('/api/v1/admin/dashboard');
    Object.assign(data, fresh);
    drawTab();
  }

  function drawTab() {
    if (activeTab === 'nominations') drawNominations(panel, data, refreshAll);
    else if (activeTab === 'honorees') drawHonorees(panel, data, refreshAll);
    else if (activeTab === 'campaigns') drawCampaigns(panel, data, refreshAll);
    else if (activeTab === 'finance') drawFinance(panel, data, refreshAll);
    else if (activeTab === 'videos') drawVideos(panel, data, refreshAll);
    else if (activeTab === 'sponsors') drawSponsors(panel, data, refreshAll);
    else if (activeTab === 'contents') drawContentsAndUsers(panel, data, refreshAll);
    else drawAudit(panel, data);
  }

  drawTab();
}

function drawNominations(panel, data, refresh) {
  if (!data.nominations.length) {
    panel.innerHTML = `<div class="empty-box">Nenhuma indicação registrada até o momento.</div>`;
    return;
  }
  panel.innerHTML = `
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>Protocolo</th><th>Profissional</th><th>Cidade/UF</th><th>Indicador</th><th>Status</th><th>Ações</th></tr>
        </thead>
        <tbody>
          ${data.nominations.map((n) => `
            <tr>
              <td><code>${esc(n.protocol_code)}</code></td>
              <td><strong>${esc(n.honoree_name)}</strong><br><small>${esc(n.profession)} • ${esc(n.years_of_service)}</small></td>
              <td>${esc(n.city)}/${esc(n.state)}</td>
              <td>${esc(n.nominator_name)}<br><small>${esc(n.nominator_email)}</small></td>
              <td><strong>${esc(n.status)}</strong></td>
              <td>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  <button type="button" class="btn btn-primary btn-sm" data-rev="${n.id}" data-st="approved">Aprovar e gerar rascunho</button>
                  <button type="button" class="btn btn-outline btn-sm" data-rev="${n.id}" data-st="rejected">Rejeitar</button>
                </div>
              </td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;
  panel.querySelectorAll('[data-rev]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await apiFetch(`/api/v1/admin/nominations/${btn.getAttribute('data-rev')}/review`, {
          method: 'POST',
          body: JSON.stringify({ status: btn.getAttribute('data-st'), create_honoree_draft: true }),
        });
        showToast('Indicação atualizada.');
        await refresh();
      } catch (err) {
        showToast(err.message);
      }
    });
  });
}

function drawHonorees(panel, data, refresh) {
  panel.innerHTML = `
    <div class="form-card" style="margin-bottom:20px;">
      <h2 style="margin-top:0;font-family:var(--font-serif);color:var(--green-dark);">Cadastrar / Editar Homenageado</h2>
      <form id="adm-honoree-form" class="form-grid two-col">
        <input type="hidden" id="h-id" value="" />
        <div class="field"><label>Nome completo</label><input id="h-name" required /></div>
        <div class="field"><label>Profissão</label><input id="h-prof" required /></div>
        <div class="field"><label>Cidade</label><input id="h-city" required /></div>
        <div class="field"><label>Estado (UF)</label><select id="h-state">${BRAZIL_UFS.map((u) => `<option value="${u}">${u}</option>`).join('')}</select></div>
        <div class="field"><label>Instituição</label><input id="h-inst" /></div>
        <div class="field"><label>Tempo de serviço</label><input id="h-years" required placeholder="Ex.: 32 anos" /></div>
        <div class="field"><label>Mês de referência</label><input id="h-month" placeholder="Ex.: Dezembro/2026" /></div>
        <div class="field"><label>Ordem no carrossel mensal</label><input id="h-morder" type="number" value="0" /></div>
        <div class="field"><label>URL da fotografia (ou envie abaixo)</label><input id="h-photo" /></div>
        <div class="field"><label>Enviar foto (PNG/JPG/WEBP)</label><input id="h-photo-file" type="file" accept="image/png,image/jpeg,image/webp" /></div>
        <div class="field" style="grid-column:1/-1;"><label>Resumo curto (carrossel)</label><input id="h-bio" required /></div>
        <div class="field" style="grid-column:1/-1;"><label>História completa</label><textarea id="h-story" required></textarea></div>
        <div class="field" style="grid-column:1/-1;"><label>Motivo da homenagem</label><textarea id="h-reason" required></textarea></div>
        <div class="field"><label>Referência do termo LGPD assinado</label><input id="h-consent-ref" placeholder="Ex.: Termo nº 2026-001" /></div>
        <div class="field" style="display:flex;flex-direction:column;gap:8px;justify-content:center;">
          <label class="checkbox-row"><input type="checkbox" id="h-pub" /> Publicar página do homenageado</label>
          <label class="checkbox-row"><input type="checkbox" id="h-pconsent" /> Consentimento de fotografia verificado</label>
          <label class="checkbox-row"><input type="checkbox" id="h-monthly" /> Exibir nos Servidores do Mês</label>
          <label class="checkbox-row"><input type="checkbox" id="h-weekly" /> Definir como Homenageado da Semana</label>
        </div>
        <div style="grid-column:1/-1;display:flex;gap:10px;">
          <button type="submit" class="btn btn-primary">Salvar Homenageado</button>
          <button type="button" class="btn btn-outline" id="h-reset">Limpar</button>
        </div>
      </form>
    </div>

    <div class="table-wrap">
      <table>
        <thead><tr><th>Nome</th><th>Profissão</th><th>Local</th><th>Destaques</th><th>Publicado</th><th>Editar</th></tr></thead>
        <tbody>
          ${data.honorees.map((h) => `
            <tr>
              <td><strong>${esc(h.full_name)}</strong><br><small>/${esc(h.slug)}</small></td>
              <td>${esc(h.profession)}</td>
              <td>${esc(h.city)}/${esc(h.state)}</td>
              <td>${h.is_weekly_featured ? 'Semana ' : ''}${h.is_monthly_featured ? `Mês (${esc(h.featured_month || '')})` : ''}</td>
              <td>${h.is_published ? 'Sim' : 'Rascunho'}</td>
              <td><button type="button" class="btn btn-outline btn-sm" data-edit-h="${h.id}">Editar</button></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;

  document.getElementById('h-photo-file').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const up = await apiFetch('/api/v1/uploads/photo?category=photos', { method: 'POST', body: fd });
      document.getElementById('h-photo').value = up.url;
      showToast('Foto enviada com sucesso.');
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById('h-reset').addEventListener('click', () => {
    document.getElementById('adm-honoree-form').reset();
    document.getElementById('h-id').value = '';
  });

  panel.querySelectorAll('[data-edit-h]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const h = data.honorees.find((x) => x.id === Number(btn.getAttribute('data-edit-h')));
      if (!h) return;
      document.getElementById('h-id').value = h.id;
      document.getElementById('h-name').value = h.full_name;
      document.getElementById('h-prof').value = h.profession;
      document.getElementById('h-city').value = h.city;
      document.getElementById('h-state').value = h.state;
      document.getElementById('h-inst').value = h.institution || '';
      document.getElementById('h-years').value = h.years_of_service;
      document.getElementById('h-month').value = h.featured_month || '';
      document.getElementById('h-morder').value = h.monthly_order || 0;
      document.getElementById('h-photo').value = h.photo_url || '';
      document.getElementById('h-bio').value = h.short_bio;
      document.getElementById('h-story').value = h.full_story;
      document.getElementById('h-reason').value = h.tribute_reason;
      document.getElementById('h-consent-ref').value = h.consent_reference || '';
      document.getElementById('h-pub').checked = Boolean(h.is_published);
      document.getElementById('h-pconsent').checked = Boolean(h.photo_consent_verified);
      document.getElementById('h-monthly').checked = Boolean(h.is_monthly_featured);
      document.getElementById('h-weekly').checked = Boolean(h.is_weekly_featured);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  });

  document.getElementById('adm-honoree-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const hid = document.getElementById('h-id').value;
    const payload = {
      full_name: document.getElementById('h-name').value,
      profession: document.getElementById('h-prof').value,
      city: document.getElementById('h-city').value,
      state: document.getElementById('h-state').value,
      institution: document.getElementById('h-inst').value,
      years_of_service: document.getElementById('h-years').value,
      featured_month: document.getElementById('h-month').value || null,
      monthly_order: Number(document.getElementById('h-morder').value || 0),
      photo_url: document.getElementById('h-photo').value || null,
      short_bio: document.getElementById('h-bio').value,
      full_story: document.getElementById('h-story').value,
      tribute_reason: document.getElementById('h-reason').value,
      consent_reference: document.getElementById('h-consent-ref').value,
      is_published: document.getElementById('h-pub').checked,
      photo_consent_verified: document.getElementById('h-pconsent').checked,
      is_monthly_featured: document.getElementById('h-monthly').checked,
      is_weekly_featured: document.getElementById('h-weekly').checked,
    };
    try {
      await apiFetch(hid ? `/api/v1/admin/honorees/${hid}` : '/api/v1/admin/honorees', {
        method: hid ? 'PUT' : 'POST',
        body: JSON.stringify(payload),
      });
      showToast('Homenageado salvo.');
      await refresh();
    } catch (err) {
      showToast(err.message);
    }
  });
}

function drawCampaigns(panel, data, refresh) {
  panel.innerHTML = `
    <div class="form-card" style="margin-bottom:20px;">
      <h2 style="margin-top:0;font-family:var(--font-serif);color:var(--green-dark);">Criar / Configurar Campanha</h2>
      <form id="adm-camp-form" class="form-grid two-col">
        <div class="field">
          <label>Homenageado</label>
          <select id="c-honoree" required>
            ${data.honorees.map((h) => `<option value="${h.id}">${esc(h.full_name)} (${esc(h.profession)})</option>`).join('')}
          </select>
        </div>
        <div class="field"><label>Título da campanha</label><input id="c-title" required placeholder="Homenagem ao Prof. ..." /></div>
        <div class="field"><label>Meta (em centavos, ex: 1000000 = R$ 10.000,00)</label><input id="c-goal" type="number" min="1000" value="1000000" required /></div>
        <div class="field">
          <label>Situação</label>
          <select id="c-status">
            <option value="open">Aberta</option>
            <option value="draft">Rascunho</option>
            <option value="closed">Encerrada</option>
            <option value="completed">Concluída</option>
          </select>
        </div>
        <div class="field"><label>Data de encerramento (opcional)</label><input id="c-ends" type="date" /></div>
        <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Criar Campanha</button></div>
      </form>
    </div>

    <div class="table-wrap">
      <table>
        <thead><tr><th>Campanha</th><th>Homenageado</th><th>Status</th><th>Meta</th><th>Arrecadado</th><th>95% Homenageado</th><th>Ação rápida</th></tr></thead>
        <tbody>
          ${data.campaigns.map((c) => `
            <tr>
              <td><strong>${esc(c.title)}</strong></td>
              <td>${esc(c.honoree_name)}</td>
              <td>${esc(c.status)}</td>
              <td>${formatBRL(c.goal_cents)}</td>
              <td>${formatBRL(c.net_base_cents)} (${c.confirmed_count})</td>
              <td>${formatBRL(c.honoree_share_cents)}</td>
              <td>
                ${c.status === 'open'
                  ? `<button type="button" class="btn btn-outline btn-sm" data-close-c="${c.id}">Encerrar</button>`
                  : `<button type="button" class="btn btn-primary btn-sm" data-open-c="${c.id}">Abrir</button>`}
              </td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;

  document.getElementById('adm-camp-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/api/v1/admin/campaigns', {
        method: 'POST',
        body: JSON.stringify({
          honoree_id: Number(document.getElementById('c-honoree').value),
          title: document.getElementById('c-title').value,
          goal_cents: Number(document.getElementById('c-goal').value),
          status: document.getElementById('c-status').value,
          ends_at: document.getElementById('c-ends').value || null,
        }),
      });
      showToast('Campanha criada.');
      await refresh();
    } catch (err) {
      showToast(err.message);
    }
  });

  panel.querySelectorAll('[data-close-c],[data-open-c]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const cid = Number(btn.getAttribute('data-close-c') || btn.getAttribute('data-open-c'));
      const camp = data.campaigns.find((x) => x.id === cid);
      const nextStatus = btn.hasAttribute('data-close-c') ? 'closed' : 'open';
      await apiFetch(`/api/v1/admin/campaigns/${cid}`, {
        method: 'PUT',
        body: JSON.stringify({
          honoree_id: camp.honoree_id,
          title: camp.title,
          goal_cents: camp.goal_cents,
          status: nextStatus,
          ends_at: camp.ends_at,
        }),
      });
      showToast(`Campanha atualizada para ${nextStatus}.`);
      await refresh();
    });
  });
}

function drawFinance(panel, data, refresh) {
  panel.innerHTML = `
    <div class="form-card" style="margin-bottom:20px;">
      <h2 style="margin-top:0;font-family:var(--font-serif);color:var(--green-dark);">Registrar Repasse Pix e Prestação de Contas</h2>
      <form id="adm-transfer-form" class="form-grid two-col">
        <div class="field">
          <label>Campanha</label>
          <select id="t-camp" required>
            ${data.campaigns.map((c) => `<option value="${c.id}">${esc(c.title)} — Pendente 95%: ${formatBRL(c.pending_transfer_cents)}</option>`).join('')}
          </select>
        </div>
        <div class="field"><label>Valor transferido (centavos)</label><input id="t-cents" type="number" min="0" required /></div>
        <div class="field"><label>Custos de processamento (centavos)</label><input id="t-costs" type="number" min="0" value="0" /></div>
        <div class="field"><label>Chave Pix destino (será mascarada publicamente)</label><input id="t-pix" required placeholder="Ex.: 123.456.789-00 ou email@..." /></div>
        <div class="field"><label>Código do comprovante</label><input id="t-receipt" required placeholder="Ex.: E12345678..." /></div>
        <div class="field"><label>URL pública do comprovante (opcional)</label><input id="t-url" /></div>
        <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Registrar Transferência</button></div>
      </form>
    </div>

    <h3>Contribuições Recentes</h3>
    <div class="table-wrap" style="margin-bottom:20px;">
      <table>
        <thead><tr><th>Transação</th><th>Homenageado</th><th>Valor</th><th>Provedor</th><th>Status</th><th>Data</th></tr></thead>
        <tbody>
          ${data.contributions.length ? data.contributions.map((c) => `
            <tr>
              <td><code>${esc(c.tx_id)}</code></td>
              <td>${esc(c.honoree_name)}</td>
              <td>${formatBRL(c.amount_cents)}</td>
              <td>${esc(c.provider)}</td>
              <td><strong>${esc(c.status)}</strong></td>
              <td>${formatDateBR(c.created_at)}</td>
            </tr>
          `).join('') : '<tr><td colspan="6">Nenhuma contribuição registrada ou sem permissão financeira.</td></tr>'}
        </tbody>
      </table>
    </div>
  `;

  document.getElementById('adm-transfer-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/api/v1/admin/transfers', {
        method: 'POST',
        body: JSON.stringify({
          campaign_id: Number(document.getElementById('t-camp').value),
          transferred_cents: Number(document.getElementById('t-cents').value),
          processing_costs_cents: Number(document.getElementById('t-costs').value || 0),
          masked_pix_destination: document.getElementById('t-pix').value,
          receipt_code: document.getElementById('t-receipt').value,
          receipt_public_url: document.getElementById('t-url').value || null,
        }),
      });
      showToast('Repasse registrado com mascaramento LGPD.');
      await refresh();
    } catch (err) {
      showToast(err.message);
    }
  });
}

function drawVideos(panel, data, refresh) {
  panel.innerHTML = `
    <div class="form-card" style="margin-bottom:20px;">
      <h2 style="margin-top:0;font-family:var(--font-serif);color:var(--green-dark);">Publicar Vídeo de Entrega Autorizado</h2>
      <form id="adm-video-form" class="form-grid two-col">
        <div class="field">
          <label>Homenageado</label>
          <select id="v-honoree">${data.honorees.map((h) => `<option value="${h.id}">${esc(h.full_name)}</option>`).join('')}</select>
        </div>
        <div class="field"><label>Título do vídeo</label><input id="v-title" required /></div>
        <div class="field"><label>URL do vídeo (CDN/S3/R2/YouTube/Vimeo)</label><input id="v-url" required placeholder="https://..." /></div>
        <div class="field"><label>Valor transferido (centavos)</label><input id="v-cents" type="number" min="0" value="0" /></div>
        <div class="field"><label>Data da entrega</label><input id="v-date" type="date" required /></div>
        <div class="field"><label>Mensagem do homenageado</label><input id="v-msg" /></div>
        <div class="field" style="grid-column:1/-1;">
          <label class="checkbox-row"><input type="checkbox" id="v-consent" /> Autorização de publicação de vídeo verificada (LGPD)</label>
          <label class="checkbox-row" style="margin-top:6px;"><input type="checkbox" id="v-pub" /> Publicar na página de vídeos</label>
        </div>
        <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Salvar Vídeo</button></div>
      </form>
    </div>
  `;

  document.getElementById('adm-video-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/api/v1/admin/videos', {
        method: 'POST',
        body: JSON.stringify({
          honoree_id: Number(document.getElementById('v-honoree').value),
          title: document.getElementById('v-title').value,
          video_url: document.getElementById('v-url').value,
          transferred_cents: Number(document.getElementById('v-cents').value || 0),
          delivered_at: document.getElementById('v-date').value,
          honoree_message: document.getElementById('v-msg').value,
          consent_verified: document.getElementById('v-consent').checked,
          is_published: document.getElementById('v-pub').checked,
        }),
      });
      showToast('Vídeo cadastrado.');
      await refresh();
    } catch (err) {
      showToast(err.message);
    }
  });
}

function drawContentsAndUsers(panel, data, refresh) {
  panel.innerHTML = `
    <div class="form-card" style="margin-bottom:20px;">
      <h2 style="margin-top:0;font-family:var(--font-serif);color:var(--green-dark);">Conteúdos Institucionais</h2>
      <form id="adm-content-form" class="form-grid">
        <div class="field">
          <label>Bloco de texto</label>
          <select id="cnt-key">
            ${Object.keys(data.contents).map((k) => `<option value="${esc(k)}">${esc(k)}</option>`).join('')}
          </select>
        </div>
        <div class="field"><label>Conteúdo</label><textarea id="cnt-val">${esc(data.contents.hero_title || '')}</textarea></div>
        <button type="submit" class="btn btn-primary">Atualizar Texto</button>
      </form>
    </div>

    <div class="form-card">
      <h2 style="margin-top:0;font-family:var(--font-serif);color:var(--green-dark);">Novo Usuário Administrativo</h2>
      <form id="adm-user-form" class="form-grid two-col">
        <div class="field"><label>Nome</label><input id="u-name" required /></div>
        <div class="field"><label>E-mail</label><input id="u-email" type="email" required /></div>
        <div class="field"><label>Senha (mín. 10 caracteres)</label><input id="u-pass" type="password" minlength="10" required /></div>
        <div class="field">
          <label>Perfil de Permissão</label>
          <select id="u-role">
            <option value="editor">Editor (histórias e campanhas)</option>
            <option value="finance">Financeiro (pagamentos e repasses)</option>
            <option value="reviewer">Revisor (análise de indicações)</option>
            <option value="super_admin">Administrador Geral</option>
          </select>
        </div>
        <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Criar Usuário</button></div>
      </form>
    </div>
  `;

  document.getElementById('cnt-key').addEventListener('change', (e) => {
    document.getElementById('cnt-val').value = data.contents[e.target.value] || '';
  });

  document.getElementById('adm-content-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/api/v1/admin/contents', {
        method: 'PUT',
        body: JSON.stringify({
          key: document.getElementById('cnt-key').value,
          value: document.getElementById('cnt-val').value,
        }),
      });
      showToast('Conteúdo atualizado.');
      await refresh();
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById('adm-user-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/api/v1/admin/users', {
        method: 'POST',
        body: JSON.stringify({
          name: document.getElementById('u-name').value,
          email: document.getElementById('u-email').value,
          password: document.getElementById('u-pass').value,
          role: document.getElementById('u-role').value,
        }),
      });
      showToast('Usuário administrativo criado.');
      e.target.reset();
    } catch (err) {
      showToast(err.message);
    }
  });
}

function drawAudit(panel, data) {
  if (!data.audit_logs.length) {
    panel.innerHTML = `<div class="empty-box">Sem registros visíveis de auditoria para este perfil.</div>`;
    return;
  }
  panel.innerHTML = `
    <div class="table-wrap">
      <table>
        <thead><tr><th>Data</th><th>Ator</th><th>Ação</th><th>Entidade</th><th>Detalhes</th></tr></thead>
        <tbody>
          ${data.audit_logs.map((a) => `
            <tr>
              <td>${formatDateBR(a.created_at)}</td>
              <td>${esc(a.actor_email)}</td>
              <td><code>${esc(a.action)}</code></td>
              <td>${esc(a.entity_type)} #${esc(a.entity_id)}</td>
              <td><small><code>${esc(a.details_json)}</code></small></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;
}

function drawSponsors(panel, data, refresh) {
  const sponsors = data.sponsors || [];
  panel.innerHTML = `
    <div class="form-card" style="margin-bottom:20px;">
      <h2 style="margin-top:0;font-family:var(--font-serif);color:var(--green-dark);">Cadastrar Patrocinador, Órgão ou Prestador de Serviços</h2>
      <form id="adm-sponsor-form" class="form-grid two-col">
        <div class="field"><label>Nome / Razão Social</label><input id="as-org" required /></div>
        <div class="field">
          <label>Categoria</label>
          <select id="as-cat">
            <option value="empresa_privada">Empresa Privada</option>
            <option value="prestador_servicos">Prestador de Serviços</option>
            <option value="orgao_apoiador">Órgão / Entidade Apoiadora</option>
            <option value="instituicao_parceira">Instituição Parceira</option>
          </select>
        </div>
        <div class="field"><label>Ramo / Especialidade</label><input id="as-sector" /></div>
        <div class="field">
          <label>Modalidade</label>
          <select id="as-sup">
            <option value="patrocinio_financeiro">Patrocínio Financeiro</option>
            <option value="prestacao_servicos">Prestação de Serviços</option>
            <option value="apoio_institucional">Apoio Institucional</option>
          </select>
        </div>
        <div class="field"><label>Cidade</label><input id="as-city" required /></div>
        <div class="field"><label>UF</label><select id="as-uf">${BRAZIL_UFS.map((u) => `<option value="${u}">${u}</option>`).join('')}</select></div>
        <div class="field"><label>URL do site</label><input id="as-site" /></div>
        <div class="field"><label>URL do logotipo</label><input id="as-logo" /></div>
        <div class="field" style="grid-column:1/-1;"><label>Descrição do apoio</label><textarea id="as-desc" required></textarea></div>
        <div class="field"><label class="checkbox-row"><input type="checkbox" id="as-pub" checked /> Publicar imediatamente</label></div>
        <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary">Salvar Patrocinador / Parceiro</button></div>
      </form>
    </div>

    <div class="table-wrap">
      <table>
        <thead><tr><th>Organização</th><th>Categoria / Modalidade</th><th>Local</th><th>Status</th><th>Ações</th></tr></thead>
        <tbody>
          ${sponsors.length ? sponsors.map((s) => `
            <tr>
              <td><strong>${esc(s.organization_name)}</strong><br><small>${esc(s.sector || '')}</small></td>
              <td>${esc(s.category)}<br><small>${esc(s.support_type)}</small></td>
              <td>${esc(s.city)}/${esc(s.state)}</td>
              <td>${esc(s.status)} ${s.is_published ? '(Publicado)' : '(Oculto)'}</td>
              <td>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  <button type="button" class="btn btn-primary btn-sm" data-sp-rev="${s.id}" data-sp-st="approved">Aprovar e publicar</button>
                  <button type="button" class="btn btn-outline btn-sm" data-sp-rev="${s.id}" data-sp-st="rejected">Rejeitar</button>
                </div>
              </td>
            </tr>
          `).join('') : '<tr><td colspan="5">Nenhum patrocinador ou prestador cadastrado ainda.</td></tr>'}
        </tbody>
      </table>
    </div>
  `;

  document.getElementById('adm-sponsor-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/api/v1/admin/sponsors', {
        method: 'POST',
        body: JSON.stringify({
          organization_name: document.getElementById('as-org').value,
          category: document.getElementById('as-cat').value,
          sector: document.getElementById('as-sector').value,
          support_type: document.getElementById('as-sup').value,
          city: document.getElementById('as-city').value,
          state: document.getElementById('as-uf').value,
          website_url: document.getElementById('as-site').value || null,
          logo_url: document.getElementById('as-logo').value || null,
          description: document.getElementById('as-desc').value,
          status: 'approved',
          is_published: document.getElementById('as-pub').checked,
        }),
      });
      showToast('Patrocinador/parceiro salvo.');
      await refresh();
    } catch (err) {
      showToast(err.message);
    }
  });

  panel.querySelectorAll('[data-sp-rev]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const st = btn.getAttribute('data-sp-st');
      try {
        await apiFetch(`/api/v1/admin/sponsors/${btn.getAttribute('data-sp-rev')}/review`, {
          method: 'POST',
          body: JSON.stringify({ status: st, is_published: st === 'approved' }),
        });
        showToast('Status atualizado.');
        await refresh();
      } catch (err) {
        showToast(err.message);
      }
    });
  });
}
