// ── State ────────────────────────────────────────────────
const state = {
  resumeFile: null,
  resumeJson: null,
  pendingFlags: new Set(),   // bullet element IDs still needing resolution
  sectionMeta: {},           // id -> {kind, label, sub, dates}
  jdKeywords: [],            // keywords extracted by stage 2
  baseMatchPct: 0,           // original CV match %
  postTailoringPct: 0,       // projected % after AI tailoring
  resumeRawText: '',         // raw resume text for addable skill detection
  rescoreTimer: null,        // debounce handle for live re-score
  pendingSkills: [],         // skills clicked before the grid rendered
};

// ── DOM refs ─────────────────────────────────────────────
const $  = id => document.getElementById(id);
const inputSection      = $('input-section');
const processingSection = $('processing-section');
const resultsSection    = $('results-section');
const resultsBody       = $('results-body');
const streamLabel       = $('stream-label');
const streamBody        = $('stream-body');
const matchBanner       = $('match-banner');
const exportPanel       = $('export-panel');
const flagWarning       = $('flag-warning');
const flagCount         = $('flag-count');

// ── File handling ─────────────────────────────────────────
$('resume-file').addEventListener('change', e => {
  if (e.target.files[0]) selectFile(e.target.files[0]);
});

const dropZone = $('drop-zone');
dropZone.addEventListener('dragover',  e => { e.preventDefault(); dropZone.classList.add('drag-over'); });
dropZone.addEventListener('dragleave', ()  => dropZone.classList.remove('drag-over'));
dropZone.addEventListener('drop', e => {
  e.preventDefault();
  dropZone.classList.remove('drag-over');
  if (e.dataTransfer.files[0]) selectFile(e.dataTransfer.files[0]);
});

function selectFile(file) {
  const ok = ['.pdf','.docx','.doc','.txt'].some(ext => file.name.toLowerCase().endsWith(ext));
  if (!ok) { showToast('Please upload a .pdf, .docx, or .txt file', true); return; }
  state.resumeFile = file;
  $('file-badge-name').textContent = file.name;
  $('file-badge').classList.remove('hidden');
  dropZone.style.display = 'none';
}

function clearFile() {
  state.resumeFile = null;
  $('resume-file').value = '';
  $('file-badge').classList.add('hidden');
  dropZone.style.display = '';
}

// ── Generate ──────────────────────────────────────────────
async function handleGenerate() {
  if (!state.resumeFile)         { showToast('Please upload your resume first.', true); return; }
  if (!$('jd-input').value.trim()){ showToast('Please paste a job description.', true); return; }

  // Reset state
  state.resumeJson = null;
  state.pendingFlags.clear();
  state.sectionMeta = {};
  state.jdKeywords = [];
  state.baseMatchPct = 0;
  state.postTailoringPct = 0;
  state.resumeRawText = '';
  state.pendingSkills = [];
  clearTimeout(state.rescoreTimer);
  resultsBody.innerHTML = '';
  matchBanner.classList.add('hidden');
  $('score-original').textContent = '—';
  $('live-score').textContent = '—';
  $('score-bar-original').style.width = '0';
  $('score-bar-live').style.width = '0';
  $('live-score-note').textContent = 'projected';
  $('chip-level').textContent = '';
  $('score-missing-chips').innerHTML = '';
  $('gap-panel').innerHTML = '';
  $('gap-panel').classList.add('hidden');
  exportPanel.classList.add('hidden');

  inputSection.classList.add('hidden');
  processingSection.classList.remove('hidden');
  resultsSection.classList.remove('hidden');

  setStage(1, 'active');
  streamLabel.textContent = 'Starting pipeline…';
  streamBody.innerHTML = '<span class="cursor-blink">▌</span>';

  const form = new FormData();
  form.append('resume_file', state.resumeFile);
  form.append('job_description', $('jd-input').value.trim());

  const resp = await fetch('/api/stream', { method: 'POST', body: form });
  if (!resp.ok) { showError('Server error: ' + resp.status); return; }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop();
    for (const line of lines) {
      if (line.startsWith('data: ')) {
        try { processEvent(JSON.parse(line.slice(6))); }
        catch { /* malformed event, skip */ }
      }
    }
  }
}

// ── SSE event routing ─────────────────────────────────────
function processEvent(ev) {
  switch (ev.type) {
    case 'progress':      handleProgress(ev);     break;
    case 'stage_done':    handleStageDone(ev);    break;
    case 'section_start': handleSectionStart(ev); break;
    case 'chunk':         handleChunk(ev);        break;
    case 'section_done':  handleSectionDone(ev);  break;
    case 'complete':      handleComplete(ev);     break;
    case 'error':         handleError(ev);        break;
  }
}

// ── Progress / stage ──────────────────────────────────────
function handleProgress(ev) {
  setStage(ev.stage, 'active');
  if (ev.stage > 1) setStage(ev.stage - 1, 'done');
  streamLabel.textContent = ev.msg;
  streamBody.innerHTML = '<span class="cursor-blink">▌</span>';
}

function handleStageDone(ev) {
  setStage(ev.stage, 'done');
  if (ev.stage === 1 && ev.resume) {
    state.resumeJson = ev.resume;
    state.resumeRawText = (ev.resume.raw_text || '').toLowerCase();
  }
  if (ev.stage === 2 && ev.gap) {
    state.jdKeywords = (ev.gap.jd_keywords || []).map(k => k.toLowerCase());
    state.baseMatchPct    = Math.round(ev.gap.match_pct || 0);
    state.postTailoringPct = Math.round(ev.gap.post_tailoring_pct || ev.gap.match_pct || 0);
    renderMatchBanner(ev.gap);
    renderGapPanel(ev.gap);
  }
}

function setStage(n, status) {
  const node = $(`sn-${n}`);
  if (!node) return;
  node.classList.remove('active','done');
  node.classList.add(status);
  if (n > 1) {
    const lines = document.querySelectorAll('.stage-line');
    if (lines[n-2] && status === 'done') lines[n-2].classList.add('done');
  }
}

// ── Stream display ────────────────────────────────────────
let currentStreamId = null;

function handleSectionStart(ev) {
  currentStreamId = ev.id;
  state.sectionMeta[ev.id] = ev;
  streamLabel.textContent = `Building: ${ev.label}${ev.sub ? ' · ' + ev.sub : ''}`;
  streamBody.textContent  = '';
  streamBody.appendChild(document.createTextNode(''));
  streamBody.insertAdjacentHTML('beforeend', '<span class="cursor-blink">▌</span>');

  // Add a "generating" placeholder card to results
  const placeholder = document.createElement('div');
  placeholder.className = 'result-card generating';
  placeholder.id = `gen-${ev.id}`;
  placeholder.innerHTML = `
    <div class="result-card-header">
      <div>
        <div class="result-card-title">${kindLabel(ev.kind)}</div>
        <div class="result-card-sub">${ev.label}${ev.sub ? ' — ' + ev.sub : ''}</div>
        ${ev.dates ? `<div class="result-card-dates">${ev.dates}</div>` : ''}
      </div>
      <span class="generating-badge">generating</span>
    </div>`;
  resultsBody.appendChild(placeholder);
  placeholder.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function handleChunk(ev) {
  if (ev.id !== currentStreamId) return;
  const cursor = streamBody.querySelector('.cursor-blink');
  if (cursor) {
    cursor.insertAdjacentText('beforebegin', ev.text);
  } else {
    streamBody.appendChild(document.createTextNode(ev.text));
  }
  // Keep only last ~400 chars visible
  if (streamBody.textContent.length > 500) {
    const full = streamBody.textContent;
    streamBody.textContent = '…' + full.slice(-400);
    streamBody.insertAdjacentHTML('beforeend', '<span class="cursor-blink">▌</span>');
  }
}

// ── Section done → replace placeholder with editable card ─
function handleSectionDone(ev) {
  const placeholder = $(`gen-${ev.id}`);
  if (placeholder) placeholder.remove();

  const meta = state.sectionMeta[ev.id] || {};
  const card = document.createElement('div');
  card.className = 'result-card';
  card.dataset.id   = ev.id;
  card.dataset.kind = ev.kind;

  if (ev.kind === 'summary') {
    card.innerHTML = `
      <div class="result-card-header">
        <div class="result-card-title">Professional Summary</div>
      </div>
      <textarea class="summary-area" id="summary-textarea" rows="3"
        oninput="autoResize(this); scheduleRecalculate()">${escHtml(ev.content)}</textarea>`;
  } else {
    // experience or project
    card.innerHTML = `
      <div class="result-card-header">
        <div>
          <div class="result-card-title">${kindLabel(ev.kind)}</div>
          <div class="result-card-sub">${escHtml(meta.label || '')}${meta.sub ? ' — ' + escHtml(meta.sub) : ''}</div>
          ${meta.dates ? `<div class="result-card-dates">${escHtml(meta.dates)}</div>` : ''}
        </div>
      </div>
      <div class="bullet-list" id="bullets-${ev.id}"></div>
      <button class="btn-add-bullet" onclick="addBullet('bullets-${ev.id}')">＋ &nbsp;Add bullet</button>`;

    resultsBody.appendChild(card);
    const list = $(`bullets-${ev.id}`);
    (ev.bullets || []).forEach(b => {
      const isFlagged = (ev.flagged || []).includes(b);
      list.appendChild(makeBulletItem(b, isFlagged, ev.id));
    });
    card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    return;
  }

  resultsBody.appendChild(card);
  card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  if (card.querySelector('textarea')) autoResize(card.querySelector('textarea'));
}

// ── Complete ──────────────────────────────────────────────
function handleComplete(ev) {
  setStage(3, 'done');
  streamLabel.textContent = 'Done ✓';
  streamBody.textContent  = 'All sections generated.';

  if (ev.resume) state.resumeJson = ev.resume;

  // Education card
  const edu = (ev.resume?.education || []);
  if (edu.length > 0) {
    const eduCard = document.createElement('div');
    eduCard.className = 'result-card';
    eduCard.dataset.kind = 'education';
    eduCard.innerHTML = `<div class="result-card-header">
      <div class="result-card-title">Education</div>
    </div>
    <div id="edu-list"></div>`;
    resultsBody.appendChild(eduCard);
    const eduList = eduCard.querySelector('#edu-list');
    edu.forEach((e, i) => {
      const item = document.createElement('div');
      item.className = 'edu-item';
      item.dataset.eduIdx = i;
      item.innerHTML = `
        <span class="edu-icon">🎓</span>
        <div class="edu-fields">
          <div class="edu-row">
            <input class="edu-input" data-field="degree"
              placeholder="Degree" value="${escHtml(e.degree || '')}">
            <input class="edu-input small" data-field="graduation_year"
              placeholder="Year" value="${escHtml(e.graduation_year || '')}">
          </div>
          <input class="edu-input" data-field="institution"
            placeholder="Institution" value="${escHtml(e.institution || '')}">
          ${e.gpa ? `<input class="edu-input small" data-field="gpa" placeholder="GPA" value="${escHtml(e.gpa)}">` : ''}
        </div>`;
      eduList.appendChild(item);
    });
  }

  // Skills card
  const skillsCard = document.createElement('div');
  skillsCard.className = 'result-card';
  skillsCard.innerHTML = `
    <div class="result-card-header">
      <div class="result-card-title">Skills</div>
    </div>
    <div class="skills-grid" id="skills-grid"></div>
    <p class="skills-hint">Drag to reorder · click ✕ to remove</p>`;
  resultsBody.appendChild(skillsCard);

  const grid = $('skills-grid');
  const jdKeywordsSet = new Set(state.jdKeywords);
  (ev.skills || []).forEach(skill => {
    grid.appendChild(makeSkillChip(skill, jdKeywordsSet.has(skill.toLowerCase())));
  });
  initSkillsDnD(grid);

  // Apply any skills clicked before the grid existed
  state.pendingSkills.forEach(skill => _addSkillToGrid(grid, skill));
  state.pendingSkills = [];

  // Export panel
  exportPanel.classList.remove('hidden');
  skillsCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  updateExportState();
}

function handleError(ev) {
  setStage(1, ''); setStage(2, ''); setStage(3, '');
  streamLabel.textContent = 'Error';
  streamBody.textContent  = ev.message || 'Unknown error';
  showToast(ev.message || 'Pipeline failed', true);
}

// ── Match banner ──────────────────────────────────────────
function scoreColor(pct) {
  return pct >= 75 ? '#059669' : pct >= 50 ? '#D97706' : '#DC2626';
}

function renderMatchBanner(gap) {
  const orig  = Math.round(gap.match_pct || 0);
  const after = Math.round(gap.post_tailoring_pct || orig);

  $('score-original').textContent = orig + '%';
  $('score-original').style.color = scoreColor(orig);
  $('score-bar-original').style.width  = orig + '%';
  $('score-bar-original').style.background = scoreColor(orig);

  $('live-score').textContent = after + '%';
  $('live-score').style.color = scoreColor(after);
  $('score-bar-live').style.width  = after + '%';
  $('score-bar-live').style.background = scoreColor(after);
  $('live-score-note').textContent = after > orig ? `↑ +${after - orig}% from tailoring` : 'projected';

  $('chip-level').textContent = capitalize(gap.role_level || 'mid') + ' level';
  const missingEl = $('score-missing-chips');
  missingEl.innerHTML = (gap.missing || []).slice(0, 3)
    .map(s => `<span class="chip chip-missing">missing: ${escHtml(s)}</span>`).join('');

  matchBanner.classList.remove('hidden');
}

// ── Gap panel ─────────────────────────────────────────────
function renderGapPanel(gap) {
  const panel    = $('gap-panel');
  const jdSet    = new Set((gap.jd_keywords  || []).map(k => k.toLowerCase()));
  const haveSet  = new Set((gap.matched      || []).map(k => k.toLowerCase()));
  const allMiss  = (gap.missing || []);
  const boosts   = (gap.boost_actions || []);
  const after    = Math.round(gap.post_tailoring_pct || gap.match_pct || 0);

  const addable  = allMiss.filter(s => state.resumeRawText.includes(s.toLowerCase()));
  const truly    = allMiss.filter(s => !state.resumeRawText.includes(s.toLowerCase()));
  const matched  = [...haveSet].filter(k => jdSet.has(k));

  let html = `<div class="gap-panel-title">Skill Gap Analysis</div><div class="gap-groups">`;

  if (matched.length) {
    html += `<div>
      <div class="gap-group-label matched">✓ Already in your resume (${matched.length})</div>
      <div class="gap-chips">${matched.map(s =>
        `<span class="gap-chip matched">${escHtml(s)}</span>`).join('')}
      </div></div>`;
  }

  if (addable.length) {
    html += `<div>
      <div class="gap-group-label addable">💡 In your background — click to add to Skills (${addable.length})</div>
      <div class="gap-chips">${addable.map(s =>
        `<span class="gap-chip addable" onclick="addSkillFromGap(this,'${escHtml(s)}')">${escHtml(s)}</span>`).join('')}
      </div></div>`;
  }

  if (truly.length) {
    html += `<div>
      <div class="gap-group-label missing">✗ Not in resume — click to add (${truly.length})</div>
      <div class="gap-chips">${truly.map(s =>
        `<span class="gap-chip missing-add" onclick="addSkillFromGap(this,'${escHtml(s)}')">${escHtml(s)}</span>`).join('')}
      </div></div>`;
  }

  // Boost actions — what to develop to close the gap to 90%
  if (boosts.length && after < 90) {
    const gapTo90 = Math.max(0, 90 - after);
    html += `<div class="boost-section">
      <div class="gap-group-label boost">🚀 To reach 90% — you need ~${gapTo90}% more</div>
      <div class="boost-list">`;
    let cumulative = 0;
    for (const b of boosts) {
      cumulative += b.estimated_gain;
      html += `<div class="boost-item">
        <span class="boost-tag">${escHtml(b.action.replace(/_/g,' '))}</span>
        <span class="boost-item-name">${escHtml(b.item)}</span>
        <span class="boost-gain">+${Math.round(b.estimated_gain)}%</span>
        <span class="boost-rationale">${escHtml(b.rationale)}</span>
      </div>`;
      if (cumulative >= gapTo90) break;
    }
    html += `</div></div>`;
  } else if (after >= 90) {
    html += `<div class="boost-section boost-great">
      <span>🎯 Projected above 90% after tailoring — strong match!</span>
    </div>`;
  }

  html += `</div>`;
  panel.innerHTML = html;
  panel.classList.remove('hidden');
}

function addSkillFromGap(chipEl, skill) {
  // Mark chip as added immediately regardless of whether grid exists yet
  chipEl.classList.remove('addable', 'missing-add');
  chipEl.classList.add('gap-chip-added');
  chipEl.onclick = null;
  chipEl.title = '';

  const grid = $('skills-grid');
  if (!grid) {
    // Grid not rendered yet (still in Stage 3) — queue it
    state.pendingSkills.push(skill);
    showToast(`"${skill}" queued — will appear in Skills when ready`);
    return;
  }
  _addSkillToGrid(grid, skill);
}

function _addSkillToGrid(grid, skill) {
  const exists = [...grid.querySelectorAll('.skill-chip')]
    .some(c => c.dataset.skill.toLowerCase() === skill.toLowerCase());
  if (exists) return;
  grid.insertBefore(makeSkillChip(skill, true), grid.firstChild);
  scheduleRecalculate();
  showToast(`Added "${skill}" to your skills ✓`);
}

// ── Live re-score (Feature 3) ────────────────────────────
function scheduleRecalculate() {
  clearTimeout(state.rescoreTimer);
  state.rescoreTimer = setTimeout(recalculate, 300);
}

function recalculate() {
  if (!state.jdKeywords.length) return;

  // Build text corpus from all current resume content
  const parts = [];
  const summaryTa = $('summary-textarea');
  if (summaryTa) parts.push(summaryTa.value.toLowerCase());

  document.querySelectorAll('.bullet-textarea').forEach(ta => parts.push(ta.value.toLowerCase()));
  document.querySelectorAll('.skill-chip').forEach(c => parts.push((c.dataset.skill || '').toLowerCase()));

  const corpus = parts.join(' ');
  const matchedCount = state.jdKeywords.filter(kw => corpus.includes(kw)).length;
  // Never drop below the AI's projected score — exact-string matching misses
  // semantic/transferable matches that the gap analyser already counted.
  const pct = Math.max(
    Math.round((matchedCount / state.jdKeywords.length) * 100),
    state.postTailoringPct
  );

  const scoreEl = $('live-score');
  const noteEl  = $('live-score-note');
  const barEl   = $('score-bar-live');
  if (!scoreEl) return;

  const color = scoreColor(pct);
  scoreEl.style.color = color;
  scoreEl.textContent = pct + '%';
  if (barEl) { barEl.style.width = pct + '%'; barEl.style.background = color; }
  if (noteEl) {
    const orig = state.baseMatchPct;
    noteEl.textContent = pct > orig ? `↑ +${pct - orig}% from tailoring`
      : pct < orig ? `↓ from ${orig}%` : 'live · edit content to improve';
  }
}

// ── Bullet helpers ────────────────────────────────────────
let bulletCounter = 0;

function makeBulletItem(text, flagged, sectionId) {
  const id = `bullet-${++bulletCounter}`;
  const item = document.createElement('div');
  item.className = 'bullet-item' + (flagged ? ' flagged' : '');
  item.dataset.bulletId = id;

  item.innerHTML = `
    <div class="bullet-dot"></div>
    <textarea class="bullet-textarea" rows="1"
      oninput="autoResize(this); onBulletEdit(this); scheduleRecalculate()">${escHtml(text)}</textarea>
    <div class="bullet-actions">
      <button class="btn-icon-sm" title="Delete bullet"
        onclick="deleteBullet(this)">✕</button>
    </div>`;

  if (flagged) {
    const banner = document.createElement('div');
    banner.className = 'flag-banner';
    banner.dataset.flagFor = id;
    banner.innerHTML = `
      <span class="flag-banner-icon">⚠️</span>
      <span class="flag-banner-text">
        <strong>Possible hallucination</strong> — this bullet may contain terms not found in your
        source resume. Edit or delete it, or mark as reviewed.
      </span>
      <div class="flag-banner-actions">
        <button class="btn-flag-keep" onclick="resolveFlagKeep(this, '${id}')">Keep anyway</button>
      </div>`;
    item.appendChild(banner);
    state.pendingFlags.add(id);
  }

  // Auto-resize after appending
  requestAnimationFrame(() => {
    const ta = item.querySelector('textarea');
    if (ta) autoResize(ta);
  });

  return item;
}

function addBullet(listId) {
  const list = $(listId);
  if (!list) return;
  const item = makeBulletItem('', false, listId);
  list.appendChild(item);
  const ta = item.querySelector('textarea');
  if (ta) ta.focus();
}

function deleteBullet(btn) {
  const item = btn.closest('.bullet-item');
  if (!item) return;
  const id = item.dataset.bulletId;
  state.pendingFlags.delete(id);
  item.remove();
  updateExportState();
}

function onBulletEdit(ta) {
  // When user edits a flagged bullet, remove the flag automatically
  const item = ta.closest('.bullet-item');
  if (!item || !item.classList.contains('flagged')) return;
  const id = item.dataset.bulletId;
  const banner = item.querySelector('[data-flag-for]');
  if (banner) banner.remove();
  item.classList.remove('flagged');
  item.classList.add('flagged-resolved');
  state.pendingFlags.delete(id);
  updateExportState();
}

function resolveFlagKeep(btn, bulletId) {
  const banner = btn.closest('.flag-banner');
  const item   = banner?.closest('.bullet-item');
  if (banner) banner.remove();
  if (item)   { item.classList.remove('flagged'); item.classList.add('flagged-resolved'); }
  state.pendingFlags.delete(bulletId);
  updateExportState();
}

// ── Skills ────────────────────────────────────────────────
function makeSkillChip(skill, isMatched) {
  const chip = document.createElement('span');
  chip.className = 'skill-chip' + (isMatched ? ' matched' : '');
  chip.draggable = true;
  chip.dataset.skill = skill;
  chip.innerHTML = `${escHtml(skill)} <button class="skill-remove" onclick="removeSkill(this)" title="Remove">✕</button>`;
  return chip;
}

function removeSkill(btn) {
  btn.closest('.skill-chip')?.remove();
  scheduleRecalculate();
}

function initSkillsDnD(container) {
  let dragSrc = null;

  container.addEventListener('dragstart', e => {
    dragSrc = e.target.closest('.skill-chip');
    if (dragSrc) dragSrc.classList.add('dragging');
  });
  container.addEventListener('dragend', () => {
    if (dragSrc) dragSrc.classList.remove('dragging');
    container.querySelectorAll('.skill-chip').forEach(c => c.classList.remove('drag-over'));
    dragSrc = null;
  });
  container.addEventListener('dragover', e => {
    e.preventDefault();
    const target = e.target.closest('.skill-chip');
    if (target && target !== dragSrc) {
      container.querySelectorAll('.skill-chip').forEach(c => c.classList.remove('drag-over'));
      target.classList.add('drag-over');
    }
  });
  container.addEventListener('drop', e => {
    e.preventDefault();
    const target = e.target.closest('.skill-chip');
    if (target && dragSrc && target !== dragSrc) {
      const chips = [...container.querySelectorAll('.skill-chip')];
      const si = chips.indexOf(dragSrc);
      const ti = chips.indexOf(target);
      if (si < ti) container.insertBefore(dragSrc, target.nextSibling);
      else         container.insertBefore(dragSrc, target);
    }
    container.querySelectorAll('.skill-chip').forEach(c => c.classList.remove('drag-over'));
  });
}

// ── Export gate ───────────────────────────────────────────
function updateExportState() {
  const hasFlags = state.pendingFlags.size > 0;
  const btnDocx    = $('btn-docx');
  const btnBuilder = $('btn-builder');
  if (btnDocx)    btnDocx.disabled    = hasFlags;
  if (btnBuilder) btnBuilder.disabled = hasFlags;
  if (hasFlags) {
    flagWarning.classList.remove('hidden');
    flagCount.textContent = state.pendingFlags.size;
  } else {
    flagWarning.classList.add('hidden');
  }
}

// ── Collect content from DOM ──────────────────────────────
function collectContent() {
  const summary = $('summary-textarea')?.value || '';

  const experience_sections = [];
  const project_sections    = [];

  resultsBody.querySelectorAll('.result-card[data-kind]').forEach(card => {
    const kind = card.dataset.kind;
    const id   = card.dataset.id;
    if (kind === 'summary') return;

    const bullets = [...card.querySelectorAll('.bullet-textarea')]
      .map(t => t.value.trim()).filter(Boolean);

    if (kind === 'experience') experience_sections.push({ source_id: id, bullets });
    if (kind === 'project')    project_sections.push({ source_id: id, bullets });
  });

  const skills = [...($('skills-grid')?.querySelectorAll('.skill-chip') || [])]
    .map(c => c.dataset.skill).filter(Boolean);

  // Collect edited education fields back into resume JSON
  const updatedResume = state.resumeJson ? JSON.parse(JSON.stringify(state.resumeJson)) : null;
  if (updatedResume) {
    document.querySelectorAll('.edu-item[data-edu-idx]').forEach(item => {
      const idx = parseInt(item.dataset.eduIdx);
      if (!updatedResume.education[idx]) return;
      item.querySelectorAll('.edu-input[data-field]').forEach(input => {
        updatedResume.education[idx][input.dataset.field] = input.value.trim() || null;
      });
    });
    state.resumeJson = updatedResume;
  }

  return { summary, experience_sections, project_sections, skills };
}

async function exportResume(fmt) {
  if (!state.resumeJson) { showToast('No resume data. Run generation first.', true); return; }

  const btn = $('btn-docx');
  if (!btn) return;
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = 'Exporting…';

  try {
    const resp = await fetch(`/api/export/${fmt}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        resume: state.resumeJson,
        content: collectContent(),
        template: 'classic',
      }),
    });
    if (!resp.ok) {
      const err = await resp.json();
      showToast(err.error || 'Export failed', true);
      return;
    }
    const blob = await resp.blob();
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href = url; a.download = `tailored_resume.${fmt}`; a.click();
    URL.revokeObjectURL(url);
    showToast(`Downloaded tailored_resume.${fmt} ✓`);
  } catch (e) {
    showToast('Export failed: ' + e.message, true);
  } finally {
    btn.textContent = orig;
    updateExportState();
  }
}

// ── Utilities ─────────────────────────────────────────────
function autoResize(ta) {
  ta.style.height = 'auto';
  const max = parseInt(getComputedStyle(ta).maxHeight) || Infinity;
  ta.style.height = Math.min(ta.scrollHeight, max) + 'px';
}

function escHtml(str) {
  return String(str)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;')
    .replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function capitalize(s) { return s ? s[0].toUpperCase() + s.slice(1) : s; }

function kindLabel(kind) {
  return { summary: 'Summary', experience: 'Experience', project: 'Project' }[kind] || kind;
}

function showToast(msg, isError = false) {
  const t = $('toast');
  t.textContent = msg;
  t.className = 'toast' + (isError ? ' error' : '');
  t.classList.remove('hidden');
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.add('hidden'), 3500);
}

function showError(msg) {
  processingSection.classList.remove('hidden');
  streamLabel.textContent = 'Error';
  streamBody.textContent  = msg;
  showToast(msg, true);
}

// ── Canvas Builder ────────────────────────────────────────

function openCanvasBuilder() {
  renderCanvas();
  $('canvas-section').classList.remove('hidden');
  $('canvas-section').scrollIntoView({ behavior: 'smooth', block: 'start' });
  // Wait for layout then measure page breaks
  requestAnimationFrame(() => requestAnimationFrame(updatePageBreakIndicator));
}

function closeCanvas() {
  $('canvas-section').classList.add('hidden');
  exportPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function setCanvasTheme(btn) {
  document.querySelectorAll('.theme-pill').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  $('resume-canvas').className = `resume-canvas cv-theme-${btn.dataset.theme}`;
}

function renderCanvas() {
  const canvas = $('resume-canvas');
  canvas.innerHTML = '';
  const resume = state.resumeJson;
  if (!resume) return;

  // Personal header — always at top, not draggable
  const p = resume.personal;
  const contactParts = [p.email, p.phone, p.location, p.linkedin, p.github].filter(Boolean);
  const header = document.createElement('div');
  header.className = 'cv-paper-header';
  header.innerHTML = `
    <div class="cv-name">${escHtml(p.full_name)}</div>
    <div class="cv-contact">${contactParts.map(escHtml).join(' &nbsp;·&nbsp; ')}</div>`;
  canvas.appendChild(header);

  // Sortable section blocks
  const sortable = document.createElement('div');
  sortable.className = 'cv-sortable';
  canvas.appendChild(sortable);

  // Summary
  const summaryTa = $('summary-textarea');
  if (summaryTa) {
    sortable.appendChild(_cvBlock({ type: 'summary', content: summaryTa.value }));
  }

  // Experiences — one draggable block per entry
  [...resultsBody.querySelectorAll('.result-card[data-kind="experience"]')].forEach(card => {
    sortable.appendChild(_cvBlock({
      type: 'experience',
      entries: [{
        id:      card.dataset.id,
        meta:    state.sectionMeta[card.dataset.id] || {},
        bullets: [...card.querySelectorAll('.bullet-textarea')].map(t => t.value.trim()).filter(Boolean),
      }],
    }));
  });

  // Projects — one draggable block per entry
  [...resultsBody.querySelectorAll('.result-card[data-kind="project"]')].forEach(card => {
    sortable.appendChild(_cvBlock({
      type: 'project',
      entries: [{
        id:      card.dataset.id,
        meta:    state.sectionMeta[card.dataset.id] || {},
        bullets: [...card.querySelectorAll('.bullet-textarea')].map(t => t.value.trim()).filter(Boolean),
      }],
    }));
  });

  // Skills
  const skillsGrid = $('skills-grid');
  if (skillsGrid) {
    const skills = [...skillsGrid.querySelectorAll('.skill-chip')].map(c => c.dataset.skill);
    if (skills.length) sortable.appendChild(_cvBlock({ type: 'skills', skills }));
  }

  // Education
  const eduItems = resume.education || [];
  if (eduItems.length) sortable.appendChild(_cvBlock({ type: 'education', items: eduItems }));

  _initCanvasDnD(sortable);
}

function _cvBlock(sec) {
  const block = document.createElement('div');
  block.className = 'cv-block';
  block.draggable = true;
  block.dataset.type = sec.type;

  const handle = '<div class="cv-drag-handle no-print" title="Drag to reorder">⠿</div>';

  if (sec.type === 'summary') {
    block.innerHTML = `
      ${handle}
      <div class="cv-section-title">Summary</div>
      <div class="cv-text" contenteditable="true" spellcheck="true">${escHtml(sec.content)}</div>`;

  } else if (sec.type === 'experience' || sec.type === 'project') {
    const heading = sec.type === 'experience' ? 'Experience' : 'Projects';
    const entriesHtml = sec.entries.map(e => {
      const { meta, bullets, id } = e;
      const bulletsHtml = bullets.map(b =>
        `<div class="cv-bullet" contenteditable="true" spellcheck="true">${escHtml(b)}</div>`
      ).join('');
      return `
        <div class="cv-entry" data-id="${escHtml(id)}">
          <div class="cv-entry-header">
            <span class="cv-entry-title">${escHtml(meta.label || '')}${meta.sub ? ` — <span class="cv-entry-co">${escHtml(meta.sub)}</span>` : ''}</span>
            ${meta.dates ? `<span class="cv-entry-dates">${escHtml(meta.dates)}</span>` : ''}
          </div>
          <div class="cv-bullets">${bulletsHtml}</div>
        </div>`;
    }).join('');
    block.innerHTML = `${handle}<div class="cv-section-title">${heading}</div>${entriesHtml}`;

  } else if (sec.type === 'skills') {
    block.innerHTML = `
      ${handle}
      <div class="cv-section-title">Skills</div>
      <div class="cv-text" contenteditable="true" spellcheck="true">${sec.skills.map(escHtml).join(', ')}</div>`;

  } else if (sec.type === 'education') {
    const itemsHtml = sec.items.map(e => `
      <div class="cv-edu-item">
        <strong>${escHtml(e.degree || '')}</strong> — ${escHtml(e.institution || '')}
        ${e.graduation_year ? `<span class="cv-entry-dates">(${escHtml(e.graduation_year)})</span>` : ''}
      </div>`).join('');
    block.innerHTML = `${handle}<div class="cv-section-title">Education</div>${itemsHtml}`;
  }

  return block;
}

function _initCanvasDnD(container) {
  let src = null;
  container.addEventListener('dragstart', e => {
    src = e.target.closest('.cv-block');
    if (src) { src.classList.add('cv-dragging'); e.dataTransfer.effectAllowed = 'move'; }
  });
  container.addEventListener('dragend', () => {
    if (src) src.classList.remove('cv-dragging');
    container.querySelectorAll('.cv-block').forEach(b => b.classList.remove('cv-drop-above','cv-drop-below'));
    src = null;
  });
  container.addEventListener('dragover', e => {
    e.preventDefault();
    const tgt = e.target.closest('.cv-block');
    container.querySelectorAll('.cv-block').forEach(b => b.classList.remove('cv-drop-above','cv-drop-below'));
    if (tgt && tgt !== src) {
      const mid = tgt.getBoundingClientRect().top + tgt.getBoundingClientRect().height / 2;
      tgt.classList.add(e.clientY < mid ? 'cv-drop-above' : 'cv-drop-below');
    }
  });
  container.addEventListener('drop', e => {
    e.preventDefault();
    const tgt = e.target.closest('.cv-block');
    if (tgt && src && tgt !== src) {
      const mid = tgt.getBoundingClientRect().top + tgt.getBoundingClientRect().height / 2;
      container.insertBefore(src, e.clientY < mid ? tgt : tgt.nextSibling);
    }
    container.querySelectorAll('.cv-block').forEach(b => b.classList.remove('cv-drop-above','cv-drop-below'));
    requestAnimationFrame(updatePageBreakIndicator);
  });
}

function updatePageBreakIndicator() {
  const canvas = $('resume-canvas');
  const sortable = canvas?.querySelector('.cv-sortable');
  if (!canvas || !sortable) return;

  // Remove old indicators
  sortable.querySelectorAll('.cv-page-break').forEach(el => el.remove());

  // A4 printable height at 96 dpi with 12mm margins ≈ 1032px
  // Subtract canvas paddingTop (52px) so we measure from content start
  const PAGE_H = 1032;
  const canvasRect = canvas.getBoundingClientRect();
  let placed = false;

  [...sortable.children].forEach(child => {
    if (placed) return;
    const childTop = child.getBoundingClientRect().top - canvasRect.top;
    if (childTop >= PAGE_H) {
      const line = document.createElement('div');
      line.className = 'cv-page-break no-print';
      line.innerHTML = '<span>✂ &nbsp;page 2 starts here &nbsp;✂</span>';
      sortable.insertBefore(line, child);
      placed = true;
    }
  });
}

function exportFromCanvas(fmt) {
  if (!state.resumeJson) { showToast('No resume data.', true); return; }
  const canvas = $('resume-canvas');

  const summary = canvas.querySelector('.cv-block[data-type="summary"] .cv-text')?.textContent.trim() || '';

  const experience_sections = [];
  canvas.querySelectorAll('.cv-block[data-type="experience"] .cv-entry').forEach(entry => {
    const bullets = [...entry.querySelectorAll('.cv-bullet')].map(b => b.textContent.trim()).filter(Boolean);
    experience_sections.push({ source_id: entry.dataset.id, bullets });
  });

  const project_sections = [];
  canvas.querySelectorAll('.cv-block[data-type="project"] .cv-entry').forEach(entry => {
    const bullets = [...entry.querySelectorAll('.cv-bullet')].map(b => b.textContent.trim()).filter(Boolean);
    project_sections.push({ source_id: entry.dataset.id, bullets });
  });

  const skillsText = canvas.querySelector('.cv-block[data-type="skills"] .cv-text')?.textContent || '';
  const skills = skillsText.split(',').map(s => s.trim()).filter(Boolean);

  const theme = $('resume-canvas').className.replace('resume-canvas cv-theme-', '') || 'classic';
  const btn = $('btn-canvas-docx');
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = 'Exporting…';

  fetch(`/api/export/${fmt}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      resume: state.resumeJson,
      content: { summary, experience_sections, project_sections, skills },
      template: theme,
    }),
  })
    .then(r => r.ok ? r.blob() : r.json().then(e => Promise.reject(e.error || 'Export failed')))
    .then(blob => {
      const url = URL.createObjectURL(blob);
      Object.assign(document.createElement('a'), { href: url, download: `tailored_resume.${fmt}` }).click();
      URL.revokeObjectURL(url);
      showToast(`Downloaded tailored_resume.${fmt} ✓`);
    })
    .catch(err => showToast('Export failed: ' + err, true))
    .finally(() => { btn.textContent = orig; btn.disabled = false; });
}

// ── Static button wiring (avoids inline onclick scope issues) ─
document.addEventListener('DOMContentLoaded', () => {
  $('btn-builder')?.addEventListener('click', openCanvasBuilder);
  $('btn-canvas-close')?.addEventListener('click', closeCanvas);
  $('btn-canvas-print')?.addEventListener('click', () => window.print());
  $('btn-canvas-docx')?.addEventListener('click', () => exportFromCanvas('docx'));
  document.querySelectorAll('.theme-pill').forEach(btn => {
    btn.addEventListener('click', () => setCanvasTheme(btn));
  });
});
