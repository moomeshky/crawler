let CURRENT_EXAM = 'pte_core';
let TAXONOMY = null;
let CURRENT_PAGE = 1;
let SELECTED_IDS = new Set();
let SEARCH_TIMER = null;
let CAPTURE_POLL_TIMER = null;
let LAST_CAPTURE_EVENT_COUNT = 0;

const FA_LABELS = {
  difficulty: { easy: 'آسان', medium: 'متوسط', hard: 'سخت' },
  probability: { low: 'احتمال کم', medium: 'احتمال متوسط', high: 'احتمال زیاد', very_high: 'پیش‌بینی / بسیار زیاد' },
  frequency: { unknown: 'تکرار نامشخص', rare: 'نادر', occasional: 'گاه‌به‌گاه', frequent: 'پرتکرار', very_frequent: 'بسیار پرتکرار' },
  validity: {
    official_verified: '✓ کاملاً معتبر (رسمی)',
    high_standard: 'استاندارد بالای پیرسون',
    moderate_standard: 'استاندارد متوسط',
    needs_review: 'نیازمند بررسی',
  },
  media: { text: 'متنی', image: 'تصویری', audio: 'صوتی', video: 'ویدیویی' },
};

function showToast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.remove('hidden');
  setTimeout(() => el.classList.add('hidden'), 3600);
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(err || `HTTP ${res.status}`);
  }
  return res.json();
}

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function switchView(view) {
  document.querySelectorAll('main > section').forEach(s => s.classList.add('hidden'));
  document.getElementById(`view-${view}`).classList.remove('hidden');
  document.querySelectorAll('.sidebar .nav-btn[data-view]').forEach(b => {
    b.classList.toggle('active', b.dataset.view === view);
  });
  if (view === 'overview') loadOverview();
  if (view === 'questions') loadQuestions(1);
  if (view === 'mocks') loadMockTests();
  if (view === 'crawler') loadCrawlerView();
}

function jumpToSkill(skillCode) {
  document.getElementById('f-skill').value = skillCode;
  populateSectionSelect('f-section', skillCode, true);
  switchView('questions');
}

function jumpToSection(skillCode, sectionCode) {
  document.getElementById('f-skill').value = skillCode;
  populateSectionSelect('f-section', skillCode, true);
  document.getElementById('f-section').value = sectionCode;
  switchView('questions');
}

function populateSectionSelect(selectId, skillFilter = '', includeAll = false) {
  const sel = document.getElementById(selectId);
  if (!sel || !TAXONOMY) return;
  const prev = sel.value;
  sel.innerHTML = includeAll ? '<option value="">همه بخش‌های PTE Core</option>' : '';
  for (const sk of TAXONOMY.skills) {
    if (skillFilter && sk.code !== skillFilter) continue;
    const og = document.createElement('optgroup');
    og.label = `${sk.name_fa} (${sk.name_en})`;
    for (const sec of sk.sections) {
      const opt = document.createElement('option');
      opt.value = sec.code;
      opt.textContent = `[${sec.short_code}] ${sec.name_fa} — ${sec.name_en}`;
      og.appendChild(opt);
    }
    sel.appendChild(og);
  }
  if (prev) sel.value = prev;
}

function onSkillFilterChange() {
  const sk = document.getElementById('f-skill').value;
  populateSectionSelect('f-section', sk, true);
  loadQuestions(1);
}

function resetFilters() {
  ['f-search', 'f-skill', 'f-section', 'f-difficulty', 'f-probability', 'f-frequency', 'f-validity', 'f-media'].forEach(id => {
    document.getElementById(id).value = '';
  });
  populateSectionSelect('f-section', '', true);
  loadQuestions(1);
}

function debouncedLoadQuestions() {
  clearTimeout(SEARCH_TIMER);
  SEARCH_TIMER = setTimeout(() => loadQuestions(1), 280);
}

async function loadOverview() {
  const stats = await api(`/api/stats?exam_type=${encodeURIComponent(CURRENT_EXAM)}`);
  document.getElementById('overview-title').textContent = `داشبورد تخصصی ${TAXONOMY.exam.name_fa}`;
  document.getElementById('overview-subtitle').textContent = `آزمون فعال: ${TAXONOMY.exam.name_en} (${TAXONOMY.skills.length} مهارت، ${Object.keys(TAXONOMY.sections).length} بخش) — خروجی API: /api/export?exam_type=${CURRENT_EXAM}`;
  document.getElementById('nav-q-count').textContent = stats.total_questions;
  document.getElementById('nav-m-count').textContent = stats.total_mock_tests;
  ['speaking', 'writing', 'reading', 'listening'].forEach(sk => {
    document.getElementById(`nav-${sk}`).textContent = stats.by_skill[sk] || 0;
  });

  document.getElementById('overview-stats').innerHTML = `
    <div class="stat-card"><div class="label">کل سوالات یکتا (بدون تکرار)</div><div class="value">${stats.total_questions}</div></div>
    <div class="stat-card"><div class="label">آزمون‌های ماک (Mock Tests)</div><div class="value" style="color:#818cf8">${stats.total_mock_tests}</div></div>
    <div class="stat-card"><div class="label">سوالات کاملاً معتبر (آزمون رسمی)</div><div class="value" style="color:#34d399">${stats.official_verified_count}</div></div>
    <div class="stat-card"><div class="label">تصاویر ذخیره‌شده (Describe Image)</div><div class="value" style="color:#f472b6">${stats.images_stored}</div></div>
    <div class="stat-card"><div class="label">فایل‌های صوتی ذخیره‌شده</div><div class="value" style="color:#fbbf24">${stats.audio_stored}</div></div>
    <div class="stat-card"><div class="label">ویدیوهای ذخیره‌شده</div><div class="value" style="color:#38bdf8">${stats.videos_stored || 0}</div></div>
  `;

  const grid = document.getElementById('taxonomy-grid');
  grid.innerHTML = TAXONOMY.skills.map(sk => {
    const skCount = stats.by_skill[sk.code] || 0;
    const sectionsHtml = sk.sections.map(sec => {
      const cnt = stats.by_section[sec.code] || 0;
      return `
        <div class="section-pill" onclick="jumpToSection('${sk.code}','${sec.code}')">
          <span><strong>${sec.short_code}</strong> — ${sec.name_fa}</span>
          <span class="badge badge-${sk.code}">${cnt}</span>
        </div>`;
    }).join('');
    return `
      <div class="skill-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <strong style="font-size:1rem;">${sk.name_fa} (${sk.name_en})</strong>
          <span class="badge badge-${sk.code}">${skCount} سوال</span>
        </div>
        ${sectionsHtml}
      </div>`;
  }).join('');
}

async function loadQuestions(page = 1) {
  CURRENT_PAGE = page;
  const params = new URLSearchParams({ exam_type: CURRENT_EXAM, page, page_size: 20 });
  const map = {
    search: 'f-search',
    skill: 'f-skill',
    section: 'f-section',
    difficulty: 'f-difficulty',
    exam_probability: 'f-probability',
    frequency_tier: 'f-frequency',
    validity: 'f-validity',
    media_type: 'f-media',
  };
  for (const [k, id] of Object.entries(map)) {
    const v = document.getElementById(id).value.trim();
    if (v) params.set(k, v);
  }

  const data = await api(`/api/questions?${params.toString()}`);
  document.getElementById('q-result-summary').textContent = `نمایش ${data.items.length} از ${data.total} سوال یافت‌شده`;

  const totalPages = Math.max(1, Math.ceil(data.total / data.page_size));
  const pag = document.getElementById('q-pagination');
  pag.innerHTML = `
    <button class="btn btn-sm" ${page <= 1 ? 'disabled' : ''} onclick="loadQuestions(${page - 1})">قبلی</button>
    <span style="padding:4px 8px;">صفحه ${page} از ${totalPages}</span>
    <button class="btn btn-sm" ${page >= totalPages ? 'disabled' : ''} onclick="loadQuestions(${page + 1})">بعدی</button>
  `;

  const list = document.getElementById('question-list');
  if (!data.items.length) {
    list.innerHTML = `<div class="panel" style="text-align:center;color:var(--muted);">هیچ سوالی با این فیلترها پیدا نشد.</div>`;
    return;
  }

  list.innerHTML = data.items.map(q => renderQuestionCard(q)).join('');
}

function renderQuestionCard(q) {
  const sec = TAXONOMY.sections[q.section] || { short_code: q.section, name_fa: q.section, name_en: q.section };
  const checked = SELECTED_IDS.has(q.id) ? 'checked' : '';
  const mockBadges = (q.mock_tests || []).map(m => `<span class="badge badge-high">📝 ${escapeHtml(m.title)}</span>`).join('');

  let mediaHtml = '';
  if (q.image_path) {
    mediaHtml += `<div class="q-media"><img src="${escapeHtml(q.image_path)}" alt="${escapeHtml(q.title)}" onclick="openLightbox('${escapeHtml(q.image_path)}')" /></div>`;
  }
  if (q.video_path) {
    mediaHtml += `<div class="q-media"><video controls preload="metadata" style="max-width:100%;max-height:360px;border-radius:8px;background:#000;" src="${escapeHtml(q.video_path)}"></video></div>`;
  }
  if (q.passage_audio_path && q.passage_audio_path !== q.audio_path) {
    mediaHtml += `<div class="q-media"><div style="font-size:0.78rem;color:#fbbf24;margin-bottom:4px;">🎧 صوت اصلی مکالمه (Original Conversation Audio):</div><audio controls src="${escapeHtml(q.passage_audio_path)}"></audio></div>`;
    if (q.audio_path) {
      mediaHtml += `<div class="q-media"><div style="font-size:0.78rem;color:#93c5fd;margin-bottom:4px;">🗣️ صوت صورت سوال (Question Audio):</div><audio controls src="${escapeHtml(q.audio_path)}"></audio></div>`;
    }
  } else if (q.audio_path || q.passage_audio_path) {
    const aSrc = q.audio_path || q.passage_audio_path;
    mediaHtml += `<div class="q-media"><audio controls src="${escapeHtml(aSrc)}"></audio></div>`;
  }

  let optionsHtml = '';
  if (q.options && Array.isArray(q.options) && q.options.length) {
    const hasImgOptions = q.options.some(o => o && typeof o === 'object' && (o.image_path || o.image_source_url));
    if (hasImgOptions) {
      const cards = q.options.map((o, idx) => {
        const imgSrc = o.image_path || o.image_source_url || '';
        const lbl = o.label || o.text || `Option ${idx + 1}`;
        return `<div style="background:rgba(15,23,42,0.55);border:1px solid var(--border);border-radius:8px;padding:8px;text-align:center;">
          ${imgSrc ? `<img src="${escapeHtml(imgSrc)}" alt="${escapeHtml(lbl)}" style="max-width:160px;max-height:130px;border-radius:6px;cursor:pointer;display:block;margin:0 auto 6px;" onclick="openLightbox('${escapeHtml(imgSrc)}')" />` : ''}
          <div style="font-size:0.78rem;color:#e2e8f0;">${escapeHtml(lbl)}</div>
        </div>`;
      }).join('');
      optionsHtml = `<div class="q-prompt ltr" style="border-style:dashed;font-size:0.83rem;"><strong>Image Options:</strong><div style="display:flex;flex-wrap:wrap;gap:10px;margin-top:8px;">${cards}</div></div>`;
    } else {
      const formatted = q.options.map(o => typeof o === 'string' ? o : JSON.stringify(o)).join('\n');
      optionsHtml = `<div class="q-prompt ltr" style="border-style:dashed;font-size:0.83rem;"><strong>Options / Choices:</strong>\n${escapeHtml(formatted)}</div>`;
    }
  }

  const isCelpipListening = q.exam_type === 'celpip' && q.skill === 'listening';
  let qTranscriptHtml = '';
  if (q.question_transcript) {
    qTranscriptHtml = isCelpipListening
      ? `<details style="font-size:0.82rem;color:#93c5fd;margin-bottom:8px;"><summary style="cursor:pointer;">👁️ نمایش متن سوال صوتی (در آزمون واقعی فقط صوتی است)</summary><div class="ltr" style="margin-top:6px;padding:8px;background:rgba(15,23,42,0.5);border-radius:6px;color:#cbd5e1;">${escapeHtml(q.question_transcript)}</div></details>`
      : `<div style="font-size:0.82rem;color:#93c5fd;margin-bottom:8px;" class="ltr"><strong>Question Transcript:</strong> ${escapeHtml(q.question_transcript)}</div>`;
  }

  let transcriptHtml = '';
  if (q.transcript) {
    transcriptHtml = isCelpipListening
      ? `<details style="font-size:0.82rem;color:#cbd5e1;margin-bottom:8px;"><summary style="cursor:pointer;">📄 نمایش متن مکالمه / Transcript</summary><div class="ltr" style="margin-top:6px;padding:8px;background:rgba(15,23,42,0.5);border-radius:6px;">${escapeHtml(q.transcript)}</div></details>`
      : `<div style="font-size:0.82rem;color:#cbd5e1;margin-bottom:8px;" class="ltr"><strong>Transcript:</strong> ${escapeHtml(q.transcript)}</div>`;
  }

  let answerHtml = q.answer_key
    ? `<div style="font-size:0.82rem;color:#6ee7b7;margin-bottom:8px;" class="ltr"><strong>Answer / Model Key:</strong> ${escapeHtml(typeof q.answer_key === 'string' ? q.answer_key : JSON.stringify(q.answer_key))}</div>`
    : '';

  return `
    <div class="q-card">
      <div class="q-header">
        <div class="q-title-wrap">
          <input type="checkbox" ${checked} style="width:16px;height:16px;" onchange="toggleSelect(${q.id}, this.checked)" />
          <span class="q-title">#${q.id} — ${escapeHtml(q.title)}</span>
        </div>
        <div style="display:flex;gap:6px;">
          <button class="btn btn-sm" onclick="openEditModal(${q.id})">✏️ ویرایش و دسته‌بندی</button>
          <button class="btn btn-danger btn-sm" onclick="removeQuestion(${q.id})">🗑️ حذف</button>
        </div>
      </div>

      <div class="q-meta">
        <span class="badge badge-${q.skill}">[${sec.short_code}] ${sec.name_fa}</span>
        <span class="badge badge-${q.difficulty}">سختی: ${FA_LABELS.difficulty[q.difficulty] || q.difficulty}</span>
        <span class="badge badge-high">احتمال: ${FA_LABELS.probability[q.exam_probability] || q.exam_probability}</span>
        <span class="badge badge-muted">تکرار قبلی: ${FA_LABELS.frequency[q.frequency_tier] || q.frequency_tier}${q.historical_count ? ` (${q.historical_count} بار)` : ''}</span>
        <span class="badge ${q.validity === 'official_verified' ? 'badge-official' : 'badge-muted'}">${FA_LABELS.validity[q.validity] || q.validity} (${q.validity_score}%)</span>
        <span class="badge badge-muted">${FA_LABELS.media[q.media_type] || q.media_type}</span>
        ${mockBadges}
      </div>

      ${mediaHtml}
      ${q.prompt_text ? `<div class="q-prompt ltr">${escapeHtml(q.prompt_text)}</div>` : ''}
      ${optionsHtml}
      ${qTranscriptHtml}
      ${transcriptHtml}
      ${answerHtml}

      <div class="q-footer">
        <span>منبع: <strong>${escapeHtml(q.source_name)}</strong> ${q.source_url ? `— <a href="${escapeHtml(q.source_url)}" target="_blank" style="color:#818cf8;">لینک منبع</a>` : ''}</span>
        <span>آخرین بروزرسانی: ${new Date(q.updated_at).toLocaleString('fa-IR')}</span>
      </div>
    </div>`;
}

function toggleSelect(id, isChecked) {
  if (isChecked) SELECTED_IDS.add(id);
  else SELECTED_IDS.delete(id);
  updateBulkBar();
}

function clearSelection() {
  SELECTED_IDS.clear();
  updateBulkBar();
  loadQuestions(CURRENT_PAGE);
}

function updateBulkBar() {
  const bar = document.getElementById('bulk-bar');
  document.getElementById('bulk-count').textContent = SELECTED_IDS.size;
  bar.classList.toggle('hidden', SELECTED_IDS.size === 0);
}

async function applyBulkCategorize() {
  if (!SELECTED_IDS.size) return;
  const payload = { question_ids: Array.from(SELECTED_IDS) };
  const sec = document.getElementById('bulk-section').value;
  const diff = document.getElementById('bulk-difficulty').value;
  const prob = document.getElementById('bulk-probability').value;
  const val = document.getElementById('bulk-validity').value;
  if (sec) payload.section = sec;
  if (diff) payload.difficulty = diff;
  if (prob) payload.exam_probability = prob;
  if (val) {
    payload.validity = val;
    if (val === 'official_verified') payload.appeared_in_official_exam = true;
  }

  const res = await api('/api/questions/bulk-categorize', { method: 'POST', body: JSON.stringify(payload) });
  showToast(`دسته‌بندی ${res.updated_count} سوال با موفقیت بروزرسانی شد.`);
  SELECTED_IDS.clear();
  updateBulkBar();
  loadQuestions(CURRENT_PAGE);
  loadOverview();
}

async function openEditModal(id) {
  const q = await api(`/api/questions/${id}`);
  document.getElementById('modal-title').textContent = `ویرایش و دسته‌بندی سوال #${q.id}`;
  document.getElementById('m-id').value = q.id;
  document.getElementById('m-title').value = q.title || '';
  document.getElementById('m-section').value = q.section;
  document.getElementById('m-media-type').value = q.media_type || 'text';
  document.getElementById('m-difficulty').value = q.difficulty || 'medium';
  document.getElementById('m-probability').value = q.exam_probability || 'medium';
  document.getElementById('m-frequency').value = q.frequency_tier || 'unknown';
  document.getElementById('m-hist-count').value = q.historical_count || 0;
  document.getElementById('m-validity').value = q.validity || 'high_standard';
  document.getElementById('m-validity-score').value = q.validity_score || 80;
  document.getElementById('m-official').checked = !!q.appeared_in_official_exam;
  document.getElementById('m-prompt').value = q.prompt_text || '';
  document.getElementById('m-transcript').value = q.transcript || '';
  document.getElementById('m-answer').value = q.answer_key ? (typeof q.answer_key === 'string' ? q.answer_key : JSON.stringify(q.answer_key)) : '';
  document.getElementById('question-modal').classList.remove('hidden');
}

function openAddQuestionModal() {
  document.getElementById('modal-title').textContent = `افزودن سوال جدید (${TAXONOMY.exam.name_en})`;
  document.getElementById('m-id').value = '';
  document.getElementById('m-title').value = '';
  const firstSec = Object.keys(TAXONOMY.sections)[0] || 'read_aloud';
  document.getElementById('m-section').value = firstSec;
  document.getElementById('m-media-type').value = 'text';
  document.getElementById('m-difficulty').value = 'medium';
  document.getElementById('m-probability').value = 'high';
  document.getElementById('m-frequency').value = 'unknown';
  document.getElementById('m-hist-count').value = 0;
  document.getElementById('m-validity').value = 'high_standard';
  document.getElementById('m-validity-score').value = 85;
  document.getElementById('m-official').checked = false;
  document.getElementById('m-prompt').value = '';
  document.getElementById('m-transcript').value = '';
  document.getElementById('m-answer').value = '';
  document.getElementById('question-modal').classList.remove('hidden');
}

function closeQuestionModal() {
  document.getElementById('question-modal').classList.add('hidden');
}

async function saveQuestionModal() {
  const id = document.getElementById('m-id').value;
  const section = document.getElementById('m-section').value;
  const skill = TAXONOMY.sections[section]?.skill || 'speaking';
  let ansVal = document.getElementById('m-answer').value.trim();
  let parsedAns = ansVal || null;
  if (ansVal && (ansVal.startsWith('[') || ansVal.startsWith('{'))) {
    try { parsedAns = JSON.parse(ansVal); } catch {}
  }

  const payload = {
    exam_type: CURRENT_EXAM,
    title: document.getElementById('m-title').value.trim() || `Untitled ${TAXONOMY.exam.name_en} Question`,
    skill,
    section,
    media_type: document.getElementById('m-media-type').value,
    difficulty: document.getElementById('m-difficulty').value,
    exam_probability: document.getElementById('m-probability').value,
    frequency_tier: document.getElementById('m-frequency').value,
    historical_count: parseInt(document.getElementById('m-hist-count').value || '0', 10),
    validity: document.getElementById('m-validity').value,
    validity_score: parseInt(document.getElementById('m-validity-score').value || '80', 10),
    appeared_in_official_exam: document.getElementById('m-official').checked,
    prompt_text: document.getElementById('m-prompt').value,
    transcript: document.getElementById('m-transcript').value.trim() || null,
    answer_key: parsedAns,
  };

  if (id) {
    await api(`/api/questions/${id}`, { method: 'PATCH', body: JSON.stringify(payload) });
    showToast(`سوال #${id} با موفقیت ویرایش و ذخیره شد.`);
  } else {
    const res = await api('/api/questions', { method: 'POST', body: JSON.stringify(payload) });
    showToast(res.is_new ? `سوال جدید #${res.id} ثبت شد.` : `این سوال تکراری بود و با سوال #${res.id} ادغام شد.`);
  }
  closeQuestionModal();
  loadQuestions(CURRENT_PAGE);
  loadOverview();
}

async function removeQuestion(id) {
  if (!confirm(`آیا از حذف سوال #${id} مطمئن هستید؟`)) return;
  await api(`/api/questions/${id}`, { method: 'DELETE' });
  showToast(`سوال #${id} حذف شد.`);
  loadQuestions(CURRENT_PAGE);
  loadOverview();
}

// --- MOCK TESTS ---
async function loadMockTests() {
  const data = await api(`/api/mock-tests?exam_type=${encodeURIComponent(CURRENT_EXAM)}`);
  const container = document.getElementById('mock-list');
  document.getElementById('mock-detail').classList.add('hidden');
  if (!data.items.length) {
    container.innerHTML = `<div class="panel" style="text-align:center;color:var(--muted);">هنوز آزمون ماکی ثبت نشده است. از بخش کراولر بانک استاندارد را همگام‌سازی کنید یا وبسایت‌ها را کراول کنید.</div>`;
    return;
  }

  container.innerHTML = data.items.map(m => {
    const sb = m.skill_breakdown || {};
    return `
      <div class="q-card">
        <div class="q-header">
          <div>
            <div class="q-title">📝 ${escapeHtml(m.title)}</div>
            <div style="font-size:0.82rem;color:var(--muted);margin-top:4px;">${escapeHtml(m.description || '')}</div>
          </div>
          <div style="display:flex;gap:8px;">
            <button class="btn btn-primary btn-sm" onclick="viewMockDetail(${m.id})">مشاهده سوالات آزمون (${m.question_count})</button>
            <button class="btn btn-danger btn-sm" onclick="removeMockTest(${m.id})">🗑️ حذف ماک</button>
          </div>
        </div>
        <div class="q-meta">
          ${m.is_official ? '<span class="badge badge-official">✓ فرمت رسمی پیرسون</span>' : '<span class="badge badge-muted">آزمون تمرینی / پیش‌بینی</span>'}
          <span class="badge badge-speaking">Speaking: ${sb.speaking || 0}</span>
          <span class="badge badge-writing">Writing: ${sb.writing || 0}</span>
          <span class="badge badge-reading">Reading: ${sb.reading || 0}</span>
          <span class="badge badge-listening">Listening: ${sb.listening || 0}</span>
          <span class="badge badge-muted">مدت: ${m.duration_minutes} دقیقه</span>
        </div>
      </div>`;
  }).join('');
}

async function viewMockDetail(id) {
  const m = await api(`/api/mock-tests/${id}`);
  const box = document.getElementById('mock-detail');
  box.classList.remove('hidden');
  box.innerHTML = `
    <div class="panel-title">
      <span>جزئیات آزمون ماک: ${escapeHtml(m.title)} (${m.question_count} سوال)</span>
      <button class="btn btn-sm" onclick="document.getElementById('mock-detail').classList.add('hidden')">بستن</button>
    </div>
    <div class="question-list">${m.questions.map(q => renderQuestionCard(q)).join('')}</div>
  `;
  box.scrollIntoView({ behavior: 'smooth' });
}

async function removeMockTest(id) {
  if (!confirm('آیا این آزمون ماک حذف شود؟ (سوالات در بانک بخش‌های مربوطه باقی می‌مانند)')) return;
  await api(`/api/mock-tests/${id}`, { method: 'DELETE' });
  showToast('آزمون ماک حذف شد.');
  loadMockTests();
  loadOverview();
}

// --- CRAWLER ---
async function loadCrawlerView() {
  const [srcData, jobsData] = await Promise.all([api(`/api/crawler/sources?exam_type=${encodeURIComponent(CURRENT_EXAM)}`), api('/api/crawler/jobs')]);
  document.getElementById('sources-tbody').innerHTML = srcData.items.map(s => `
    <tr>
      <td><input type="checkbox" class="src-chk" value="${escapeHtml(s.id)}" checked style="width:16px;height:16px;" /></td>
      <td><strong>${escapeHtml(s.name)}</strong> ${s.is_official ? '<span class="badge badge-official">رسمی</span>' : ''}</td>
      <td class="ltr"><a href="${escapeHtml(s.url)}" target="_blank" style="color:#818cf8;">${escapeHtml(s.url)}</a></td>
      <td><span class="badge badge-muted">${escapeHtml(s.source_type)}</span></td>
      <td>${s.questions_found}</td>
      <td class="ltr" style="font-size:0.78rem;color:var(--muted);">${escapeHtml(s.last_status || '—')}</td>
    </tr>
  `).join('');

  const jobsEl = document.getElementById('crawl-jobs-list');
  if (!jobsData.items.length) {
    jobsEl.innerHTML = `<div style="color:var(--muted);font-size:0.85rem;">هنوز هیچ کراولی اجرا نشده است.</div>`;
  } else {
    jobsEl.innerHTML = jobsData.items.map(j => `
      <div class="q-card" style="margin-bottom:10px;">
        <div class="q-header">
          <strong>اجرای #${j.id} — وضعیت: ${escapeHtml(j.status)}</strong>
          <span style="font-size:0.78rem;color:var(--muted);">${new Date(j.started_at).toLocaleString('fa-IR')}</span>
        </div>
        <div class="q-meta">
          <span class="badge badge-high">منابع: ${j.sources_processed}</span>
          <span class="badge badge-muted">صفحات: ${j.pages_fetched}</span>
          <span class="badge badge-official">سوالات جدید: ${j.questions_added}</span>
          <span class="badge badge-medium">تکراری ردشده: ${j.duplicates_skipped}</span>
          <span class="badge badge-speaking">ماک جدید: ${j.mock_tests_added}</span>
          <span class="badge badge-writing">رسانه دانلودشده: ${j.media_downloaded}</span>
        </div>
        <details style="font-size:0.78rem;color:var(--muted);">
          <summary style="cursor:pointer;">مشاهده جزئیات لینک‌های بررسی‌شده (${j.logs.length})</summary>
          <div class="ltr" style="margin-top:8px;max-height:180px;overflow:auto;">
            ${j.logs.map(l => `<div>• [${escapeHtml(l.source)}] ${escapeHtml(l.url)} → <strong>${escapeHtml(l.status)}</strong></div>`).join('')}
          </div>
        </details>
      </div>
    `).join('');
  }
}

function toggleAllSources(checked) {
  document.querySelectorAll('.src-chk').forEach(c => (c.checked = checked));
}

async function addCustomSource() {
  const name = document.getElementById('new-src-name').value.trim();
  const url = document.getElementById('new-src-url').value.trim();
  const source_type = document.getElementById('new-src-type').value;
  if (!name || !url) return showToast('لطفاً نام و آدرس منبع را وارد کنید.');
  await api('/api/crawler/sources', {
    method: 'POST',
    body: JSON.stringify({ exam_type: CURRENT_EXAM, name, url, source_type, is_official: source_type === 'official' }),
  });
  document.getElementById('new-src-name').value = '';
  document.getElementById('new-src-url').value = '';
  showToast('منبع جدید اضافه شد.');
  loadCrawlerView();
}

async function runSelectedCrawl() {
  const ids = Array.from(document.querySelectorAll('.src-chk:checked')).map(c => c.value);
  if (!ids.length) return showToast('حداقل یک منبع را انتخاب کنید.');
  const btn = document.getElementById('btn-run-crawl');
  btn.disabled = true;
  btn.textContent = '⏳ در حال کراول وبسایت‌ها...';
  try {
    const perSec = parseInt(document.getElementById('crawl-per-section')?.value ?? '100', 10);
    const res = await api('/api/crawler/run', {
      method: 'POST',
      body: JSON.stringify({
        source_ids: ids,
        download_media: true,
        max_pages_per_source: 4,
        per_section_limit: isNaN(perSec) ? 100 : perSec,
      }),
    });
    showToast(`کراول تمام شد! ${res.questions_added} سوال جدید، ${res.duplicates_skipped} تکراری ردشد، ${res.media_downloaded} رسانه ذخیره شد.`);
    loadCrawlerView();
    loadOverview();
  } catch (e) {
    showToast(`خطا در کراول: ${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = '🚀 شروع کراول زنده منابع انتخابی';
  }
}

async function seedStandardBank() {
  const res = await api('/api/crawler/seed-standard-bank', { method: 'POST' });
  showToast(`بانک استاندارد همگام‌سازی شد: ${res.questions_added} سوال جدید، ${res.duplicates_skipped} تکراری ردشد، ${res.mock_tests_added} آزمون ماک.`);
  loadOverview();
  loadCrawlerView();
}

async function purgeNonStandard() {
  try {
    const res = await api(`/api/crawler/purge-non-standard?exam_type=${encodeURIComponent(CURRENT_EXAM)}`, { method: 'POST' });
    showToast(`ممیزی استاندارد (${TAXONOMY.exam.name_en}) انجام شد: ${res.removed} مورد غیراستاندارد حذف و ${res.kept} سوال استاندارد حفظ شد.`);
    loadOverview();
    loadQuestions(1);
  } catch (e) {
    showToast(`خطا در پاکسازی: ${e.message}`);
  }
}

function openLightbox(src) {
  document.getElementById('lightbox-img').src = src;
  document.getElementById('lightbox').classList.remove('hidden');
}

// --- SMART SCREENSHOT & CLIPBOARD CAPTURE WATCHER ---

async function refreshCaptureStatus() {
  try {
    const st = await api('/api/capture/status');
    const topBtn = document.getElementById('btn-capture-toggle');
    const panelBtn = document.getElementById('btn-capture-panel-toggle');
    const statusEl = document.getElementById('capture-live-status');
    const eventsEl = document.getElementById('capture-events');
    const hintSel = document.getElementById('capture-section-hint');

    if (hintSel && st.section_hint && hintSel.value !== st.section_hint) {
      hintSel.value = st.section_hint;
    }

    if (st.active) {
      topBtn.textContent = '🔴 شکارچی اسکرین‌شات: فعال';
      topBtn.classList.add('btn-danger');
      panelBtn.textContent = '⏹️ توقف رصد خودکار';
      panelBtn.classList.remove('btn-primary');
      panelBtn.classList.add('btn-danger');
      statusEl.innerHTML = `<span style="color:#34d399;font-weight:600;">● فعال و در حال رصد کلیپ‌بورد</span> — پردازش‌شده: <strong>${st.stats.captured}</strong> | ذخیره جدید: <strong style="color:#34d399">${st.stats.added}</strong> | تکراری: <strong style="color:#fbbf24">${st.stats.duplicates}</strong> | ردشده (غیراستاندارد): <strong style="color:#f87171">${st.stats.rejected}</strong>`;
    } else {
      topBtn.textContent = '📸 شکارچی اسکرین‌شات: خاموش';
      topBtn.classList.remove('btn-danger');
      panelBtn.textContent = '▶️ فعال‌سازی رصد خودکار';
      panelBtn.classList.remove('btn-danger');
      panelBtn.classList.add('btn-primary');
      statusEl.textContent = `وضعیت: غیرفعال (ذخیره جدید: ${st.stats.added} | تکراری: ${st.stats.duplicates} | ردشده: ${st.stats.rejected})`;
    }

    if (st.events && st.events.length) {
      if (st.events.length > LAST_CAPTURE_EVENT_COUNT && LAST_CAPTURE_EVENT_COUNT > 0) {
        const newest = st.events[0];
        if (newest.status === 'added') {
          showToast(`✅ سوال جدید ذخیره شد [${newest.section}]: ${newest.title}`);
          loadOverview();
        } else if (newest.status === 'duplicate') {
          showToast(`♻️ سوال تکراری نادیده گرفته شد [${newest.section}]`);
        } else {
          showToast(`⚠️ رد شد (${newest.detail})`);
        }
      }
      LAST_CAPTURE_EVENT_COUNT = st.events.length;
      eventsEl.innerHTML = st.events.slice(0, 6).map(ev => {
        const badge = ev.status === 'added'
          ? '<span class="badge" style="background:#065f46;color:#a7f3d0;">✅ ذخیره شد</span>'
          : ev.status === 'duplicate'
          ? '<span class="badge" style="background:#78350f;color:#fde68a;">♻️ تکراری</span>'
          : '<span class="badge" style="background:#7f1d1d;color:#fecaca;">⚠️ رد شد</span>';
        const kindIcon = ev.kind === 'screenshot' ? '🖼️' : '📋';
        return `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 10px;background:rgba(15,23,42,0.45);border-radius:8px;font-size:0.8rem;">
          <span>${kindIcon} ${badge} <strong>[${escapeHtml(ev.section)}]</strong> ${escapeHtml(ev.title)}</span>
          <span style="color:var(--muted);font-size:0.75rem;">${escapeHtml(ev.detail)} • ${ev.time}</span>
        </div>`;
      }).join('');
    } else {
      LAST_CAPTURE_EVENT_COUNT = 0;
      eventsEl.innerHTML = '';
    }

    if (st.active && !CAPTURE_POLL_TIMER) {
      CAPTURE_POLL_TIMER = setInterval(refreshCaptureStatus, 1800);
    } else if (!st.active && CAPTURE_POLL_TIMER) {
      clearInterval(CAPTURE_POLL_TIMER);
      CAPTURE_POLL_TIMER = null;
    }
  } catch (e) {
    // ignore transient poll errors
  }
}

async function toggleCaptureWatcher() {
  const st = await api('/api/capture/status');
  const hint = document.getElementById('capture-section-hint').value || 'auto';
  if (st.active) {
    await api('/api/capture/stop', { method: 'POST' });
    showToast('⏹️ رصد خودکار اسکرین‌شات و کلیپ‌بورد متوقف شد.');
  } else {
    await api(`/api/capture/start?section_hint=${encodeURIComponent(hint)}&exam_type=${encodeURIComponent(CURRENT_EXAM)}`, { method: 'POST' });
    showToast(`🔴 رصد خودکار برای ${TAXONOMY.exam.name_en} فعال شد! حالا در هر صفحه اسکرین‌شات بگیرید یا متن کپی کنید.`);
  }
  await refreshCaptureStatus();
}

async function onCaptureSectionChange() {
  const hint = document.getElementById('capture-section-hint').value || 'auto';
  await api(`/api/capture/section?section_hint=${encodeURIComponent(hint)}&exam_type=${encodeURIComponent(CURRENT_EXAM)}`, { method: 'POST' });
}

async function loadExamTaxonomy(examType) {
  CURRENT_EXAM = examType || 'pte_core';
  TAXONOMY = await api(`/api/taxonomy?exam_type=${encodeURIComponent(CURRENT_EXAM)}`);
  const fSkill = document.getElementById('f-skill');
  fSkill.innerHTML = '<option value="">همه مهارت‌ها (۴ مهارت)</option>';
  for (const sk of TAXONOMY.skills) {
    const opt = document.createElement('option');
    opt.value = sk.code;
    opt.textContent = `${sk.name_fa} (${sk.name_en})`;
    fSkill.appendChild(opt);
  }
  populateSectionSelect('f-section', '', true);
  populateSectionSelect('m-section', '', false);
  populateSectionSelect('bulk-section', '', false);
  populateSectionSelect('capture-section-hint', '', false);
  document.getElementById('capture-section-hint').insertAdjacentHTML('afterbegin', '<option value="auto">🤖 تشخیص خودکار تسک (پیشنهادی)</option>');
  document.getElementById('capture-section-hint').value = 'auto';
  document.getElementById('bulk-section').insertAdjacentHTML('afterbegin', '<option value="">تغییر بخش...</option>');
  document.getElementById('bulk-section').value = '';
}

async function switchExam(examType) {
  await loadExamTaxonomy(examType);
  await api(`/api/capture/section?section_hint=auto&exam_type=${encodeURIComponent(CURRENT_EXAM)}`, { method: 'POST' });
  await loadOverview();
  const activeView = document.querySelector('.sidebar .nav-btn[data-view].active')?.dataset.view;
  if (activeView === 'questions') await loadQuestions(1);
  if (activeView === 'mocks') await loadMockTests();
  if (activeView === 'crawler') await loadCrawlerView();
  showToast(`آزمون فعال به ${TAXONOMY.exam.name_en} تغییر یافت.`);
}

// --- INIT ---
async function init() {
  await loadExamTaxonomy('pte_core');

  document.querySelectorAll('.sidebar .nav-btn[data-view]').forEach(btn => {
    btn.addEventListener('click', () => switchView(btn.dataset.view));
  });

  await loadOverview();
  await refreshCaptureStatus();
}

init();
