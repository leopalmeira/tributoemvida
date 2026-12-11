import { mountFloatingArena } from './floating.js';
import { renderAdminPage } from './admin.js';
import { bindContributionWidgets, closePixModal, renderContributionWidgetHtml } from './pix-widget.js';
import { BRAZIL_UFS, apiFetch, esc, formatBRL, formatDateBR, safeUrl, showToast } from './utils.js';

const ILLUSTRATIVE_CATEGORIES = [
  { full_name: 'Categoria: Professor', profession: 'Professor', photo_url: '/static/assets/illustrative/professor.jpg', slug: null },
  { full_name: 'Categoria: Médica', profession: 'Médico', photo_url: '/static/assets/illustrative/medica.jpg', slug: null },
  { full_name: 'Categoria: Bombeiro', profession: 'Bombeiro', photo_url: '/static/assets/illustrative/bombeiro.jpg', slug: null },
  { full_name: 'Categoria: Policial', profession: 'Policial', photo_url: '/static/assets/illustrative/policial.jpg', slug: null },
  { full_name: 'Categoria: Gari', profession: 'Gari', photo_url: '/static/assets/illustrative/gari.jpg', slug: null },
  { full_name: 'Categoria: Enfermeira', profession: 'Enfermeiro', photo_url: '/static/assets/illustrative/enfermeira.jpg', slug: null },
];

let cleanupFloating = null;

function initChrome() {
  const header = document.getElementById('site-header');
  const toggle = document.getElementById('nav-toggle');
  const nav = document.getElementById('main-nav');

  window.addEventListener('scroll', () => {
    if (header) header.classList.toggle('scrolled', window.scrollY > 10);
  }, { passive: true });

  if (toggle && nav) {
    toggle.addEventListener('click', () => {
      const opened = nav.classList.toggle('open');
      toggle.setAttribute('aria-expanded', String(opened));
    });
  }

  document.addEventListener('click', (e) => {
    const link = e.target.closest('a[data-nav]');
    if (!link) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    const target = link.getAttribute('data-nav') || link.getAttribute('href');
    if (nav && nav.classList.contains('open')) {
      nav.classList.remove('open');
      if (toggle) toggle.setAttribute('aria-expanded', 'false');
    }
    navigate(target);
  });

  const modalClose = document.getElementById('pix-modal-close');
  const modal = document.getElementById('pix-modal');
  if (modalClose) modalClose.addEventListener('click', closePixModal);
  if (modal) {
    modal.addEventListener('click', (e) => {
      if (e.target === modal) closePixModal();
    });
  }
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closePixModal();
  });
  window.addEventListener('popstate', () => renderRoute(window.location.pathname));
}

export function navigate(path) {
  const clean = path || '/';
  if (window.location.pathname !== clean) {
    window.history.pushState({}, '', clean);
  }
  window.scrollTo({ top: 0, behavior: 'auto' });
  renderRoute(clean);
}

function updateActiveNav(path) {
  document.querySelectorAll('.nav-list a[data-nav]').forEach((a) => {
    const href = a.getAttribute('data-nav');
    const active = href === '/' ? path === '/' : path.startsWith(href);
    a.classList.toggle('active', active);
  });
}

async function renderRoute(rawPath) {
  const path = rawPath === '/' ? '/' : '/' + rawPath.replace(/^\/+|\/+$/g, '');
  updateActiveNav(path);

  if (cleanupFloating) {
    cleanupFloating();
    cleanupFloating = null;
  }

  const main = document.getElementById('main-content');
  if (!main) return;
  main.innerHTML = `<div class="section container"><p class="muted-text">Carregando...</p></div>`;

  try {
    if (path === '/') {
      await renderHome(main);
    } else if (path === '/homenageados') {
      await renderGalleryPage(main);
    } else if (path.startsWith('/homenageado/')) {
      const slug = decodeURIComponent(path.slice('/homenageado/'.length));
      await renderHonoreeDetailPage(main, slug);
    } else if (path === '/homenageado-da-semana') {
      await renderWeeklyPage(main);
    } else if (path === '/homenageados-do-mes') {
      await renderMonthlyPage(main);
    } else if (path === '/indicar') {
      renderNominatePage(main);
    } else if (path === '/como-funciona') {
      renderHowItWorksPage(main);
    } else if (path === '/transparencia') {
      await renderTransparencyPage(main);
    } else if (path === '/videos') {
      await renderVideosPage(main);
    } else if (path === '/homenagem-de-despedida') {
      renderFarewellPage(main);
    } else if (path === '/sobre') {
      renderAboutPage(main);
    } else if (path === '/patrocinadores') {
      await renderSponsorsPage(main);
    } else if (path === '/privacidade') {
      renderPrivacyPage(main);
    } else if (path === '/termos') {
      renderTermsPage(main);
    } else if (path === '/admin') {
      await renderAdminPage(main);
    } else {
      main.innerHTML = `
        <section class="section"><div class="container empty-box">
          <h1>Página não encontrada</h1>
          <p class="muted-text">O endereço acessado não existe.</p>
          <a href="/" data-nav="/" class="btn btn-primary">Voltar ao início</a>
        </div></section>
      `;
    }
  } catch (err) {
    main.innerHTML = `
      <section class="section"><div class="container">
        <div class="alert-box error">Não foi possível carregar esta página: ${esc(err.message)}</div>
      </div></section>
    `;
  }
}

async function renderHome(main) {
  const data = await apiFetch('/api/v1/public/home');
  const contents = data.contents || {};
  const hasRealFloating = data.floating_honorees && data.floating_honorees.length > 0;
  const floatingItems = hasRealFloating ? data.floating_honorees : ILLUSTRATIVE_CATEGORIES;

  main.innerHTML = `
    <!-- SEÇÃO 3: HERO -->
    <section class="hero">
      <div class="container hero-grid">
        <div>
          <span class="hero-badge">Movimento Nacional de Gratidão • Brasil</span>
          <h1 class="hero-title">${esc(contents.hero_title || 'UMA VIDA INTEIRA SERVINDO. AGORA É A NOSSA VEZ DE AGRADECER.')}</h1>
          <p class="hero-text">${esc(contents.hero_subtitle || '')}</p>
          <div class="hero-actions">
            <a href="/homenageados" data-nav="/homenageados" class="btn btn-gold">CONHECER OS HOMENAGEADOS</a>
            <a href="/indicar" data-nav="/indicar" class="btn btn-outline">INDICAR UMA PESSOA ESPECIAL</a>
          </div>
        </div>

        <div class="hero-mosaic" aria-label="Categorias de profissionais homenageados">
          ${ILLUSTRATIVE_CATEGORIES.map((cat) => `
            <div class="mosaic-card">
              <img src="${esc(cat.photo_url)}" alt="Profissional brasileiro — ${esc(cat.profession)}" />
              <span class="mosaic-label">${esc(cat.profession)}</span>
            </div>
          `).join('')}
          <p class="mosaic-caption">Composição ilustrativa das profissões que servem o Brasil.</p>
        </div>
      </div>
    </section>

    <!-- SEÇÃO 4: FOTOGRAFIAS FLUTUANTES -->
    <section class="floating-section" aria-label="Mural vivo de reconhecimento">
      <div class="container">
        <div class="floating-header">
          <div>
            <span class="eyebrow">Reconhecimento em Movimento</span>
            <h2 class="section-title" style="margin-bottom:4px;">Rostos de quem sustenta o país todos os dias</h2>
            <p class="muted-text">
              ${hasRealFloating
                ? 'Clique em qualquer homenagem publicada para conhecer a história completa.'
                : 'Composição ilustrativa • Fotografias reais autorizadas aparecem aqui após aprovação.'}
            </p>
          </div>
          <button type="button" class="btn btn-outline btn-sm" id="btn-toggle-floating">Pausar movimento</button>
        </div>

        <div class="floating-mobile-quote">
          <strong>"${esc(contents.manifesto_primary || 'Não espere uma despedida para reconhecer uma história. Homenageie em vida quem dedicou a vida a servir.')}"</strong>
          <span>${hasRealFloating ? 'Homenageados com autorização verificada' : 'Exibição ilustrativa — indique alguém especial'}</span>
        </div>

        <div class="floating-arena" id="floating-arena">
          <div class="floating-safe-center">
            <strong>"${esc(contents.manifesto_primary || 'Não espere uma despedida para reconhecer uma história. Homenageie em vida quem dedicou a vida a servir.')}"</strong>
            <span>${hasRealFloating ? 'Homenageados com autorização verificada' : 'Exibição ilustrativa — indique alguém especial'}</span>
          </div>
        </div>
      </div>
    </section>

    <!-- SEÇÃO 5: CARROSSEL SERVIDORES DO MÊS -->
    <section class="section">
      <div class="container">
        <div class="carousel-header">
          <div>
            <span class="eyebrow">Servidores do Mês</span>
            <h2 class="section-title">QUEM MERECE NOSSA GRATIDÃO?</h2>
            <p class="section-subtitle" style="margin-bottom:0;">Conheça as histórias de pessoas que dedicaram suas vidas a servir a sociedade.</p>
          </div>
          <div class="carousel-controls">
            <button type="button" class="carousel-arrow" id="car-prev" aria-label="Cartão anterior">‹</button>
            <button type="button" class="carousel-arrow" id="car-next" aria-label="Próximo cartão">›</button>
          </div>
        </div>

        ${renderMonthlyCarouselHtml(data.monthly_honorees)}
      </div>
    </section>

    <!-- SEÇÃO 6 & 7: HOMENAGEADO DA SEMANA + CONTRIBUIÇÃO PIX -->
    <section class="section section-alt" id="secao-semana">
      <div class="container">
        <span class="eyebrow">Destaque Nacional</span>
        <h2 class="section-title">NOSSO HOMENAGEADO DA SEMANA</h2>
        <p class="section-subtitle">
          Uma trajetória marcada por dedicação, compromisso e cuidado com a sociedade. Durante décadas, este profissional contribuiu para melhorar a vida de muitas pessoas. Agora chegou a nossa vez de agradecer.
        </p>
        ${renderWeeklySpotlightHtml(data.weekly_honoree)}
      </div>
    </section>

    <!-- SEÇÃO 8: DISTRIBUIÇÃO 95% / 5% -->
    <section class="section">
      <div class="container">
        ${renderSplitSectionHtml()}
      </div>
    </section>

    <!-- REDE DE APOIO: POSICIONADA APÓS A APRESENTAÇÃO DA TRANSPARÊNCIA -->
    <section class="section section-alt sponsor-network-section" aria-labelledby="home-sponsors-title">
      <div class="container">
        <div class="sponsor-network-heading">
          <div>
            <span class="eyebrow">Rede de apoio e reconhecimento</span>
            <h2 class="section-title" id="home-sponsors-title">Juntos, valorizamos quem dedica a vida a servir.</h2>
            <p class="section-subtitle">Conheça as empresas, instituições e órgãos que formalizaram seu apoio ao Tributo em Vida.</p>
          </div>
          <a href="/patrocinadores" data-nav="/patrocinadores" class="btn btn-outline">SEJA UM APOIADOR</a>
        </div>
        ${renderSponsorsGridHtml(data.sponsors)}
        <p class="sponsor-network-note">As marcas são exibidas somente após análise e autorização. A presença nesta seção não representa endosso de órgãos públicos a homenagens individuais.</p>
      </div>
    </section>

    <!-- SEÇÃO 13: COMO FUNCIONA (4 ETAPAS) -->
    <section class="section section-alt">
      <div class="container">
        ${renderHowItWorksGridHtml()}
      </div>
    </section>

    <!-- SEÇÃO 9 & 21: INDICAR + MENSAGEM INSTITUCIONAL -->
    <section class="section">
      <div class="container">
        <div class="quote-banner" style="margin-bottom:28px;">
          "${esc(contents.manifesto_categories || '')}"
          <div style="margin-top:10px;font-size:1rem;color:var(--gold);">
            ${esc(contents.manifesto_closing || 'Uma pequena contribuição pode fazer parte de uma grande homenagem.')}
          </div>
        </div>

        <div class="split-card" style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:18px;">
          <div style="max-width:680px;">
            <span class="eyebrow">Participação Popular</span>
            <h2 class="section-title">VOCÊ CONHECE ALGUÉM QUE MERECE SER HOMENAGEADO?</h2>
            <p class="muted-text">
              Talvez você tenha tido um professor que mudou sua vida, um bombeiro que dedicou décadas protegendo pessoas,
              um profissional da saúde que cuidou de milhares de pacientes ou alguém que trabalhou silenciosamente durante toda sua trajetória.
            </p>
          </div>
          <a href="/indicar" data-nav="/indicar" class="btn btn-primary">INDICAR UM PROFISSIONAL</a>
        </div>
      </div>
    </section>


  `;

  cleanupFloating = mountFloatingArena({
    container: document.getElementById('floating-arena'),
    items: floatingItems,
    isIllustrative: !hasRealFloating,
    toggleButton: document.getElementById('btn-toggle-floating'),
    onSelect: (item, illustrative) => {
      if (!illustrative && item.slug) {
        navigate(`/homenageado/${item.slug}`);
      } else {
        showToast(`${item.profession}: composição ilustrativa. Indique um profissional real!`);
      }
    },
  });

  bindCarouselEvents(main, data.monthly_honorees);
  bindContributionWidgets(main, () => renderHome(main));
}

function renderMonthlyCarouselHtml(items) {
  if (!items || !items.length) {
    return `
      <div class="empty-box">
        <p style="font-size:1.05rem;color:var(--green-dark);font-weight:600;margin-top:0;">
          Estamos preparando novas histórias para homenagear. Você também pode indicar alguém especial.
        </p>
        <a href="/indicar" data-nav="/indicar" class="btn btn-primary" style="margin-top:10px;">INDICAR UM PROFISSIONAL</a>
      </div>
    `;
  }
  return `
    <div class="carousel-track" id="monthly-track">
      ${items.map((h) => `
        <article class="honoree-card">
          <div class="honoree-card-media">
            <img src="${esc(safeUrl(h.photo_url, '/static/assets/og-share.svg'))}" alt="${esc(h.full_name)}" loading="lazy" />
            ${h.featured_month ? `<span class="month-pill">${esc(h.featured_month)}</span>` : ''}
          </div>
          <div class="honoree-card-body">
            <h3>${esc(h.full_name)}</h3>
            <div class="meta-line">${esc(h.profession)} • ${esc(h.city)}/${esc(h.state)}</div>
            <div class="muted-text" style="font-size:0.84rem;">Dedicação: ${esc(h.years_of_service)}</div>
            <p class="muted-text" style="flex:1;">${esc(h.short_bio)}</p>
            <a href="/homenageado/${esc(h.slug)}" data-nav="/homenageado/${esc(h.slug)}" class="btn btn-outline btn-sm" style="margin-top:8px;">CONHECER HISTÓRIA</a>
          </div>
        </article>
      `).join('')}
    </div>
    <div class="carousel-dots" id="monthly-dots">
      ${items.map((_, i) => `<button type="button" class="carousel-dot ${i === 0 ? 'active' : ''}" data-dot="${i}" aria-label="Ir para cartão ${i + 1}"></button>`).join('')}
    </div>
  `;
}

function bindCarouselEvents(root, items) {
  if (!items || !items.length) return;
  const track = root.querySelector('#monthly-track');
  const prev = root.querySelector('#car-prev');
  const next = root.querySelector('#car-next');
  const dots = root.querySelectorAll('#monthly-dots .carousel-dot');
  if (!track) return;

  const stepWidth = () => {
    const card = track.querySelector('.honoree-card');
    return card ? card.getBoundingClientRect().width + 16 : 300;
  };

  if (prev) prev.addEventListener('click', () => track.scrollBy({ left: -stepWidth(), behavior: 'smooth' }));
  if (next) next.addEventListener('click', () => track.scrollBy({ left: stepWidth(), behavior: 'smooth' }));

  dots.forEach((dot) => {
    dot.addEventListener('click', () => {
      const idx = Number(dot.getAttribute('data-dot'));
      track.scrollTo({ left: idx * stepWidth(), behavior: 'smooth' });
    });
  });

  track.addEventListener('scroll', () => {
    const idx = Math.round(track.scrollLeft / Math.max(1, stepWidth()));
    dots.forEach((d, i) => d.classList.toggle('active', i === idx));
  }, { passive: true });
}

function renderWeeklySpotlightHtml(h) {
  if (!h) {
    return `
      <div class="empty-box">
        <p style="font-size:1.05rem;color:var(--green-dark);font-weight:600;margin-top:0;">
          Nenhum homenageado da semana publicado ainda. Os valores e histórias exibidos aqui vêm exclusivamente de campanhas reais aprovadas.
        </p>
        <a href="/indicar" data-nav="/indicar" class="btn btn-primary" style="margin-top:10px;">INDICAR UM PROFISSIONAL</a>
      </div>
    `;
  }
  const camp = h.campaign;
  const pct = camp ? Math.min(100, camp.percent_achieved || 0) : 0;

  return `
    <article class="weekly-card">
      <div class="weekly-media">
        <img src="${esc(safeUrl(h.photo_url, '/static/assets/og-share.svg'))}" alt="${esc(h.full_name)}" />
      </div>
      <div class="weekly-content">
        <div>
          <div class="meta-line">${esc(h.profession)} • ${esc(h.city)}/${esc(h.state)} • ${esc(h.years_of_service)} de serviço</div>
          <h3 style="font-family:var(--font-serif);font-size:1.7rem;color:var(--green-dark);margin:4px 0 10px;">${esc(h.full_name)}</h3>
          <p style="margin:0 0 8px;">${esc(h.short_bio)}</p>
          <p class="muted-text"><strong>Motivo da homenagem:</strong> ${esc(h.tribute_reason)}</p>
        </div>

        ${camp ? `
          <div class="finance-panel">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <strong>${esc(camp.title)}</strong>
              <span class="step-num" style="margin:0;">Situação: ${esc(translateCampaignStatus(camp.status))}</span>
            </div>
            <div class="progress-track" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100">
              <div class="progress-fill" style="width:${pct}%"></div>
            </div>
            <div class="stats-grid">
              <div class="stat-box"><span>Arrecadado (confirmado)</span><strong>${formatBRL(camp.net_base_cents)}</strong></div>
              <div class="stat-box"><span>Meta da campanha</span><strong>${formatBRL(camp.goal_cents)}</strong></div>
              <div class="stat-box"><span>Contribuições confirmadas</span><strong>${camp.confirmed_count}</strong></div>
              <div class="stat-box"><span>Percentual • Prazo</span><strong>${pct}% • ${camp.ends_at ? formatDateBR(camp.ends_at) : 'Em aberto'}</strong></div>
            </div>
          </div>
          ${camp.status === 'open' ? renderContributionWidgetHtml(camp.id) : `<div class="alert-box">Campanha ${esc(translateCampaignStatus(camp.status))}.</div>`}
        ` : `<div class="alert-box">Campanha aguardando abertura no painel administrativo.</div>`}

        <div style="display:flex;gap:10px;flex-wrap:wrap;">
          <a href="/homenageado/${esc(h.slug)}" data-nav="/homenageado/${esc(h.slug)}" class="btn btn-outline">Ver história completa</a>
        </div>
      </div>
    </article>
  `;
}

function translateCampaignStatus(status) {
  return { draft: 'Rascunho', open: 'Aberta', closed: 'Encerrada', completed: 'Concluída', cancelled: 'Cancelada' }[status] || status;
}

function renderSplitSectionHtml() {
  return `
    <div class="split-card">
      <span class="eyebrow">Compromisso Financeiro</span>
      <h2 class="section-title">SUA CONTRIBUIÇÃO TEM UM PROPÓSITO.</h2>
      <p class="section-subtitle">
        Cada campanha possui controle financeiro independente e transparente. A regra institucional protege a parcela prometida ao homenageado:
      </p>
      <div class="split-bar" aria-label="95% destinados ao homenageado e 5% à manutenção da plataforma">
        <div class="split-bar-honoree">95% HOMENAGEADO</div>
        <div class="split-bar-platform">5%</div>
      </div>
      <div class="split-columns">
        <div class="split-item">
          <strong style="color:var(--green-dark);font-size:1.1rem;">95% — Homenageado (Exemplo: R$ 9.500,00 em R$ 10.000,00)</strong>
          <p class="muted-text" style="margin-top:6px;">Valor protegido e transferido diretamente por Pix ao profissional homenageado, com registro de entrega e comprovante mascarado na transparência.</p>
        </div>
        <div class="split-item gold">
          <strong style="color:var(--green-dark);font-size:1.1rem;">5% — Manutenção da Plataforma (Exemplo: R$ 500,00 em R$ 10.000,00)</strong>
          <p class="muted-text" style="margin-top:6px;">Destinados à infraestrutura, auditoria, verificação documental e operação nacional contínua, com custos e estornos registrados separadamente por campanha.</p>
        </div>
      </div>
    </div>
  `;
}

function renderHowItWorksGridHtml() {
  const steps = [
    ['01 — INDICAR', 'Qualquer pessoa pode indicar um profissional que dedicou a vida a servir.'],
    ['02 — HOMENAGEAR', 'A plataforma verifica a história e obtém autorização formal do profissional.'],
    ['03 — CONTRIBUIR', 'Pessoas de todo o Brasil escolhem contribuir com R$ 1,00, R$ 2,00, R$ 5,00 ou R$ 10,00 via Pix.'],
    ['04 — RECONHECER', 'O profissional recebe o valor destinado a ele (95%) e a entrega autorizada é registrada em vídeo.'],
  ];
  return `
    <span class="eyebrow">Passo a Passo</span>
    <h2 class="section-title">Como funciona o Tributo em Vida</h2>
    <p class="section-subtitle">Um fluxo claro, humano e auditável do início ao reconhecimento.</p>
    <div class="steps-grid">
      ${steps.map(([num, desc]) => `
        <article class="step-card">
          <span class="step-num">${esc(num)}</span>
          <p class="muted-text" style="color:var(--ink);">${esc(desc)}</p>
        </article>
      `).join('')}
    </div>
  `;
}

async function renderGalleryPage(main) {
  main.innerHTML = `
    <section class="section">
      <div class="container">
        <span class="eyebrow">Memorial Nacional</span>
        <h1 class="section-title">HISTÓRIAS QUE MERECEM SER LEMBRADAS.</h1>
        <p class="section-subtitle">Explore profissionais homenageados em todo o Brasil e filtre por profissão, estado ou cidade.</p>

        <form class="filters-bar" id="gallery-filters">
          <div class="field"><label for="f-prof">Profissão</label><input id="f-prof" placeholder="Ex.: Professor, Bombeiro..." /></div>
          <div class="field"><label for="f-uf">Estado (UF)</label><select id="f-uf"><option value="">Todos</option>${BRAZIL_UFS.map((u) => `<option value="${u}">${u}</option>`).join('')}</select></div>
          <div class="field"><label for="f-city">Cidade</label><input id="f-city" placeholder="Ex.: Recife, Curitiba..." /></div>
          <div style="display:flex;align-items:flex-end;"><button type="submit" class="btn btn-primary" style="width:100%;">Filtrar</button></div>
        </form>

        <div id="gallery-results"></div>
      </div>
    </section>
  `;

  async function loadGallery() {
    const q = new URLSearchParams();
    const prof = document.getElementById('f-prof').value.trim();
    const uf = document.getElementById('f-uf').value.trim();
    const city = document.getElementById('f-city').value.trim();
    if (prof) q.set('profession', prof);
    if (uf) q.set('state', uf);
    if (city) q.set('city', city);

    const res = await apiFetch(`/api/v1/public/honorees?${q.toString()}`);
    const target = document.getElementById('gallery-results');
    if (!res.items.length) {
      target.innerHTML = `
        <div class="empty-box">
          <p style="font-weight:600;color:var(--green-dark);margin-top:0;">Nenhum homenageado encontrado para os filtros atuais.</p>
          <a href="/indicar" data-nav="/indicar" class="btn btn-primary">Indicar um profissional</a>
        </div>
      `;
      return;
    }

    target.innerHTML = `
      <div class="cards-grid">
        ${res.items.map((h) => {
          const c = h.campaign;
          return `
            <article class="honoree-card" style="flex:none;">
              <div class="honoree-card-media">
                <img src="${esc(safeUrl(h.photo_url, '/static/assets/og-share.svg'))}" alt="${esc(h.full_name)}" loading="lazy" />
                ${c ? `<span class="month-pill">${esc(translateCampaignStatus(c.status))}</span>` : ''}
              </div>
              <div class="honoree-card-body">
                <h3>${esc(h.full_name)}</h3>
                <div class="meta-line">${esc(h.profession)} • ${esc(h.city)}/${esc(h.state)}</div>
                <p class="muted-text" style="flex:1;">${esc(h.short_bio)}</p>
                ${c ? `
                  <div style="font-size:0.84rem;background:var(--bg-light);padding:10px;border-radius:10px;">
                    <div>Arrecadado: <strong>${formatBRL(c.net_base_cents)}</strong></div>
                    <div>Transferido ao homenageado: <strong>${formatBRL(c.transferred_cents)}</strong></div>
                  </div>
                ` : ''}
                <a href="/homenageado/${esc(h.slug)}" data-nav="/homenageado/${esc(h.slug)}" class="btn btn-primary btn-sm">VER HOMENAGEM</a>
              </div>
            </article>
          `;
        }).join('')}
      </div>
    `;
  }

  document.getElementById('gallery-filters').addEventListener('submit', (e) => {
    e.preventDefault();
    loadGallery();
  });
  await loadGallery();
}

async function renderHonoreeDetailPage(main, slug) {
  const h = await apiFetch(`/api/v1/public/honorees/${encodeURIComponent(slug)}`);
  const camp = h.campaign;
  const pct = camp ? Math.min(100, camp.percent_achieved || 0) : 0;

  main.innerHTML = `
    <section class="section">
      <div class="container">
        <a href="/homenageados" data-nav="/homenageados" class="muted-text">← Voltar para homenageados</a>
        <div class="weekly-card" style="margin-top:14px;">
          <div class="weekly-media">
            <img src="${esc(safeUrl(h.photo_url, '/static/assets/og-share.svg'))}" alt="${esc(h.full_name)}" />
          </div>
          <div class="weekly-content">
            <div>
              <span class="eyebrow">${esc(h.profession)} • ${esc(h.city)}/${esc(h.state)}</span>
              <h1 class="section-title" style="margin-bottom:6px;">${esc(h.full_name)}</h1>
              <p class="muted-text"><strong>Instituição:</strong> ${esc(h.institution || 'Não informada')} • <strong>Dedicação:</strong> ${esc(h.years_of_service)}</p>
            </div>
            <div>
              <h2 style="font-size:1.1rem;color:var(--green-dark);margin-bottom:6px;">História profissional</h2>
              <p style="white-space:pre-line;margin-top:0;">${esc(h.full_story)}</p>
              <h2 style="font-size:1.1rem;color:var(--green-dark);margin-bottom:6px;">Motivo da homenagem</h2>
              <p style="white-space:pre-line;margin-top:0;">${esc(h.tribute_reason)}</p>
            </div>
            ${camp ? `
              <div class="finance-panel">
                <strong>${esc(camp.title)}</strong>
                <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
                <div class="stats-grid">
                  <div class="stat-box"><span>Arrecadado</span><strong>${formatBRL(camp.net_base_cents)}</strong></div>
                  <div class="stat-box"><span>Meta</span><strong>${formatBRL(camp.goal_cents)}</strong></div>
                  <div class="stat-box"><span>95% Homenageado</span><strong>${formatBRL(camp.honoree_share_cents)}</strong></div>
                  <div class="stat-box"><span>Contribuições</span><strong>${camp.confirmed_count}</strong></div>
                </div>
              </div>
              ${camp.status === 'open' ? renderContributionWidgetHtml(camp.id) : `<div class="alert-box">Campanha ${esc(translateCampaignStatus(camp.status))}.</div>`}
            ` : ''}
          </div>
        </div>

        ${h.videos && h.videos.length ? `
          <div style="margin-top:32px;">
            <h2 class="section-title">Registro da Entrega</h2>
            <div class="cards-grid">
              ${h.videos.map((v) => renderVideoCardHtml({ ...v, full_name: h.full_name, profession: h.profession })).join('')}
            </div>
          </div>
        ` : ''}
      </div>
    </section>
  `;
  bindContributionWidgets(main, () => renderHonoreeDetailPage(main, slug));
}

async function renderWeeklyPage(main) {
  const res = await apiFetch('/api/v1/public/weekly');
  main.innerHTML = `
    <section class="section">
      <div class="container">
        <span class="eyebrow">Destaque Semanal</span>
        <h1 class="section-title">NOSSO HOMENAGEADO DA SEMANA</h1>
        <p class="section-subtitle">Uma trajetória marcada por dedicação, compromisso e cuidado com a sociedade.</p>
        ${renderWeeklySpotlightHtml(res.honoree)}
      </div>
    </section>
  `;
  bindContributionWidgets(main, () => renderWeeklyPage(main));
}

async function renderMonthlyPage(main) {
  const res = await apiFetch('/api/v1/public/honorees?monthly=true');
  main.innerHTML = `
    <section class="section">
      <div class="container">
        <span class="eyebrow">Seleção Mensal</span>
        <h1 class="section-title">QUEM MERECE NOSSA GRATIDÃO?</h1>
        <p class="section-subtitle">Conheça as histórias dos profissionais selecionados para a homenagem do mês.</p>
        ${res.items.length ? `
          <div class="cards-grid">
            ${res.items.map((h) => `
              <article class="honoree-card" style="flex:none;">
                <div class="honoree-card-media">
                  <img src="${esc(safeUrl(h.photo_url, '/static/assets/og-share.svg'))}" alt="${esc(h.full_name)}" loading="lazy" />
                  ${h.featured_month ? `<span class="month-pill">${esc(h.featured_month)}</span>` : ''}
                </div>
                <div class="honoree-card-body">
                  <h3>${esc(h.full_name)}</h3>
                  <div class="meta-line">${esc(h.profession)} • ${esc(h.city)}/${esc(h.state)}</div>
                  <p class="muted-text" style="flex:1;">${esc(h.short_bio)}</p>
                  <a href="/homenageado/${esc(h.slug)}" data-nav="/homenageado/${esc(h.slug)}" class="btn btn-primary btn-sm">CONHECER HISTÓRIA</a>
                </div>
              </article>
            `).join('')}
          </div>
        ` : `<div class="empty-box">Estamos preparando novas histórias para homenagear. Você também pode indicar alguém especial.</div>`}
      </div>
    </section>
  `;
}

function renderNominatePage(main) {
  main.innerHTML = `
    <section class="section">
      <div class="container" style="max-width:860px;">
        <span class="eyebrow">Indicação Popular</span>
        <h1 class="section-title">VOCÊ CONHECE ALGUÉM QUE MERECE SER HOMENAGEADO?</h1>
        <p class="section-subtitle">
          A indicação fica pendente de análise. Nossa equipe verifica as informações e solicita autorização formal do profissional antes de qualquer publicação.
        </p>

        <form class="form-card" id="nomination-form">
          <div class="form-grid two-col">
            <div class="field"><label for="n-name">Nome completo do profissional *</label><input id="n-name" required minlength="3" /></div>
            <div class="field"><label for="n-prof">Profissão *</label><input id="n-prof" required placeholder="Ex.: Professor, Bombeiro, Gari, Enfermeiro..." /></div>
            <div class="field"><label for="n-city">Cidade *</label><input id="n-city" required /></div>
            <div class="field"><label for="n-uf">Estado (UF) *</label><select id="n-uf" required><option value="">Selecione...</option>${BRAZIL_UFS.map((u) => `<option value="${u}">${u}</option>`).join('')}</select></div>
            <div class="field"><label for="n-inst">Instituição onde trabalhou *</label><input id="n-inst" required /></div>
            <div class="field"><label for="n-years">Tempo aproximado de serviço *</label><input id="n-years" required placeholder="Ex.: 28 anos" /></div>
            <div class="field" style="grid-column:1/-1;"><label for="n-story">História profissional (mín. 30 caracteres) *</label><textarea id="n-story" required minlength="30"></textarea></div>
            <div class="field" style="grid-column:1/-1;"><label for="n-reason">Motivo da indicação *</label><textarea id="n-reason" required minlength="15"></textarea></div>
            <div class="field" style="grid-column:1/-1;">
              <label for="n-photo-file">Fotografia opcional (PNG, JPEG ou WEBP até 5 MB)</label>
              <input id="n-photo-file" type="file" accept="image/png,image/jpeg,image/webp" />
              <input type="hidden" id="n-photo-url" value="" />
              <small id="n-photo-status" class="muted-text"></small>
            </div>
            <div class="field"><label for="n-ind-name">Seu nome (quem está indicando) *</label><input id="n-ind-name" required minlength="3" /></div>
            <div class="field"><label for="n-ind-email">Seu e-mail *</label><input id="n-ind-email" type="email" required /></div>
            <div class="field"><label for="n-ind-phone">Seu telefone / WhatsApp *</label><input id="n-ind-phone" required minlength="8" /></div>
            <div class="hp-trap" aria-hidden="true"><label>Site<input id="n-trap" tabindex="-1" autocomplete="off" /></label></div>
            <div class="field" style="grid-column:1/-1;">
              <label class="checkbox-row">
                <input type="checkbox" id="n-consent" required />
                <span>Concordo com a <a href="/privacidade" data-nav="/privacidade">Política de Privacidade (LGPD)</a> e declaro que as informações são verdadeiras para análise interna antes de contato e autorização do homenageado.</span>
              </label>
            </div>
            <div style="grid-column:1/-1;">
              <button type="submit" class="btn btn-primary" id="n-submit">ENVIAR INDICAÇÃO PARA ANÁLISE</button>
            </div>
          </div>
          <div id="n-feedback" style="margin-top:16px;"></div>
        </form>
      </div>
    </section>
  `;

  document.getElementById('n-photo-file').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    const st = document.getElementById('n-photo-status');
    if (!file) return;
    st.textContent = 'Enviando fotografia...';
    const fd = new FormData();
    fd.append('file', file);
    try {
      const up = await apiFetch('/api/v1/uploads/photo?category=photos', { method: 'POST', body: fd });
      document.getElementById('n-photo-url').value = up.url;
      st.textContent = 'Fotografia anexada com segurança.';
    } catch (err) {
      st.textContent = err.message;
    }
  });

  document.getElementById('nomination-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = document.getElementById('n-submit');
    const fb = document.getElementById('n-feedback');
    btn.disabled = true;
    fb.innerHTML = '';
    try {
      const res = await apiFetch('/api/v1/nominations', {
        method: 'POST',
        body: JSON.stringify({
          honoree_name: document.getElementById('n-name').value,
          profession: document.getElementById('n-prof').value,
          city: document.getElementById('n-city').value,
          state: document.getElementById('n-uf').value,
          institution: document.getElementById('n-inst').value,
          years_of_service: document.getElementById('n-years').value,
          story: document.getElementById('n-story').value,
          reason: document.getElementById('n-reason').value,
          photo_url: document.getElementById('n-photo-url').value || null,
          nominator_name: document.getElementById('n-ind-name').value,
          nominator_email: document.getElementById('n-ind-email').value,
          nominator_phone: document.getElementById('n-ind-phone').value,
          lgpd_consent: document.getElementById('n-consent').checked,
          website_trap: document.getElementById('n-trap').value,
        }),
      });
      fb.innerHTML = `
        <div class="alert-box success">
          <strong>${esc(res.message)}</strong><br>
          Protocolo de acompanhamento: <code>${esc(res.protocol_code)}</code> (Status: pendente de análise).
        </div>
      `;
      e.target.reset();
      document.getElementById('n-photo-url').value = '';
      document.getElementById('n-photo-status').textContent = '';
    } catch (err) {
      fb.innerHTML = `<div class="alert-box error">${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  });
}

function renderHowItWorksPage(main) {
  main.innerHTML = `
    <section class="section"><div class="container">${renderHowItWorksGridHtml()}</div></section>
    <section class="section section-alt"><div class="container">${renderSplitSectionHtml()}</div></section>
  `;
}

async function renderTransparencyPage(main) {
  const data = await apiFetch('/api/v1/public/transparency');
  main.innerHTML = `
    <section class="section">
      <div class="container">
        <span class="eyebrow">Prestação de Contas Real</span>
        <h1 class="section-title">TRANSPARÊNCIA É UMA FORMA DE RESPEITO.</h1>
        <p class="section-subtitle">Todos os valores abaixo são calculados diretamente a partir das operações confirmadas no banco de dados da plataforma.</p>

        <div class="kpi-grid">
          <div class="kpi-card"><span>Total arrecadado (líquido de estornos)</span><strong>${formatBRL(data.total_collected_cents)}</strong></div>
          <div class="kpi-card"><span>Total transferido aos homenageados</span><strong>${formatBRL(data.total_transferred_cents)}</strong></div>
          <div class="kpi-card"><span>Homenagens com repasse realizado</span><strong>${data.honorees_recognized_count}</strong></div>
          <div class="kpi-card"><span>Contribuições confirmadas</span><strong>${data.confirmed_contributions_count}</strong></div>
          <div class="kpi-card"><span>Campanhas abertas</span><strong>${data.open_campaigns_count}</strong></div>
          <div class="kpi-card"><span>Campanhas encerradas/concluídas</span><strong>${data.closed_campaigns_count}</strong></div>
          <div class="kpi-card"><span>Parcela destinada aos profissionais (95%)</span><strong>${formatBRL(data.honoree_reserved_cents)}</strong></div>
          <div class="kpi-card"><span>Parcela de manutenção (5%)</span><strong>${formatBRL(data.platform_maintenance_cents)}</strong></div>
        </div>

        <h2 style="font-family:var(--font-serif);color:var(--green-dark);">Relatório por Campanha</h2>
        <div class="table-wrap" style="margin-bottom:28px;">
          <table>
            <thead><tr><th>Campanha</th><th>Profissional</th><th>Status</th><th>Arrecadado</th><th>Estornos</th><th>95% Homenageado</th><th>5% Plataforma</th><th>Transferido</th></tr></thead>
            <tbody>
              ${data.campaigns.length ? data.campaigns.map((c) => `
                <tr>
                  <td><a href="/homenageado/${esc(c.honoree_slug)}" data-nav="/homenageado/${esc(c.honoree_slug)}"><strong>${esc(c.title)}</strong></a></td>
                  <td>${esc(c.honoree_name)} (${esc(c.city)}/${esc(c.state)})</td>
                  <td>${esc(translateCampaignStatus(c.status))}</td>
                  <td>${formatBRL(c.net_base_cents)}</td>
                  <td>${formatBRL(c.refunded_cents)}</td>
                  <td>${formatBRL(c.honoree_share_cents)}</td>
                  <td>${formatBRL(c.platform_share_cents)}</td>
                  <td><strong>${formatBRL(c.transferred_cents)}</strong></td>
                </tr>
              `).join('') : '<tr><td colspan="8">Nenhuma campanha publicada ainda.</td></tr>'}
            </tbody>
          </table>
        </div>

        <h2 style="font-family:var(--font-serif);color:var(--green-dark);">Histórico de Repasses e Comprovantes (Dados Sensíveis Ocultados)</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Data</th><th>Homenageado</th><th>Valor Transferido</th><th>Chave Pix Mascarada</th><th>Comprovante</th></tr></thead>
            <tbody>
              ${data.transfers.length ? data.transfers.map((t) => `
                <tr>
                  <td>${formatDateBR(t.transferred_at)}</td>
                  <td>${esc(t.honoree_name)} (${esc(t.profession)})</td>
                  <td><strong>${formatBRL(t.transferred_cents)}</strong></td>
                  <td><code>${esc(t.masked_pix_destination)}</code></td>
                  <td><code>${esc(t.receipt_code)}</code> ${t.receipt_public_url ? `<a href="${esc(safeUrl(t.receipt_public_url))}" target="_blank" rel="noopener">Abrir</a>` : ''}</td>
                </tr>
              `).join('') : '<tr><td colspan="5">Nenhum repasse registrado até o momento.</td></tr>'}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  `;
}

function renderVideoCardHtml(v) {
  const url = safeUrl(v.video_url);
  let playerHtml = `<p class="muted-text" style="padding:16px;">Link de vídeo indisponível.</p>`;
  if (url.includes('youtube.com/embed/') || url.includes('player.vimeo.com/video/')) {
    playerHtml = `<iframe class="video-frame" src="${esc(url)}" title="${esc(v.title)}" allowfullscreen loading="lazy"></iframe>`;
  } else if (url) {
    playerHtml = `<video class="video-frame" controls preload="metadata" ${v.thumbnail_url ? `poster="${esc(safeUrl(v.thumbnail_url))}"` : ''}><source src="${esc(url)}" />Seu navegador não suporta reprodução de vídeo.</video>`;
  }

  return `
    <article class="video-card">
      ${playerHtml}
      <div style="padding:16px;">
        <h3 style="margin:0 0 4px;font-family:var(--font-serif);color:var(--green-dark);">${esc(v.full_name || v.title)}</h3>
        <div class="meta-line">${esc(v.profession || '')} • Entrega: ${formatDateBR(v.delivered_at)} • Valor: ${formatBRL(v.transferred_cents)}</div>
        ${v.honoree_message ? `<p class="muted-text" style="margin-top:8px;">"${esc(v.honoree_message)}"</p>` : ''}
      </div>
    </article>
  `;
}

async function renderVideosPage(main) {
  const res = await apiFetch('/api/v1/public/videos');
  main.innerHTML = `
    <section class="section">
      <div class="container">
        <span class="eyebrow">Entregas Autorizadas</span>
        <h1 class="section-title">GRATIDÃO QUE SE TRANSFORMA EM GESTO.</h1>
        <p class="section-subtitle">Registros em vídeo dos profissionais recebendo sua homenagem por Pix, publicados exclusivamente mediante autorização.</p>
        ${res.items.length
          ? `<div class="cards-grid">${res.items.map(renderVideoCardHtml).join('')}</div>`
          : `<div class="empty-box">Os vídeos das entregas aparecerão aqui assim que as primeiras campanhas forem concluídas e autorizadas.</div>`}
      </div>
    </section>
  `;
}

function renderFarewellPage(main) {
  main.innerHTML = `
    <section class="farewell-hero">
      <div class="container farewell-hero-grid">
        <div class="farewell-hero-copy">
          <span class="farewell-kicker">Programa de reconhecimento social • Tributo em Vida</span>
          <h1>Uma carreira inteira servindo. Uma despedida que merece ser lembrada.</h1>
          <p>Transforme o último dia de trabalho de um servidor público em um momento de gratidão. Reúna colegas, amigos e familiares para preparar uma homenagem especial, entregar pessoalmente e celebrar uma trajetória de dedicação à sociedade.</p>
          <div class="farewell-actions">
            <a href="/indicar" data-nav="/indicar" class="btn btn-gold">COMEÇAR UMA HOMENAGEM</a>
            <a href="#farewell-how" class="btn btn-outline farewell-outline">ENTENDA COMO FUNCIONA</a>
          </div>
          <p class="farewell-hero-note">Para aposentadorias, encerramento de carreira, transferência ou último dia de serviço.</p>
        </div>
        <div class="farewell-hero-seal" aria-label="Reconhecimento e gratidão">
          <div class="farewell-seal-inner">
            <span class="farewell-seal-symbol">✦</span>
            <strong>Uma história de serviço merece uma despedida à altura.</strong>
            <span>RECONHECIMENTO • GRATIDÃO • MEMÓRIA</span>
          </div>
        </div>
      </div>
    </section>

    <section class="section farewell-intro">
      <div class="container farewell-narrow">
        <span class="eyebrow">Uma homenagem em vida, no momento certo</span>
        <h2 class="section-title">Não deixe o agradecimento para depois.</h2>
        <p>Depois de tantos anos atendendo, ensinando, protegendo, cuidando e trabalhando pelo bem coletivo, o servidor merece ouvir o quanto sua presença fez diferença. O Tributo em Vida ajuda a transformar esse sentimento em uma homenagem organizada, preparada por quem compartilhou essa caminhada.</p>
        <div class="farewell-quote">“O último dia de trabalho não precisa ser apenas uma despedida. Pode ser o dia em que uma vida de dedicação recebe o reconhecimento que merece.”</div>
      </div>
    </section>

    <section class="section section-alt" id="farewell-how">
      <div class="container">
        <div class="farewell-section-heading">
          <span class="eyebrow">Como organizar</span>
          <h2 class="section-title">Uma homenagem construída por muitas pessoas.</h2>
          <p class="section-subtitle">A equipe, os colegas e a família podem participar de diferentes formas, respeitando sempre a vontade do homenageado.</p>
        </div>
        <div class="farewell-steps">
          <article class="farewell-step"><span>01</span><h3>Conte a trajetória</h3><p>Apresente o servidor, sua função, órgão ou instituição, tempo de serviço e o motivo da homenagem.</p></article>
          <article class="farewell-step"><span>02</span><h3>Reúna as lembranças</h3><p>Convide colegas e familiares a compartilhar mensagens, fotografias e vídeos autorizados.</p></article>
          <article class="farewell-step"><span>03</span><h3>Prepare o presente</h3><p>Organize uma placa, certificado, quadro comemorativo, álbum de memórias ou outro presente coletivo.</p></article>
          <article class="farewell-step"><span>04</span><h3>Entregue pessoalmente</h3><p>Planeje a homenagem para o último dia de trabalho ou cerimônia de aposentadoria e, com autorização, registre o momento.</p></article>
        </div>
      </div>
    </section>

    <section class="section">
      <div class="container farewell-gift-grid">
        <div>
          <span class="eyebrow">O que pode fazer parte</span>
          <h2 class="section-title">Um presente com significado, não apenas uma lembrança.</h2>
          <p class="muted-text">A homenagem pode ser simples ou coletiva. O mais importante é que ela represente a história real do servidor e seja entregue com respeito e carinho.</p>
        </div>
        <div class="farewell-gift-list">
          <div><span>✦</span><p><strong>Certificado de reconhecimento</strong><small>Uma declaração formal e personalizada de gratidão.</small></p></div>
          <div><span>✦</span><p><strong>Placa ou quadro comemorativo</strong><small>Um presente físico para marcar a trajetória profissional.</small></p></div>
          <div><span>✦</span><p><strong>Mural de mensagens e fotografias</strong><small>Recordações e palavras de quem trabalhou ao lado do homenageado.</small></p></div>
          <div><span>✦</span><p><strong>Vídeo de homenagem</strong><small>Depoimentos de colegas, amigos e familiares, mediante autorização.</small></p></div>
        </div>
      </div>
    </section>

    <section class="section section-alt">
      <div class="container farewell-audience">
        <span class="eyebrow">Quem pode organizar</span>
        <h2 class="section-title">Toda a comunidade pode participar.</h2>
        <div class="farewell-audience-grid">
          <div><strong>Equipes e colegas</strong><p>Servidores que desejam reconhecer alguém que compartilhou anos de trabalho.</p></div>
          <div><strong>Familiares e amigos</strong><p>Pessoas próximas que querem celebrar uma trajetória de dedicação ao serviço público.</p></div>
          <div><strong>Associações e grupos</strong><p>Entidades e grupos da sociedade civil que desejam organizar uma homenagem coletiva.</p></div>
        </div>
      </div>
    </section>

    <section class="section">
      <div class="container farewell-final">
        <span class="eyebrow">Faça parte deste reconhecimento</span>
        <h2>O servidor merece saber, ainda em vida, que seu trabalho fez a diferença.</h2>
        <p>Comece contando a história do profissional. A indicação será analisada pela equipe do Tributo em Vida, que poderá solicitar informações e autorizações antes de qualquer publicação ou divulgação.</p>
        <a href="/indicar" data-nav="/indicar" class="btn btn-gold">INDICAR PARA UMA HOMENAGEM DE DESPEDIDA</a>
      </div>
    </section>

    <section class="section farewell-disclaimer">
      <div class="container">
        <strong>Independência institucional e respeito ao servidor</strong>
        <p>O Tributo em Vida é uma iniciativa independente da sociedade civil. Não é órgão público, não representa governos e não fala em nome de repartições ou instituições. A realização de qualquer homenagem em local de trabalho depende de autorização dos responsáveis pelo espaço e do consentimento do homenageado. A publicação de fotos, vídeos e mensagens depende das autorizações aplicáveis.</p>
      </div>
    </section>
  `;
}

function renderAboutPage(main) {
  main.innerHTML = `
    <section class="section">
      <div class="container" style="max-width:860px;">
        <span class="eyebrow">Nossa Missão</span>
        <h1 class="section-title">Sobre o Tributo em Vida</h1>
        <div class="quote-banner" style="margin:18px 0;">
          "Não espere uma despedida para reconhecer uma história. Homenageie em vida quem dedicou a vida a servir."
        </div>
        <p>O <strong>Tributo em Vida</strong> (tributoemvida.org) é uma iniciativa independente de alcance nacional criada para transformar a gratidão silenciosa da sociedade em reconhecimento concreto e digno.</p>
        <p>Professores, médicos, enfermeiros, bombeiros, policiais, garis e tantos outros profissionais dedicam décadas de trabalho ao bem comum. Nossa missão é contar suas histórias, mobilizar pequenas contribuições populares via Pix (R$ 1,00, R$ 2,00, R$ 5,00 ou R$ 10,00) e entregar 95% dos recursos diretamente ao homenageado.</p>
        <div class="alert-box" style="margin-top:18px;">
          <strong>Independência Institucional:</strong> O Tributo em Vida não possui vínculo com governos, prefeituras, polícias, corpos de bombeiros ou qualquer órgão público.
        </div>
      </div>
    </section>
  `;
}

function renderPrivacyPage(main) {
  main.innerHTML = `
    <section class="section">
      <div class="container" style="max-width:860px;">
        <span class="eyebrow">LGPD — Lei nº 13.709/2018</span>
        <h1 class="section-title">Política de Privacidade e Proteção de Dados</h1>
        <div class="form-card">
          <p><strong>1. Dados coletados:</strong> Nas indicações, coletamos dados de contato de quem indica e informações profissionais para análise interna. Nenhuma indicação é publicada automaticamente.</p>
          <p><strong>2. Consentimento para imagem e vídeo:</strong> Fotografias e vídeos de homenageados só são publicados após verificação documental e consentimento expresso do profissional.</p>
          <p><strong>3. Proteção financeira e Pix:</strong> Não armazenamos senhas bancárias nem dados sensíveis desnecessários. Chaves Pix e comprovantes exibidos na página de transparência têm dados pessoais ocultados/mascarados.</p>
          <p><strong>4. Direitos do titular:</strong> O titular pode solicitar acesso, correção, revogação de consentimento ou exclusão de dados pessoais nos termos da LGPD.</p>
        </div>
      </div>
    </section>
  `;
}

function renderTermsPage(main) {
  main.innerHTML = `
    <section class="section">
      <div class="container" style="max-width:860px;">
        <span class="eyebrow">Regras da Plataforma</span>
        <h1 class="section-title">Termos de Uso</h1>
        <div class="form-card">
          <p><strong>1. Natureza da iniciativa:</strong> O Tributo em Vida é uma plataforma independente de reconhecimento popular, sem representação oficial de entidades públicas.</p>
          <p><strong>2. Contribuições via Pix:</strong> As contribuições ocorrem nos valores fixos de R$ 1,00, R$ 2,00, R$ 5,00 ou R$ 10,00, processadas exclusivamente por provedor Pix homologado e contabilizadas somente após confirmação por webhook autenticado.</p>
          <p><strong>3. Distribuição (95% / 5%):</strong> 95% da base líquida confirmada de cada campanha são protegidos para repasse ao homenageado e 5% destinam-se à manutenção da plataforma.</p>
          <p><strong>4. Curadoria:</strong> A equipe reserva-se o direito de verificar fatos, solicitar autorizações e aprovar ou recusar indicações.</p>
        </div>
      </div>
    </section>
  `;
}

const SPONSOR_CATEGORY_LABELS = {
  empresa_privada: 'Empresa Patrocinadora',
  prestador_servicos: 'Prestador de Serviços',
  instituicao_parceira: 'Instituição Parceira',
  orgao_apoiador: 'Órgão / Entidade Apoiadora',
};

const SUPPORT_TYPE_LABELS = {
  patrocinio_financeiro: 'Patrocínio Financeiro',
  prestacao_servicos: 'Prestação de Serviços',
  apoio_institucional: 'Apoio Institucional',
};

function renderSponsorsGridHtml(items) {
  const all = Array.isArray(items) ? items : [];
  const companies = all.filter((s) => ['empresa_privada', 'prestador_servicos'].includes(s.category));
  const institutions = all.filter((s) => ['orgao_apoiador', 'instituicao_parceira'].includes(s.category));

  const renderGroup = (title, description, group, emptyMessage, icon) => {
    if (!group.length) {
      return `
        <section class="sponsor-group" aria-label="${esc(title)}">
          <div class="sponsor-group-heading">
            <span class="sponsor-group-icon" aria-hidden="true">${icon}</span>
            <div><h3>${esc(title)}</h3><p>${esc(description)}</p></div>
          </div>
          <div class="sponsor-empty-state">${esc(emptyMessage)}</div>
        </section>
      `;
    }
    return `
      <section class="sponsor-group" aria-label="${esc(title)}">
        <div class="sponsor-group-heading">
          <span class="sponsor-group-icon" aria-hidden="true">${icon}</span>
          <div><h3>${esc(title)}</h3><p>${esc(description)}</p></div>
        </div>
        <div class="cards-grid sponsor-cards-grid">
          ${group.map((s) => `
            <article class="sponsor-card">
              <div class="sponsor-head">
                ${s.logo_url ? `<img src="${esc(safeUrl(s.logo_url))}" alt="Logotipo de ${esc(s.organization_name)}" class="sponsor-logo" loading="lazy" />` : '<div class="sponsor-logo-placeholder" aria-hidden="true">✦</div>'}
                <div>
                  <span class="sponsor-badge">${esc(SPONSOR_CATEGORY_LABELS[s.category] || s.category)}</span>
                  <h4>${esc(s.organization_name)}</h4>
                  <div class="muted-text sponsor-meta">${esc(s.sector ? s.sector + ' • ' : '')}${esc(s.city)}/${esc(s.state)}</div>
                </div>
              </div>
              <p class="muted-text sponsor-description">${esc(s.description)}</p>
              <div class="sponsor-card-footer">
                <strong>${esc(SUPPORT_TYPE_LABELS[s.support_type] || s.support_type)}</strong>
                ${s.website_url ? `<a href="${esc(safeUrl(s.website_url))}" target="_blank" rel="noopener noreferrer" class="btn btn-outline btn-sm">Site oficial</a>` : ''}
              </div>
            </article>
          `).join('')}
        </div>
      </section>
    `;
  };

  if (!all.length) {
    return `
      <div class="sponsor-empty-overview">
        <span class="sponsor-empty-mark" aria-hidden="true">✦</span>
        <div><strong>Estamos formando nossa rede de apoio.</strong><p>As primeiras marcas serão apresentadas aqui após a formalização e aprovação das parcerias.</p></div>
        <a href="/patrocinadores" data-nav="/patrocinadores" class="btn btn-primary btn-sm">Conheça como apoiar</a>
      </div>
    `;
  }

  return `
    <div class="sponsor-groups">
      ${renderGroup('Empresas apoiadoras', 'Empresas privadas e prestadores de serviços que contribuem com recursos, conhecimento ou estrutura.', companies, 'Ainda não há empresas apoiadoras publicadas.', '◆')}
      ${renderGroup('Órgãos públicos e instituições parceiras', 'Instituições com parceria formalizada e autorização para divulgação nesta página.', institutions, 'Ainda não há órgãos públicos ou instituições parceiras publicados.', '◇')}
    </div>
  `;
}

async function renderSponsorsPage(main) {
  main.innerHTML = `
    <section class="section">
      <div class="container">
        <span class="eyebrow">Patrocínio e Serviços</span>
        <h1 class="section-title">Empresas Patrocinadoras, Órgãos e Prestadores de Serviços</h1>
        <p class="section-subtitle">
          Empresas privadas, entidades de classe, órgãos apoiadores e prestadores de serviços (audiovisual, contabilidade, jurídico, tecnologia e logística) podem apoiar o Tributo em Vida sem interferir na independência editorial nem na regra de 95% para o homenageado.
        </p>

        <div class="admin-tabs" id="sp-filter-tabs">
          <button type="button" class="tab-btn active" data-sp-cat="">Todos</button>
          <button type="button" class="tab-btn" data-sp-cat="empresa_privada">Empresas</button>
          <button type="button" class="tab-btn" data-sp-cat="prestador_servicos">Prestadores de Serviços</button>
          <button type="button" class="tab-btn" data-sp-cat="orgao_apoiador">Órgãos / Entidades</button>
          <button type="button" class="tab-btn" data-sp-cat="instituicao_parceira">Instituições Parceiras</button>
        </div>

        <div id="sp-list-target" style="margin-bottom:36px;"></div>

        <div class="form-card" style="max-width:860px;margin:0 auto;">
          <span class="eyebrow">Cadastro de Apoio</span>
          <h2 class="section-title" style="font-size:1.65rem;">Quero patrocinar ou prestar serviços ao Tributo em Vida</h2>
          <p class="muted-text" style="margin-bottom:18px;">
            Todas as propostas passam por análise de integridade e autorização antes de qualquer publicação.
          </p>

          <form id="sponsor-form" class="form-grid two-col">
            <div class="field"><label for="sp-org">Nome da empresa, órgão ou prestador *</label><input id="sp-org" required minlength="2" /></div>
            <div class="field">
              <label for="sp-cat">Categoria *</label>
              <select id="sp-cat" required>
                <option value="empresa_privada">Empresa Privada</option>
                <option value="prestador_servicos">Prestador de Serviços</option>
                <option value="orgao_apoiador">Órgão / Entidade Apoiadora</option>
                <option value="instituicao_parceira">Instituição Parceira</option>
              </select>
            </div>
            <div class="field"><label for="sp-sector">Ramo de atuação / Especialidade *</label><input id="sp-sector" required placeholder="Ex.: Audiovisual, Contabilidade, Tecnologia, Saúde..." /></div>
            <div class="field">
              <label for="sp-support">Modalidade de apoio *</label>
              <select id="sp-support" required>
                <option value="patrocinio_financeiro">Patrocínio Financeiro</option>
                <option value="prestacao_servicos">Prestação de Serviços (apoio técnico/operacional)</option>
                <option value="apoio_institucional">Apoio Institucional / Divulgação</option>
              </select>
            </div>
            <div class="field"><label for="sp-city">Cidade *</label><input id="sp-city" required /></div>
            <div class="field"><label for="sp-uf">Estado (UF) *</label><select id="sp-uf" required><option value="">Selecione...</option>${BRAZIL_UFS.map((u) => `<option value="${u}">${u}</option>`).join('')}</select></div>
            <div class="field"><label for="sp-doc">CNPJ ou CPF (será mascarado publicamente)</label><input id="sp-doc" placeholder="Opcional" /></div>
            <div class="field"><label for="sp-site">Site ou perfil institucional (https://...)</label><input id="sp-site" type="url" placeholder="https://..." /></div>
            <div class="field" style="grid-column:1/-1;">
              <label for="sp-logo-file">Logotipo opcional (PNG, JPEG ou WEBP até 5 MB)</label>
              <input id="sp-logo-file" type="file" accept="image/png,image/jpeg,image/webp" />
              <input type="hidden" id="sp-logo-url" value="" />
              <small id="sp-logo-status" class="muted-text"></small>
            </div>
            <div class="field" style="grid-column:1/-1;"><label for="sp-desc">Como deseja apoiar ou qual serviço oferece? *</label><textarea id="sp-desc" required minlength="15"></textarea></div>
            <div class="field"><label for="sp-cname">Nome do responsável *</label><input id="sp-cname" required minlength="3" /></div>
            <div class="field"><label for="sp-cemail">E-mail de contato *</label><input id="sp-cemail" type="email" required /></div>
            <div class="field"><label for="sp-cphone">Telefone / WhatsApp *</label><input id="sp-cphone" required minlength="8" /></div>
            <div class="hp-trap" aria-hidden="true"><label>Site<input id="sp-trap" tabindex="-1" autocomplete="off" /></label></div>
            <div class="field" style="grid-column:1/-1;">
              <label class="checkbox-row">
                <input type="checkbox" id="sp-consent" required />
                <span>Concordo com a <a href="/privacidade" data-nav="/privacidade">Política de Privacidade (LGPD)</a> e com a política de independência institucional do Tributo em Vida.</span>
              </label>
            </div>
            <div style="grid-column:1/-1;"><button type="submit" class="btn btn-primary" id="sp-submit">ENVIAR PROPOSTA DE PATROCÍNIO / PARCERIA</button></div>
          </form>
          <div id="sp-feedback" style="margin-top:14px;"></div>
        </div>
      </div>
    </section>
  `;

  async function loadSponsors(cat = '') {
    const q = cat ? `?category=${encodeURIComponent(cat)}` : '';
    const res = await apiFetch(`/api/v1/public/sponsors${q}`);
    document.getElementById('sp-list-target').innerHTML = renderSponsorsGridHtml(res.items);
  }

  const tabs = document.querySelectorAll('#sp-filter-tabs .tab-btn');
  tabs.forEach((btn) => {
    btn.addEventListener('click', () => {
      tabs.forEach((t) => t.classList.toggle('active', t === btn));
      loadSponsors(btn.getAttribute('data-sp-cat') || '');
    });
  });

  document.getElementById('sp-logo-file').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    const st = document.getElementById('sp-logo-status');
    if (!file) return;
    st.textContent = 'Enviando logotipo...';
    const fd = new FormData();
    fd.append('file', file);
    try {
      const up = await apiFetch('/api/v1/uploads/photo?category=photos', { method: 'POST', body: fd });
      document.getElementById('sp-logo-url').value = up.url;
      st.textContent = 'Logotipo anexado com segurança.';
    } catch (err) {
      st.textContent = err.message;
    }
  });

  document.getElementById('sponsor-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = document.getElementById('sp-submit');
    const fb = document.getElementById('sp-feedback');
    btn.disabled = true;
    fb.innerHTML = '';
    try {
      const res = await apiFetch('/api/v1/sponsors/apply', {
        method: 'POST',
        body: JSON.stringify({
          organization_name: document.getElementById('sp-org').value,
          category: document.getElementById('sp-cat').value,
          sector: document.getElementById('sp-sector').value,
          support_type: document.getElementById('sp-support').value,
          city: document.getElementById('sp-city').value,
          state: document.getElementById('sp-uf').value,
          document_number: document.getElementById('sp-doc').value,
          website_url: document.getElementById('sp-site').value || null,
          logo_url: document.getElementById('sp-logo-url').value || null,
          description: document.getElementById('sp-desc').value,
          contact_name: document.getElementById('sp-cname').value,
          contact_email: document.getElementById('sp-cemail').value,
          contact_phone: document.getElementById('sp-cphone').value,
          lgpd_consent: document.getElementById('sp-consent').checked,
          website_trap: document.getElementById('sp-trap').value,
        }),
      });
      fb.innerHTML = `<div class="alert-box success">${esc(res.message)}</div>`;
      e.target.reset();
      document.getElementById('sp-logo-url').value = '';
      document.getElementById('sp-logo-status').textContent = '';
    } catch (err) {
      fb.innerHTML = `<div class="alert-box error">${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  });

  await loadSponsors();
}

initChrome();
renderRoute(window.location.pathname);
