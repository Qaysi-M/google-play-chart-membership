/* Local, buildless dataset explorer. No network calls or external dependencies. */
(() => {
  'use strict';
  const data = window.DATASET;
  if (!data) return;
  const $ = id => document.getElementById(id);
  const nf = new Intl.NumberFormat('en-US');
  const fmt = value => nf.format(Number(value) || 0);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const bytes = size => { const units = ['B','KB','MB','GB']; let i = 0; while (size >= 1024 && i < 3) { size /= 1024; i++; } return `${size.toFixed(i > 1 ? 2 : 0)} ${units[i]}`; };
  const compact = value => Number(value) >= 1000000 ? `${(Number(value)/1000000).toFixed(1)}M` : Number(value) >= 10000 ? `${(Number(value)/1000).toFixed(1)}k` : fmt(value);
  const categories = new Map(data.categories.map((c, i) => [c.id, {...c, hue: [153,79,194,30,260,168,110,212][i % 8]}]));
  const appsById = new Map(data.apps.map(a => [a.id, a]));
  const state = {query:'', category:'', chart:'', sort:'retained', trimmed:false, page:0};
  const pageSize = 25;
  let filtered = [], currentApp = null, dialogTrigger = null;
  const recordLoads = new Map();
  const base = data.meta.download_base;
  const meta = data.meta;
  const safeUrl = value => { try { const u = new URL(value); return ['https:','http:'].includes(u.protocol) ? u.href : ''; } catch { return ''; } };

  function chartBadge(app) {
    if (app.chart === 'charted') return `<span class="badge charted">#${esc(app.rank)} charted</span>`;
    if (app.chart === 'unknown') return '<span class="badge unknown" title="The chart snapshot is shorter than 200; membership is unknown">Unknown</span>';
    return '<span class="badge outside">Outside top 200</span>';
  }
  function renderOverview() {
    $('metric-apps').textContent = fmt(meta.apps);
    $('metric-reviews').textContent = fmt(meta.retained_reviews);
    $('metric-archived').textContent = fmt(meta.archived_reviews);
    $('source-count').textContent = fmt(meta.collected_reviews);
    const kept = 100 * meta.retained_reviews / meta.collected_reviews;
    $('retained-bar').style.width = `${kept}%`;
    $('archived-bar').style.width = `${100-kept}%`;
    $('retained-share').textContent = `${kept.toFixed(1)}%`;
    $('archived-share').textContent = `${(100-kept).toFixed(1)}%`;
    $('split-bar').setAttribute('aria-label', `${fmt(meta.retained_reviews)} reviews retained and ${fmt(meta.archived_reviews)} reviews archived`);
    const maximum = Math.max(...data.distribution.map(d => d.apps), 1);
    $('distribution-chart').innerHTML = data.distribution.map(d => `<div class="hist-column" title="${esc(d.label)} reviews: ${fmt(d.apps)} apps"><span class="hist-count">${fmt(d.apps)}</span><div class="hist-bar" style="height:${Math.max(2,d.apps/maximum*72)}px"></div><span class="hist-label">${esc(d.label)}</span></div>`).join('');
    $('release-date').textContent = new Date(meta.created_at).toLocaleDateString('en-US',{month:'long',year:'numeric'});
    $('footer-stamp').textContent = `Verified ${new Date(meta.verified_at).toLocaleString('en-US',{dateStyle:'medium',timeStyle:'short'})}`;
    for (const [id, file] of [['apps-download','apps.csv'],['reviews-download','reviews.jsonl'],['archive-download','archive/excess_reviews.jsonl.gz'],['readme-link','README.txt'],['manifest-link','manifest.json'],['validation-link','validation.json']]) $(id).href = base + file;
    $('apps-file-meta').textContent = `${fmt(meta.apps)} rows · ${meta.app_fields} fields · ${bytes(meta.files['apps.csv'].bytes)}`;
    $('reviews-file-meta').textContent = `${fmt(meta.retained_reviews)} records · ${bytes(meta.files['reviews.jsonl'].bytes)}`;
    $('archive-description').textContent = `${fmt(meta.archived_reviews)} excess reviews · ${bytes(meta.files['archive/excess_reviews.jsonl.gz'].bytes)} compressed · original record structure`;
  }

  function renderCategories() {
    const query = $('category-search').value.trim().toLocaleLowerCase();
    const rows = [...categories.values()].filter(c => c.name.toLocaleLowerCase().includes(query));
    $('category-rows').innerHTML = rows.map(c => `<tr><td><button class="category-button" data-category="${esc(c.id)}"><span class="category-tile" style="--hue:${c.hue}" aria-hidden="true">${esc(c.name.split(/\s+/).map(w=>w[0]).slice(0,2).join(''))}</span>${esc(c.name)}</button></td><td class="numeric">${fmt(c.apps)}</td><td class="numeric retention-cell">${fmt(c.retained)}<div class="retention-mini" title="${(100*c.retained/Math.max(c.collected,1)).toFixed(1)}% of collected reviews retained"><span style="width:${100*c.retained/Math.max(c.collected,1)}%"></span></div></td><td class="numeric archived-value">${fmt(c.archived)}</td><td class="numeric">${c.chart_entries}<span class="chart-note">${c.chart_entries < 200 ? 'as returned' : 'entries'}</span></td><td><a class="row-arrow" href="#apps" data-category="${esc(c.id)}" aria-label="Explore ${esc(c.name)} apps">↗</a></td></tr>`).join('');
    if (!rows.length) $('category-rows').innerHTML = '<tr><td colspan="6" class="muted">No matching categories.</td></tr>';
    $('category-count').textContent = `${rows.length} of 32 categories`;
  }

  function applyFilters() {
    const query = state.query.trim().toLocaleLowerCase();
    filtered = data.apps.filter(app => (!state.category || app.category === state.category) && (!state.chart || app.chart === state.chart) && (!state.trimmed || app.archived > 0) && (!query || `${app.title} ${app.developer} ${app.id}`.toLocaleLowerCase().includes(query)));
    filtered.sort((a,b) => {
      if (state.sort === 'title') return a.title.localeCompare(b.title) || a.id.localeCompare(b.id);
      const key = state.sort === 'score' ? 'score' : state.sort === 'collected' ? 'collected' : 'retained';
      const av = a[key] == null ? -Infinity : Number(a[key]);
      const bv = b[key] == null ? -Infinity : Number(b[key]);
      return bv-av || a.title.localeCompare(b.title) || a.id.localeCompare(b.id);
    });
    state.page = Math.min(state.page, Math.max(0, Math.ceil(filtered.length/pageSize)-1));
    renderApps();
  }

  function renderApps() {
    const from = state.page*pageSize, visible = filtered.slice(from,from+pageSize);
    $('app-rows').innerHTML = visible.map(app => `<tr><td><button class="app-name-button" data-app="${esc(app.id)}" dir="auto">${esc(app.title || app.id)}</button><span class="app-developer" dir="auto">${esc(app.developer || 'Developer not provided')}</span></td><td><span class="category-inline">${esc(categories.get(app.category).name)}</span></td><td class="rating">${app.score == null ? '<span class="muted">—</span>' : `<span class="rating-star" aria-hidden="true">★</span>${Number(app.score).toFixed(2)}`}</td><td>${chartBadge(app)}</td><td class="retained-value">${fmt(app.retained)}</td><td class="archived-value">${app.archived ? fmt(app.archived) : '—'}</td></tr>`).join('');
    $('empty-state').hidden = filtered.length > 0;
    $('app-result-count').textContent = `${fmt(filtered.length)} ${filtered.length === 1 ? 'app' : 'apps'}${state.category ? ` in ${categories.get(state.category).name}` : ' across the collection'}`;
    $('page-label').textContent = filtered.length ? `Showing ${fmt(from+1)}–${fmt(Math.min(from+pageSize,filtered.length))} of ${fmt(filtered.length)}` : '0 matching apps';
    $('page-number').textContent = `Page ${state.page+1} of ${Math.max(1,Math.ceil(filtered.length/pageSize))}`;
    $('previous-page').disabled = state.page === 0;
    $('next-page').disabled = from+pageSize >= filtered.length;
  }

  function resetFilters() {
    Object.assign(state,{query:'',category:'',chart:'',sort:'retained',trimmed:false,page:0});
    $('app-search').value = ''; $('category-filter').value = ''; $('chart-filter').value = ''; $('sort-filter').value = 'retained'; $('trimmed-only').checked = false;
    applyFilters();
  }

  function loadRecords(category) {
    if (window.APP_RECORDS?.[category]) return Promise.resolve(window.APP_RECORDS[category]);
    if (recordLoads.has(category)) return recordLoads.get(category);
    const promise = new Promise((resolve,reject) => {
      const script = document.createElement('script');
      script.src = `records/${category}.js`;
      script.onload = () => window.APP_RECORDS?.[category] ? resolve(window.APP_RECORDS[category]) : reject(new Error('Record file is empty'));
      script.onerror = () => { recordLoads.delete(category); reject(new Error('Record file could not be loaded')); };
      document.head.append(script);
    });
    recordLoads.set(category,promise);
    return promise;
  }

  function downloadRecord(record) {
    const blob = new Blob([JSON.stringify(record,null,2)],{type:'application/json;charset=utf-8'});
    const href = URL.createObjectURL(blob), link = document.createElement('a');
    link.href = href; link.download = `${record.app_id}.json`; link.click();
    setTimeout(()=>URL.revokeObjectURL(href),1000);
  }

  async function openApp(id, trigger) {
    const app = appsById.get(id);
    if (!app) return;
    currentApp = id; dialogTrigger = trigger;
    const url = safeUrl(app.url);
    $('dialog-body').innerHTML = `<div class="dialog-title-row"><div><h2 id="dialog-title" dir="auto">${esc(app.title || app.id)}</h2><p class="dialog-developer" dir="auto">${esc(app.developer)}</p><span class="dialog-id">${esc(app.id)}</span></div></div><div class="dialog-badges"><span class="badge outside">${esc(categories.get(app.category).name)}</span>${chartBadge(app)}</div><div class="dialog-stats"><div class="dialog-stat"><strong>${fmt(app.retained)}</strong><span>Reviews in this version</span></div><div class="dialog-stat"><strong>${fmt(app.archived)}</strong><span>Reviews archived</span></div><div class="dialog-stat"><strong>${app.score == null ? '—' : Number(app.score).toFixed(2)}</strong><span>Store-reported rating</span></div><div class="dialog-stat"><strong>${esc(app.installs || '—')}</strong><span>Store install range</span></div></div>${app.summary ? `<p class="dialog-summary" dir="auto">${esc(app.summary)}</p>` : ''}<div class="record-actions">${url ? `<a class="button quiet" href="${esc(url)}" target="_blank" rel="noopener noreferrer">View Google Play listing ↗</a>` : ''}<button class="button quiet" id="save-app-record" type="button" disabled>Download this app record ↓</button></div><div class="dialog-detail-heading"><h3>Complete collected record</h3><span class="detail-status">${meta.app_fields} fields · source values preserved</span></div><div id="feature-record" class="detail-status">Loading the app’s full record…</div>`;
    if (!$('app-dialog').open) $('app-dialog').showModal();
    $('app-dialog').scrollTop = 0;
    try {
      const records = await loadRecords(app.category);
      if (currentApp !== id) return;
      const record = records[id];
      if (!record) throw new Error('App record is missing');
      $('feature-record').className = 'feature-list';
      $('feature-record').innerHTML = Object.entries(record).map(([key,value]) => `<div class="feature-row"><span class="feature-key">${esc(key)}</span><span class="feature-value${value === '' || value == null ? ' empty' : ''}" dir="auto">${value === '' || value == null ? 'Not provided' : esc(typeof value === 'object' ? JSON.stringify(value,null,2) : value)}</span></div>`).join('');
      $('save-app-record').disabled = false;
      $('save-app-record').onclick = () => downloadRecord(record);
    } catch {
      if (currentApp === id) $('feature-record').textContent = 'The record file could not be opened. All fields remain available in apps.csv in the download section.';
    }
  }

  function closeDialog() { $('app-dialog').close(); currentApp = null; dialogTrigger?.focus(); }
  renderOverview(); renderCategories();
  $('category-filter').innerHTML += [...categories.values()].map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('');
  $('category-search').addEventListener('input',renderCategories);
  $('category-rows').addEventListener('click', event => { const button = event.target.closest('[data-category]'); if (!button) return; event.preventDefault(); state.category = button.dataset.category; state.page = 0; $('category-filter').value = state.category; applyFilters(); $('apps').scrollIntoView({behavior:'smooth'}); });
  let searchTimer;
  $('app-search').addEventListener('input',()=>{ clearTimeout(searchTimer); searchTimer=setTimeout(()=>{state.query=$('app-search').value;state.page=0;applyFilters();},100); });
  for (const [id,key] of [['category-filter','category'],['chart-filter','chart'],['sort-filter','sort']]) $(id).addEventListener('change',()=>{state[key]=$(id).value;state.page=0;applyFilters();});
  $('trimmed-only').addEventListener('change',()=>{state.trimmed=$('trimmed-only').checked;state.page=0;applyFilters();});
  $('clear-filters').addEventListener('click',resetFilters); $('empty-reset').addEventListener('click',resetFilters);
  $('previous-page').addEventListener('click',()=>{state.page--;renderApps();}); $('next-page').addEventListener('click',()=>{state.page++;renderApps();});
  $('app-rows').addEventListener('click',event=>{const button=event.target.closest('[data-app]');if(button)openApp(button.dataset.app,button);});
  $('close-dialog').addEventListener('click',closeDialog);
  $('app-dialog').addEventListener('click',event=>{if(event.target===$('app-dialog')){const r=$('app-dialog').getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeDialog();}});
  $('app-dialog').addEventListener('cancel',()=>{currentApp=null;});
  document.querySelectorAll('.nav-link').forEach(link=>link.addEventListener('click',()=>{document.querySelectorAll('.nav-link').forEach(l=>l.classList.toggle('active',l===link));}));
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(entries=>{for(const entry of entries){if(entry.isIntersecting)document.querySelectorAll('.nav-link').forEach(link=>link.classList.toggle('active',link.getAttribute('href')===`#${entry.target.id}`));}},{rootMargin:'-5% 0px -65% 0px',threshold:0});
    document.querySelectorAll('.section-anchor').forEach(section=>observer.observe(section));
  }
  applyFilters();
})();
