// The server and SQL Server hold all records; this file only renders API responses.
const adminModal = document.querySelector('#admin-modal');
const notice = document.querySelector('#db-notice');
const toast = document.querySelector('#toast');
let csrfToken = '';
let isAdmin = false;
let tournamentCache = [];
let toastTimer;
const ui = {
  playerRows: document.querySelector('#player-rows'),
  matchRows: document.querySelector('#match-rows'),
  paymentRows: document.querySelector('#payment-rows'),
  standingsRows: document.querySelector('#standings-rows'),
  tournamentGrid: document.querySelector('#tournament-grid'),
  sponsorTrack: document.querySelector('#sponsor-track'),
  galleryGrid: document.querySelector('#gallery-grid'),
};

async function api(path, options = {}, adminMutation = false) {
  const headers = new Headers(options.headers || {});
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  if (adminMutation && csrfToken) headers.set('X-CSRF-Token', csrfToken);
  const response = await fetch(path, { ...options, headers });
  const isJson = response.headers.get('content-type')?.includes('application/json');
  const payload = isJson ? await response.json() : null;
  if (!response.ok) throw new Error(payload?.error || `Error ${response.status}`);
  return payload;
}

function announce(message) {
  toast.textContent = message;
  toast.classList.add('visible');
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove('visible'), 3200);
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[character]);
}

function showError(form, message) {
  const target = form.querySelector('.form-message');
  if (target) target.textContent = message;
}

function updatePaymentFormMode() {
  const form = document.querySelector('#payment-form');
  const addingInstallment = Boolean(form.elements.cargo_id.value);
  ['participacion_id', 'concepto', 'monto'].forEach((name) => {
    form.elements[name].disabled = addingInstallment;
    form.elements[name].required = !addingInstallment;
  });
}

function openModal(id) {
  const dialog = document.getElementById(id);
  if (!dialog) return;
  const form = dialog.querySelector('form');
  form?.reset();
  if (id === 'payment-modal') updatePaymentFormMode();
  showError(form, '');
  dialog.showModal();
}

function closeModal(id) {
  document.getElementById(id)?.close();
}

function setAdminMode(authenticated) {
  isAdmin = authenticated;
  document.querySelectorAll('.admin-only, .admin-nav').forEach((element) => { element.hidden = !authenticated; });
  document.querySelector('#admin-login-top').hidden = authenticated;
  document.querySelector('#admin-logout').hidden = !authenticated;
  document.querySelector('#admin-login-open').hidden = authenticated;
  document.querySelector('#admin-name').textContent = authenticated ? 'Administrador' : 'Vista pública';
  document.querySelector('#admin-role').textContent = authenticated ? 'Sesión activa' : 'Consulta del torneo';
  document.querySelector('#admin-avatar').textContent = authenticated ? 'AD' : 'PO';
  if (authenticated) loadAdminData();
}

function setActivePage(page) {
  const target = document.querySelector(`#page-${page}`);
  if (!target) return;
  document.querySelectorAll('.page-view').forEach((section) => { section.hidden = section !== target; });
  document.querySelectorAll('.nav-item[data-page]').forEach((button) => {
    button.classList.toggle('active', button.dataset.page === page);
  });
  document.querySelector('#crumb-current').textContent = target.dataset.title || 'Resumen';
  document.querySelector('#sidebar').classList.remove('open');
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function renderPlayers(players) {
  if (!players.length) {
    ui.playerRows.innerHTML = '<tr><td colspan="7"><div class="empty-table">Aún no hay jugadores inscritos.</div></td></tr>';
    return;
  }
  ui.playerRows.innerHTML = players.map((player) => `
    <tr><td><strong>${escapeHtml(player.nombre)}</strong><small class="table-subtext">${escapeHtml(player.cedula)} · Inscripción #${escapeHtml(player.participacion_id)}</small></td>
    <td>${escapeHtml(player.liga_club || 'Sin liga / club')}</td><td><span class="player-category">${escapeHtml(player.categoria)}</span></td>
    <td>${escapeHtml(player.torneo)}</td><td>${escapeHtml(player.talla || '—')}</td><td><span class="status-tag">${escapeHtml(player.estado)}</span></td>
    <td><button class="table-action" data-participation="${escapeHtml(player.participacion_id)}">Cancelar</button></td></tr>`).join('');
}

function renderTournaments(tournaments) {
  tournamentCache = tournaments;
  if (!tournaments.length) {
    ui.tournamentGrid.innerHTML = '<div class="empty-state"><strong>No hay torneos publicados</strong><p>Los eventos aparecerán aquí cuando se registren.</p></div>';
  } else {
    ui.tournamentGrid.innerHTML = tournaments.map((tournament) => `
      <article class="tournament-card panel"><div class="tournament-card-top"><span class="tournament-year">${escapeHtml(tournament.anio)}</span><span class="status-tag">${escapeHtml(tournament.estado)}</span></div>
      <h3>${escapeHtml(tournament.nombre)}</h3><p>${formatDate(tournament.fecha_inicio)}${tournament.fecha_fin ? ` — ${formatDate(tournament.fecha_fin)}` : ''}</p>
      <button class="text-button" data-page="partidos">Ver calendario <span>→</span></button>
      ${isAdmin ? `<label class="tournament-status-control">Estado del torneo<select data-tournament-state="${escapeHtml(tournament.id)}"><option${tournament.estado === 'Planificado' ? ' selected' : ''}>Planificado</option><option${tournament.estado === 'Activo' ? ' selected' : ''}>Activo</option><option${tournament.estado === 'Finalizado' ? ' selected' : ''}>Finalizado</option></select></label>` : ''}</article>`).join('');
  }
  document.querySelectorAll('[data-tournament-select]').forEach((select) => {
    const emptyOption = select.required ? 'Selecciona torneo' : 'Sin torneo asociado';
    select.innerHTML = `<option value="">${emptyOption}</option>` + tournaments.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.nombre)} · ${escapeHtml(item.anio)}</option>`).join('');
  });
  const years = [...new Set(tournaments.map((item) => item.anio))].sort((a, b) => b - a);
  document.querySelector('#match-tournament-filter').innerHTML = '<option value="">Todos</option>' + tournaments.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.nombre)}</option>`).join('');
  document.querySelector('#match-year-filter').innerHTML = '<option value="">Todos</option>' + years.map((year) => `<option>${escapeHtml(year)}</option>`).join('');
}

function formatDate(value) {
  if (!value) return 'Fecha por definir';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('es-DO', { dateStyle: 'medium' }).format(date);
}

function renderMatches(matches) {
  if (!matches.length) {
    ui.matchRows.innerHTML = '<tr><td colspan="7"><div class="empty-table">No hay partidos para los filtros seleccionados.</div></td></tr>';
    document.querySelector('#home-match-list').innerHTML = '<div class="empty-state"><span class="empty-icon">P</span><strong>El calendario se actualizará aquí</strong><p>Aún no hay partidos publicados.</p></div>';
    return;
  }
  ui.matchRows.innerHTML = matches.map((match) => `
    <tr data-winner="${escapeHtml(match.ganador || '')}"><td>${escapeHtml(formatDate(match.fecha_hora))}<small class="table-subtext">${escapeHtml((match.fecha_hora || '').slice(11, 16))}</small></td>
    <td>${escapeHtml(match.genero)} · ${escapeHtml(match.division)}<small class="table-subtext">${escapeHtml(match.ronda || 'Fase de grupos')}</small></td>
    <td><strong>${escapeHtml(match.equipo_local)}</strong><span class="vs"> vs. </span><strong>${escapeHtml(match.equipo_visitante)}</strong></td>
    <td>${escapeHtml(match.cancha)}</td><td>${escapeHtml(match.marcador_local || '—')} ${match.marcador_visitante ? `– ${escapeHtml(match.marcador_visitante)}` : ''}</td>
    <td><span class="status-tag">${escapeHtml(match.estado)}</span></td><td>${isAdmin ? `<button class="table-action" data-result="${escapeHtml(match.id)}" aria-label="Actualizar resultado">Editar</button>` : ''}</td></tr>`).join('');
  document.querySelector('#home-match-list').innerHTML = matches.slice(0, 4).map((match) => `
    <article class="match-row"><time class="match-date">${escapeHtml(formatDate(match.fecha_hora))}</time>
    <div class="match-details"><strong>${escapeHtml(match.equipo_local)} <span>vs.</span> ${escapeHtml(match.equipo_visitante)}</strong>
    <small>${escapeHtml(match.genero)} · ${escapeHtml(match.division)} · ${escapeHtml(match.cancha)}</small></div><span class="match-status">${escapeHtml(match.estado)}</span></article>`).join('');
}

function renderStandings(standings) {
  if (!standings.length) {
    ui.standingsRows.innerHTML = '<tr><td colspan="3"><div class="empty-table">Aún no hay resultados finalizados.</div></td></tr>';
    return;
  }
  ui.standingsRows.innerHTML = standings.map((item) => `
    <tr><td><span class="player-category">${escapeHtml(item.genero)} · ${escapeHtml(item.division)}</span></td>
    <td><strong>${escapeHtml(item.equipo)}</strong></td><td>${escapeHtml(item.victorias)}</td></tr>`).join('');
}

function renderPayments(payments) {
  const pending = payments.filter((item) => item.estado === 'Pendiente');
  const approved = payments.filter((item) => item.estado === 'Validado');
  document.querySelector('#pending-payments').textContent = pending.length;
  document.querySelector('#approved-payments').textContent = approved.length;
  document.querySelector('#paid-total').textContent = new Intl.NumberFormat('es-DO', { style: 'currency', currency: 'DOP', maximumFractionDigits: 0 }).format(approved.reduce((sum, item) => sum + Number(item.monto_pagado), 0));
  if (!payments.length) {
    ui.paymentRows.innerHTML = '<tr><td colspan="10"><div class="empty-table">No hay cargos ni pagos registrados.</div></td></tr>';
    return;
  }
  ui.paymentRows.innerHTML = payments.map((payment) => `
    <tr><td>${escapeHtml(payment.jugador)}</td><td>${escapeHtml(payment.torneo)}</td>
    <td>${escapeHtml(payment.concepto)}<small class="table-subtext">Cargo #${escapeHtml(payment.cargo_id)}</small></td>
    <td>${money(payment.monto_cargo)}</td><td>${money(payment.monto_pagado)}</td>
    <td>${money(payment.monto_confirmado)}</td><td>${money(Math.max(Number(payment.monto_cargo) - Number(payment.monto_confirmado), 0))}</td>
    <td>${escapeHtml(formatDate(payment.fecha))}</td>
    <td><span class="status-tag">${escapeHtml(payment.estado_cargo)}</span><small class="table-subtext">Pago: ${escapeHtml(payment.estado || 'Sin pago')}</small></td>
    <td>${payment.estado === 'Pendiente' ? `<button class="table-action" data-payment="${escapeHtml(payment.id)}">Validar</button>` : ''}</td></tr>`).join('');
}

function money(value) {
  return new Intl.NumberFormat('es-DO', { style: 'currency', currency: 'DOP', maximumFractionDigits: 2 }).format(Number(value || 0));
}

function renderSponsors(sponsors) {
  if (!sponsors.length) {
    ui.sponsorTrack.innerHTML = '<div class="empty-state sponsor-empty"><strong>Pronto anunciaremos a nuestros patrocinadores</strong></div>';
    document.querySelector('#sponsor-dots').replaceChildren();
    return;
  }
  ui.sponsorTrack.innerHTML = sponsors.map((sponsor) => `
    <article class="sponsor-card"><img src="${escapeHtml(sponsor.logo)}" alt="Logotipo de ${escapeHtml(sponsor.nombre)}" loading="lazy">
    ${isAdmin ? `<button class="media-remove" data-sponsor="${escapeHtml(sponsor.id)}" aria-label="Retirar patrocinador ${escapeHtml(sponsor.nombre)}" title="Retirar patrocinador">×</button>` : ''}</article>`).join('');
  const cardsPerPage = window.matchMedia('(max-width: 900px)').matches ? 2 : 3;
  const pages = Math.ceil(sponsors.length / cardsPerPage);
  document.querySelector('#sponsor-dots').innerHTML = Array.from({ length: pages }, (_, index) => `<button class="carousel-dot${index === 0 ? ' active' : ''}" data-sponsor-page="${index}" aria-label="Ver grupo ${index + 1} de patrocinadores"></button>`).join('');
}

function renderGallery(photos) {
  if (!photos.length) {
    ui.galleryGrid.innerHTML = '<div class="empty-state gallery-empty"><span class="empty-icon">G</span><strong>Las fotos del torneo aparecerán aquí</strong><p>El equipo administrador podrá publicar las imágenes de cada jornada.</p></div>';
    return;
  }
  ui.galleryGrid.innerHTML = photos.map((photo) => `
    <figure class="gallery-card"><img src="${escapeHtml(photo.imagen)}" alt="${escapeHtml(photo.titulo)}" loading="lazy"><figcaption><span><strong>${escapeHtml(photo.titulo)}</strong><small>${escapeHtml(photo.album || photo.torneo || formatDate(photo.fecha))}</small></span>
    ${isAdmin ? `<button class="media-remove" data-photo="${escapeHtml(photo.id)}" aria-label="Retirar fotografía ${escapeHtml(photo.titulo)}" title="Retirar fotografía">×</button>` : ''}</figcaption></figure>`).join('');
}

async function loadPublicData() {
  const results = await Promise.allSettled([
    api('/api/dashboard'), api('/api/tournaments'), api('/api/matches'), api('/api/standings'), api('/api/sponsors'), api('/api/gallery'),
  ]);
  const [dashboard, tournaments, matches, standings, sponsors, photos] = results;
  if (dashboard.status === 'fulfilled') {
    document.querySelector('#stat-players').textContent = dashboard.value.players;
    document.querySelector('#stat-tournaments').textContent = dashboard.value.tournaments;
    document.querySelector('#stat-matches').textContent = dashboard.value.matches;
  }
  if (tournaments.status === 'fulfilled') { renderTournaments(tournaments.value.tournaments); }
  if (matches.status === 'fulfilled') { renderMatches(matches.value.matches); }
  if (standings.status === 'fulfilled') { renderStandings(standings.value.standings); }
  if (sponsors.status === 'fulfilled') { renderSponsors(sponsors.value.sponsors); }
  if (photos.status === 'fulfilled') { renderGallery(photos.value.photos); }
  notice.hidden = results.every((result) => result.status === 'fulfilled');
}

async function loadAdminData() {
  const results = await Promise.allSettled([api('/api/players'), api('/api/payments')]);
  if (results[0].status === 'fulfilled') renderPlayers(results[0].value.players);
  if (results[1].status === 'fulfilled') renderPayments(results[1].value.payments);
  await loadPublicData();
}

async function refreshMatches() {
  const params = new URLSearchParams();
  const filters = { tournament: '#match-tournament-filter', year: '#match-year-filter', gender: '#match-gender-filter', division: '#match-division-filter', status: '#match-state-filter', date: '#match-date-filter' };
  Object.entries(filters).forEach(([key, selector]) => {
    const value = document.querySelector(selector).value;
    if (value) params.set(key, value);
  });
  try { renderMatches((await api(`/api/matches?${params}`)).matches); } catch { /* Keep the database connection notice visible. */ }
}

async function runSubmit(form, path, { multipart = false, admin = false, after = loadPublicData } = {}) {
  const button = form.querySelector('[type="submit"]');
  button.disabled = true;
  showError(form, '');
  try {
    const body = multipart ? new FormData(form) : Object.fromEntries(new FormData(form).entries());
    await api(path, { method: 'POST', body: multipart ? body : JSON.stringify(body) }, admin);
    form.closest('dialog').close();
    announce('Información guardada correctamente.');
    await after();
  } catch (error) {
    showError(form, error.message);
  } finally {
    button.disabled = false;
  }
}

function setResultForm(matchId) {
  const match = document.querySelector(`#match-rows [data-result="${CSS.escape(matchId)}"]`)?.closest('tr');
  const form = document.querySelector('#result-form');
  form.reset();
  form.elements.match_id.value = matchId;
  if (match) {
    const cells = match.querySelectorAll('td');
    const score = cells[4].textContent.trim().split('–').map((part) => part.trim());
    form.elements.marcador_local.value = score[0] === '—' ? '' : score[0];
    form.elements.marcador_visitante.value = score[1] || '';
    form.elements.estado.value = cells[5].textContent.trim();
    form.elements.ganador.value = match.dataset.winner || '';
  }
  openModal('result-modal');
  form.elements.match_id.value = matchId;
}

// Navigation swaps module views; the sponsor and photo anchors stay on the public home page.
document.querySelectorAll('.nav-item[data-page]').forEach((button) => {
  button.addEventListener('click', () => setActivePage(button.dataset.page));
});
document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-page]:not(.nav-item)');
  if (!button) return;
  event.preventDefault();
  setActivePage(button.dataset.page);
});
document.querySelectorAll('[data-anchor]').forEach((link) => link.addEventListener('click', (event) => {
  event.preventDefault();
  setActivePage('inicio');
  document.querySelector(`#${link.dataset.anchor}`).scrollIntoView({ behavior: 'smooth' });
  document.querySelector('#sidebar').classList.remove('open');
}));
document.querySelector('#menu-toggle').addEventListener('click', () => document.querySelector('#sidebar').classList.toggle('open'));
document.querySelector('#admin-login-top').addEventListener('click', () => openModal('admin-modal'));
document.querySelector('#admin-login-open').addEventListener('click', () => openModal('admin-modal'));
document.querySelectorAll('[data-open]').forEach((button) => button.addEventListener('click', () => openModal(button.dataset.open)));
document.querySelectorAll('[data-close]').forEach((button) => button.addEventListener('click', () => closeModal(button.dataset.close)));
document.querySelectorAll('.modal').forEach((dialog) => dialog.addEventListener('click', (event) => {
  if (event.target === dialog) dialog.close();
}));
document.querySelector('#admin-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form).entries());
  try {
    const result = await api('/api/admin/login', { method: 'POST', body: JSON.stringify(data) });
    csrfToken = result.csrf_token;
    setAdminMode(true);
    form.reset();
    adminModal.close();
    announce('Sesión de administración iniciada.');
  } catch (error) { showError(form, error.message); }
});
document.querySelector('#admin-logout').addEventListener('click', async () => {
  try { await api('/api/admin/logout', { method: 'POST' }, true); } catch { /* Local UI still clears when the session has expired. */ }
  csrfToken = '';
  setAdminMode(false);
  await loadPublicData();
});
document.querySelector('#player-form').addEventListener('submit', (event) => {
  event.preventDefault();
  runSubmit(event.currentTarget, '/api/players', { after: isAdmin ? loadAdminData : loadPublicData });
});
document.querySelector('#tournament-form').addEventListener('submit', (event) => {
  event.preventDefault();
  runSubmit(event.currentTarget, '/api/tournaments', { admin: true });
});
document.querySelector('#match-form').addEventListener('submit', (event) => {
  event.preventDefault();
  runSubmit(event.currentTarget, '/api/matches', { admin: true, after: loadPublicData });
});
document.querySelector('#result-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form).entries());
  try {
    await api(`/api/matches/${data.match_id}`, { method: 'PATCH', body: JSON.stringify(data) }, true);
    form.closest('dialog').close();
    announce('Resultado publicado.');
    await refreshMatches();
  } catch (error) { showError(form, error.message); }
});
document.querySelector('#existing-cargo-id').addEventListener('input', updatePaymentFormMode);
document.querySelector('#payment-form').addEventListener('submit', (event) => {
  event.preventDefault();
  runSubmit(event.currentTarget, '/api/payments', { admin: true, after: loadAdminData });
});
document.querySelector('#sponsor-form').addEventListener('submit', (event) => {
  event.preventDefault();
  runSubmit(event.currentTarget, '/api/sponsors', { multipart: true, admin: true });
});
document.querySelector('#photo-form').addEventListener('submit', (event) => {
  event.preventDefault();
  runSubmit(event.currentTarget, '/api/gallery', { multipart: true, admin: true });
});
document.querySelectorAll('#match-tournament-filter, #match-year-filter, #match-gender-filter, #match-division-filter, #match-state-filter, #match-date-filter').forEach((select) => select.addEventListener('change', refreshMatches));
document.querySelector('#player-search').addEventListener('input', (event) => {
  const query = event.target.value.trim().toLocaleLowerCase('es');
  document.querySelectorAll('#player-rows tr').forEach((row) => { row.hidden = !row.textContent.toLocaleLowerCase('es').includes(query); });
});
document.querySelector('#tournament-grid').addEventListener('change', async (event) => {
  const select = event.target.closest('[data-tournament-state]');
  if (!select) return;
  try {
    await api(`/api/tournaments/${select.dataset.tournamentState}`, { method: 'PATCH', body: JSON.stringify({ estado: select.value }) }, true);
    await loadPublicData();
    announce('Estado del torneo actualizado.');
  } catch (error) { announce(error.message); }
});
document.querySelector('#player-rows').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-participation]');
  if (!button || !window.confirm('¿Cancelar esta participación? El historial se conservará.')) return;
  try {
    await api(`/api/participations/${button.dataset.participation}`, { method: 'PATCH', body: JSON.stringify({ estado: 'Cancelada' }) }, true);
    await loadAdminData();
    announce('Participación cancelada; el historial se conservó.');
  } catch (error) { announce(error.message); }
});
document.querySelector('#match-rows').addEventListener('click', (event) => {
  const button = event.target.closest('[data-result]');
  if (button) setResultForm(button.dataset.result);
});
document.querySelector('#payment-rows').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-payment]');
  if (!button) return;
  try {
    await api(`/api/payments/${button.dataset.payment}`, { method: 'PATCH', body: JSON.stringify({ estado: 'Validado' }) }, true);
    await loadAdminData();
    announce('Pago validado.');
  } catch (error) { announce(error.message); }
});
document.querySelector('#sponsor-track').addEventListener('click', (event) => {
  const button = event.target.closest('[data-sponsor]');
  if (button) removeAdminItem(`/api/sponsors/${button.dataset.sponsor}`, '¿Retirar este logotipo del carrusel?');
});
document.querySelector('#gallery-grid').addEventListener('click', (event) => {
  const button = event.target.closest('[data-photo]');
  if (button) removeAdminItem(`/api/gallery/${button.dataset.photo}`, '¿Retirar esta fotografía de la galería?');
});
document.querySelector('#sponsor-prev').addEventListener('click', () => document.querySelector('#sponsor-carousel').scrollBy({ left: -300, behavior: 'smooth' }));
document.querySelector('#sponsor-next').addEventListener('click', () => document.querySelector('#sponsor-carousel').scrollBy({ left: 300, behavior: 'smooth' }));
document.querySelector('#sponsor-dots').addEventListener('click', (event) => {
  const dot = event.target.closest('[data-sponsor-page]');
  if (!dot) return;
  const carousel = document.querySelector('#sponsor-carousel');
  carousel.scrollTo({ left: Number(dot.dataset.sponsorPage) * carousel.clientWidth, behavior: 'smooth' });
});
document.querySelector('#sponsor-carousel').addEventListener('scroll', (event) => {
  const carousel = event.currentTarget;
  const page = Math.round(carousel.scrollLeft / carousel.clientWidth);
  document.querySelectorAll('.carousel-dot').forEach((dot, index) => dot.classList.toggle('active', index === page));
});

async function removeAdminItem(path, confirmation) {
  if (!window.confirm(confirmation)) return;
  try {
    await api(path, { method: 'DELETE' }, true);
    await loadPublicData();
    announce('Contenido retirado de la página pública.');
  } catch (error) { announce(error.message); }
}

async function initialize() {
  await loadPublicData();
  try {
    const state = await api('/api/admin/session');
    if (state.authenticated) {
      csrfToken = state.csrf_token;
      setAdminMode(true);
    }
  } catch { /* Public pages remain available when administration is not configured. */ }
}

initialize();
