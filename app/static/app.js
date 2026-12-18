const $ = (id) => document.getElementById(id);

const COMMON_LANG = {
  Chinese: '中文', English: '英语', Japanese: '日语', Korean: '韩语',
  Cantonese: '粤语', French: '法语', German: '德语', Spanish: '西班牙语',
};

const state = {
  presets: [],
  options: {
    languages: ['Auto'],
    design_categories: [],
    prompt_tags: [],
    multi_speaker_example: '',
    traits: [],
  },
  selected: null,
  userVoices: [],
  status: { running: false, generating: false, device: 'mps' },
  tab: 'preset',
  presetPage: 1,
  presetPageSize: 12,
  refAudio: null,
  svIcon: null,
  deferredPrompt: null,
  busy: false,
  wave: { peaks: [], duration: 0, ctx: null },
  // 资源管理
  outputs: [],
  resourcePage: 1,
  resourcePageSize: 10,
  resourcePeaks: {},
  resourceRates: {},
  resourceAudio: {},
  // 在线录音
  recorder: null,
  recordStream: null,
  recordChunks: [],
  recordTimer: null,
  recordSeconds: 0,
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  let data = {};
  try { data = await response.json(); } catch { /* empty */ }
  if (!response.ok) throw new Error(data.detail || `请求失败（${response.status}）`);
  return data;
}

function setStatus(message, isError = false) {
  const el = $('status-text');
  el.textContent = message;
  el.classList.toggle('error', isError);
}

function updateEngineUI() {
  const busy = state.busy || state.status.generating;
  $('engine-dot').classList.toggle('on', state.status.running);
  $('engine-label').textContent = state.status.running
    ? `引擎运行中 · ${state.status.device || 'mps'}` : '引擎待命';
  $('btn-generate').disabled = busy;
  if (!state.busy) {
    setStatus(state.status.running ? '引擎已就绪，可以生成。' : '引擎待命，生成时会自动加载模型。');
  }
}

async function refreshStatus() {
  try {
    state.status = await api('/api/status');
    updateEngineUI();
  } catch (err) {
    setStatus(`状态获取失败：${err.message}`, true);
  }
}

async function startEngine() {
  setStatus('正在加载模型，约需 10–30 秒……');
  state.status = await api('/api/start', { method: 'POST' });
  updateEngineUI();
}

function populateSelect(id, values, includeAll = false) {
  const el = $(id);
  el.innerHTML = '';
  if (includeAll) {
    const opt = document.createElement('option');
    opt.textContent = '全部';
    opt.value = '全部';
    el.appendChild(opt);
  }
  values.forEach((value) => {
    const opt = document.createElement('option');
    opt.textContent = value;
    opt.value = value;
    el.appendChild(opt);
  });
}

function renderTraitOptions() {
  const traits = state.options.traits || [];
  // 筛选器下拉（保留“全部”）
  const selected = $('filter-trait').value || '全部';
  populateSelect('filter-trait', traits, true);
  $('filter-trait').value = traits.includes(selected) ? selected : '全部';
  // 保存弹窗的多选 chip（保留已选中项）
  const chosen = new Set(
    Array.from(document.querySelectorAll('#sv-traits .trait-opt.on')).map((b) => b.dataset.v)
  );
  const wrap = $('sv-traits');
  wrap.innerHTML = '';
  traits.forEach((t) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'trait-opt' + (chosen.has(t) ? ' on' : '');
    b.dataset.v = t;
    b.textContent = t;
    wrap.appendChild(b);
  });
}

function checkTraitName(v) {
  if (!v) return '请输入特质名称。';
  if (/\s/.test(v)) return '特质名称不能有空格。';
  if (!/^[\u4e00-\u9fa5A-Za-z]+$/.test(v)) return '特质名称仅支持中文或英文字母。';
  let units = 0;
  for (const ch of v) units += /[\u4e00-\u9fa5]/.test(ch) ? 2 : 1;
  if (units > 12) return '特质最多 6 个汉字或 12 个英文字母。';
  return '';
}

async function addCustomTrait() {
  const input = $('trait-new-name');
  const errEl = $('trait-new-err');
  const v = input.value.trim();
  const err = checkTraitName(v);
  if (err) {
    errEl.textContent = err;
    errEl.hidden = false;
    input.classList.add('invalid');
    input.focus();
    return;
  }
  const current = state.options.traits || [];
  if (current.includes(v)) {
    errEl.textContent = '这个特质已存在，已为你选中。';
    errEl.hidden = false;
    const existing = Array.from(document.querySelectorAll('#sv-traits .trait-opt'))
      .find((b) => b.dataset.v === v);
    if (existing) existing.classList.add('on');
    input.value = '';
    input.classList.remove('invalid');
    input.focus();
    return;
  }
  try {
    const res = await api('/api/traits', {
      method: 'POST', body: JSON.stringify({ trait: v }),
    });
    state.options.traits = res.traits;
    renderTraitOptions();
    // 新增的特质自动选中
    const added = Array.from(document.querySelectorAll('#sv-traits .trait-opt'))
      .find((b) => b.dataset.v === res.trait);
    if (added) added.classList.add('on');
    input.value = '';
    input.classList.remove('invalid');
    errEl.hidden = true;
    $('trait-add-form').hidden = true;
    setStatus(`已新增特质「${res.trait}」。`);
  } catch (e) {
    errEl.textContent = e.message;
    errEl.hidden = false;
  }
}

function toggleTraitForm(show) {
  $('trait-add-form').hidden = !show;
  $('trait-new-err').hidden = true;
  $('trait-new-name').classList.remove('invalid');
  if (show) $('trait-new-name').focus();
}

async function loadOptions() {
  state.options = await api('/api/options');
  const langs = state.options.languages || ['Auto'];
  populateSelect('filter-language', langs, true);
  $('filter-language').value = '全部';
  populateSelect('design-language', langs);
  $('design-language').value = 'Auto';

  const zhDialects = (state.options.dialects || []).map((d) => d.split(' / ').pop().trim());
  const dialectOptions = ['普通话', '粤语', ...zhDialects];
  populateSelect('filter-dialect', dialectOptions, true);
  $('filter-dialect').value = '全部';

  // 保存弹窗里的语言 / 方言下拉（语言不含 Auto）
  const saveLangs = langs.filter((l) => l !== 'Auto' && l !== '全部');
  populateSelect('sv-language', saveLangs);
  if (saveLangs.includes('中文')) $('sv-language').value = '中文';
  populateSelect('sv-dialect', dialectOptions);
  $('sv-dialect').value = '普通话';

  renderTraitOptions();
  renderDesignCategories();
  renderTagHelpers();
}

function allPresets() {
  return [...state.userVoices, ...state.presets];
}

async function loadPresets() {
  const [builtin, user] = await Promise.all([
    api('/api/presets'),
    api('/api/voices').catch(() => ({ voices: [] })),
  ]);
  state.presets = builtin;
  state.userVoices = user.voices || [];
  renderPresets();
}

function showConfirm(title, desc) {
  return new Promise((resolve) => {
    const modal = $('confirm-modal');
    $('confirm-title').textContent = title;
    $('confirm-desc').textContent = desc;
    modal.hidden = false;
    const cleanup = (result) => {
      modal.hidden = true;
      $('confirm-ok').removeEventListener('click', onOk);
      $('confirm-cancel').removeEventListener('click', onCancel);
      modal.removeEventListener('click', onMask);
      resolve(result);
    };
    const onOk = () => cleanup(true);
    const onCancel = () => cleanup(false);
    const onMask = (event) => { if (event.target === modal) cleanup(false); };
    $('confirm-ok').addEventListener('click', onOk);
    $('confirm-cancel').addEventListener('click', onCancel);
    modal.addEventListener('click', onMask);
  });
}

async function deleteVoice(id, name) {
  const ok = await showConfirm('删除音色', `确定删除「${name}」吗？删除后无法恢复。`);
  if (!ok) return;
  try {
    await api(`/api/voices/${encodeURIComponent(id)}`, { method: 'DELETE' });
    if (state.selected && state.selected.id === id) state.selected = null;
    await loadPresets();
    updateContext();
    setStatus('音色已删除。');
  } catch (err) {
    setStatus(err.message, true);
  }
}

function setIconPreview(dataUrl) {
  state.svIcon = dataUrl || null;
  const box = $('sv-icon-preview');
  if (dataUrl) {
    box.innerHTML = `<img src="${dataUrl}" alt="图标预览">`;
    $('sv-icon-clear').hidden = false;
  } else {
    box.innerHTML = '<svg class="icon"><use href="#i-upload"/></svg>';
    $('sv-icon-clear').hidden = true;
  }
}

function openSaveVoiceModal() {
  if (!state.refAudio) return setStatus('请先上传参考音频。', true);
  const refText = $('ref-text').value.trim();
  if (!refText) return setStatus('请填写参考音频文字。', true);
  $('save-voice-modal').hidden = false;
  $('sv-name').value = '';
  $('sv-name').classList.remove('invalid');
  $('sv-name-err').textContent = '';
  $('sv-preview').value = '';
  $('sv-icon-file').value = '';
  setIconPreview(null);
  document.querySelectorAll('.trait-opt').forEach((b) => b.classList.remove('on'));
  $('trait-new-name').value = '';
  $('trait-new-name').classList.remove('invalid');
  $('trait-new-err').hidden = true;
  $('trait-add-form').hidden = true;
  $('sv-name').focus();
}

function closeSaveVoiceModal() {
  $('save-voice-modal').hidden = true;
}

function checkVoiceName(name) {
  if (!name) return '请输入音色名称。';
  if (!/^[\u4e00-\u9fa5A-Za-z0-9]+$/.test(name)) {
    return '名称仅支持中文、英文和数字。';
  }
  let units = 0;
  for (const ch of name) {
    units += /[\u4e00-\u9fa5]/.test(ch) ? 2 : 1;
  }
  if (units > 16) return '名称最多 8 个汉字或 16 个英文/数字字符。';
  return '';
}

function updateNameHint() {
  const name = $('sv-name').value.trim();
  const err = checkVoiceName(name);
  const hint = $('sv-name-err');
  if (!hint) return;
  hint.textContent = err;
  hint.hidden = !err;
}

async function saveVoice() {
  const name = $('sv-name').value.trim();
  const nameErr = checkVoiceName(name);
  if (nameErr) {
    updateNameHint();
    return setStatus(nameErr, true);
  }
  const traits = Array.from(document.querySelectorAll('.trait-opt.on')).map((b) => b.dataset.v);
  const payload = {
    name,
    gender: $('sv-gender').value,
    age: $('sv-age').value,
    traits,
    language: $('sv-language').value,
    dialect: $('sv-dialect').value,
    preview_text: $('sv-preview').value.trim(),
    ref_audio: state.refAudio,
    ref_text: $('ref-text').value.trim(),
    icon: state.svIcon,
  };
  const btn = $('sv-save');
  btn.disabled = true;
  setStatus('正在保存音色……');
  try {
    const saved = await api('/api/voices/save', {
      method: 'POST', body: JSON.stringify(payload),
    });
    closeSaveVoiceModal();
    await loadPresets();
    $('filter-source').value = 'user';
    state.presetPage = 1;
    renderPresets();
    selectPreset(saved);
    setStatus(`音色「${saved.name}」已保存，可在「预设生成 → 我的音色」中使用。`);
  } catch (err) {
    setStatus(err.message, true);
  } finally {
    btn.disabled = false;
  }
}

// ---------- 在线录音 ----------
function switchRefSource(src) {
  document.querySelectorAll('.src-tab').forEach((el) => el.classList.toggle('active', el.dataset.src === src));
  $('ref-upload-block').hidden = src !== 'upload';
  $('ref-record-block').hidden = src !== 'record';
  if (src !== 'record' && state.recorder && state.recorder.state === 'recording') {
    stopRecording();
  }
}

function fmtClock(seconds) {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function pickRecorderMime() {
  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
  const Ctor = window.MediaRecorder;
  if (!Ctor || !Ctor.isTypeSupported) return '';
  return candidates.find((m) => Ctor.isTypeSupported(m)) || '';
}

async function startRecording() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
    setStatus('当前浏览器或环境不支持录音，请使用上传文件方式。', true);
    return;
  }
  const btn = $('btn-record');
  btn.disabled = true;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.recordStream = stream;
    state.recordChunks = [];
    state.recordSeconds = 0;
    const mime = pickRecorderMime();
    state.recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    state.recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) state.recordChunks.push(event.data);
    };
    state.recorder.onstop = () => {
      const blob = new Blob(state.recordChunks, { type: state.recorder.mimeType || 'audio/webm' });
      const reader = new FileReader();
      reader.onload = () => {
        state.refAudio = reader.result;
        $('record-audio').src = reader.result;
        $('record-playback').hidden = false;
        $('ref-file-name').textContent = `在线录音 · ${fmtClock(state.recordSeconds)}`;
        refreshSaveButton();
        setStatus(`录音完成（${fmtClock(state.recordSeconds)}），可试听后填写参考文字。`);
      };
      reader.readAsDataURL(blob);
      if (state.recordStream) {
        state.recordStream.getTracks().forEach((t) => t.stop());
        state.recordStream = null;
      }
    };
    state.recorder.start();
    $('record-timer').hidden = false;
    $('record-timer').textContent = '00:00';
    $('record-status').textContent = '录音中……再次点击结束';
    btn.querySelector('span').textContent = '停止录音';
    btn.classList.add('recording');
    btn.closest('.record-box').classList.add('recording');
    state.recordTimer = setInterval(() => {
      state.recordSeconds += 1;
      $('record-timer').textContent = fmtClock(state.recordSeconds);
    }, 1000);
  } catch (err) {
    setStatus(`无法使用麦克风：${err.message || '未授权'}。可改用上传文件。`, true);
  } finally {
    btn.disabled = false;
  }
}

function stopRecording() {
  if (state.recordTimer) { clearInterval(state.recordTimer); state.recordTimer = null; }
  if (state.recorder && state.recorder.state === 'recording') state.recorder.stop();
  const btn = $('btn-record');
  btn.querySelector('span').textContent = '重新录音';
  btn.classList.remove('recording');
  btn.closest('.record-box').classList.remove('recording');
  $('record-status').textContent = '录音已结束，可试听或重新录制';
}

function toggleRecording() {
  if (state.recorder && state.recorder.state === 'recording') stopRecording();
  else startRecording();
}

function renderDesignCategories() {
  const wrap = $('design-categories');
  // 保留语言字段节点（含已填充的选项），渲染后插到“英文口音”前面
  const langField = $('design-language-field');
  wrap.innerHTML = '';
  (state.options.design_categories || []).forEach((cat) => {
    // 语言不再单独占一行，作为网格项插入到英文口音之前
    if (cat.key === 'accent' && langField) wrap.appendChild(langField);
    const label = document.createElement('label');
    label.className = 'field';
    const span = document.createElement('span');
    span.textContent = cat.label;
    const select = document.createElement('select');
    select.id = `design-${cat.key}`;
    ['Auto', ...cat.options].forEach((option) => {
      const opt = document.createElement('option');
      opt.textContent = option;
      opt.value = option;
      select.appendChild(opt);
    });
    select.addEventListener('change', updateInstructPreview);
    label.appendChild(span);
    label.appendChild(select);
    wrap.appendChild(label);
  });
  // 若分类里没有 accent，兜底把语言字段放回网格
  if (langField && !langField.isConnected) wrap.appendChild(langField);
  updateInstructPreview();
}

function buildDesignInstruct() {
  const selected = [];
  (state.options.design_categories || []).forEach((cat) => {
    const el = $(`design-${cat.key}`);
    if (!el || !el.value || el.value === 'Auto') return;
    const value = el.value;
    if (value.includes(' / ')) {
      const [en, zh] = value.split(' / ');
      selected.push(en.includes('Dialect') ? zh.trim() : en.trim());
    } else {
      selected.push(value);
    }
  });
  return selected.length ? selected.join(', ') : 'Auto';
}

function updateInstructPreview() {
  $('instruct-preview').textContent = buildDesignInstruct();
}

function renderTagHelpers() {
  const list = $('tag-list');
  list.innerHTML = '';
  (state.options.prompt_tags || []).forEach((item) => {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'tag-chip';
    chip.innerHTML = `<code>${item.tag}</code> ${item.label}`;
    chip.addEventListener('click', () => insertAtCursor(item.tag));
    list.appendChild(chip);
  });
  $('speaker-example').textContent = state.options.multi_speaker_example || '';
}

function insertAtCursor(text) {
  const el = $('text-input');
  const start = el.selectionStart ?? el.value.length;
  const end = el.selectionEnd ?? el.value.length;
  el.value = el.value.slice(0, start) + text + el.value.slice(end);
  const pos = start + text.length;
  el.focus();
  el.setSelectionRange(pos, pos);
}

function dialectZh(value) {
  return value.includes(' / ') ? value.split(' / ').pop().trim() : value;
}

function languageMatches(preset, filterValue) {
  if (filterValue === '全部') return true;
  const zh = COMMON_LANG[filterValue] || filterValue;
  return preset.language === zh;
}

function matches(p) {
  const source = $('filter-source').value;
  const pSource = p.source === 'user' ? 'user' : 'builtin';
  if (source !== '全部' && pSource !== source) return false;
  if ($('filter-gender').value !== '全部' && p.gender !== $('filter-gender').value) return false;
  if ($('filter-age').value !== '全部' && p.age !== $('filter-age').value) return false;
  if ($('filter-trait').value !== '全部' && !p.traits.includes($('filter-trait').value)) return false;
  if (!languageMatches(p, $('filter-language').value)) return false;
  const dialect = dialectZh($('filter-dialect').value);
  if (dialect !== '全部' && p.dialect !== dialect) return false;
  return true;
}

function renderPresets() {
  const list = allPresets().filter(matches);
  const size = state.presetPageSize;
  const pages = Math.max(1, Math.ceil(list.length / size));
  if (state.presetPage > pages) state.presetPage = pages;
  const start = (state.presetPage - 1) * size;
  const visible = list.slice(start, start + size);

  $('filter-count').textContent = `${list.length}个`;

  const grid = $('preset-grid');
  grid.innerHTML = '';
  if (!list.length) {
    grid.classList.add('is-empty');
    grid.innerHTML = `
      <div class="empty-state">
        <span class="empty-icon"><svg class="icon"><use href="#i-empty"/></svg></span>
        <div class="empty-title">没有符合条件的音色</div>
        <div class="empty-desc">试试放宽筛选</div>
      </div>`;
    renderPager(0, 0);
    return;
  }
  grid.classList.remove('is-empty');
  visible.forEach((p) => {
    const isUser = p.source === 'user';
    const card = document.createElement('div');
    card.className = 'preset-card' + (state.selected && state.selected.id === p.id ? ' selected' : '');
    if (isUser) card.classList.add('user-voice');
    card.dataset.gender = p.gender;
    const badge = isUser ? '<span class="tag tag-mine">我的音色</span>' : '';
    const delBtn = isUser
      ? '<button class="voice-del" type="button" title="删除音色"><svg class="icon"><use href="#i-trash"/></svg></button>' : '';
    const avatarHtml = p.icon_url
      ? `<img src="${p.icon_url}" alt="">` : p.name.slice(0, 1);
    card.innerHTML = `
      <button class="preview" type="button" title="试听"><svg class="icon"><use href="#i-play"/></svg></button>
      ${delBtn}
      <div class="preset-head">
        <span class="avatar">${avatarHtml}</span>
        <div>
          <div class="preset-name">${p.name}</div>
          <div class="preset-sub">${p.gender} · ${p.age} · ${p.language}${p.dialect !== '普通话' ? ' · ' + p.dialect : ''}</div>
        </div>
      </div>
      <div class="tags"><div class="tags-track">${badge}${p.traits.map((t) => `<span class="tag">${t}</span>`).join('')}</div></div>
    `;
    card.addEventListener('click', () => selectPreset(p));
    card.querySelector('.preview').addEventListener('click', (event) => {
      event.stopPropagation();
      previewPreset(p);
    });
    if (isUser) {
      card.querySelector('.voice-del').addEventListener('click', (event) => {
        event.stopPropagation();
        deleteVoice(p.id, p.name);
      });
    }
    grid.appendChild(card);
  });
  // 计算每张卡标签的溢出宽度，供悬停滚动使用（布局完成后测量）
  requestAnimationFrame(() => {
    document.querySelectorAll('#preset-grid .tags').forEach((tagsEl) => {
      const track = tagsEl.querySelector('.tags-track');
      if (!track) return;
      const over = Math.max(0, track.scrollWidth - tagsEl.clientWidth);
      tagsEl.style.setProperty('--tag-over', `${over}px`);
    });
  });
  renderPager(pages, list.length);
}

function renderPager(pages, total) {
  const pager = $('preset-pager');
  if (pages <= 1) { pager.hidden = true; pager.innerHTML = ''; return; }
  pager.hidden = false;
  pager.innerHTML = '';
  const addBtn = (label, page, opts = {}) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'pager-btn' + (opts.active ? ' active' : '');
    b.textContent = label;
    if (opts.disabled) b.disabled = true;
    b.addEventListener('click', () => {
      state.presetPage = page;
      renderPresets();
    });
    pager.appendChild(b);
  };
  addBtn('‹', state.presetPage - 1, { disabled: state.presetPage === 1 });
  for (let i = 1; i <= pages; i += 1) {
    addBtn(String(i), i, { active: i === state.presetPage });
  }
  addBtn('›', state.presetPage + 1, { disabled: state.presetPage === pages });
}

function resetPresetFilters() {
  ['filter-source', 'filter-gender', 'filter-age', 'filter-trait', 'filter-language', 'filter-dialect'].forEach((id) => {
    $(id).value = '全部';
  });
  state.presetPage = 1;
  renderPresets();
}

function selectPreset(p) {
  state.selected = p;
  $('text-input').placeholder = p.sample;
  updateContext();
  renderPresets();
}

function updateContext() {
  if (state.tab === 'preset') {
    $('selected-context').textContent = state.selected
      ? `当前音色：${state.selected.name}` : '当前音色：未选择';
  } else if (state.tab === 'voice') {
    $('selected-context').textContent = '当前音色：自由设计';
  } else if (state.tab === 'resource') {
    $('selected-context').textContent = '资源管理';
  } else {
    $('selected-context').textContent = '当前音色：来自参考音频';
  }
}

function advancedConfig() {
  return {
    speed: Number($('adv-speed').value),
    duration: Number($('adv-duration').value) || 0,
    num_step: Number($('adv-steps').value),
    guidance_scale: Number($('adv-cfg').value),
    denoise: $('adv-denoise').checked,
    preprocess_prompt: $('adv-preprocess').checked,
    postprocess_output: $('adv-postprocess').checked,
  };
}

async function generate(payload, label) {
  if (state.busy) return;
  state.busy = true;
  updateEngineUI();
  setStatus(label);
  try {
    if (!state.status.running) {
      await startEngine();
      setStatus(label);
    }
    const data = await api('/api/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    showResult(data);
    setStatus('生成完成。');
    await refreshStatus();
  } catch (err) {
    setStatus(err.message, true);
    await refreshStatus();
  } finally {
    state.busy = false;
    updateEngineUI();
  }
}

// ---------- 资源管理 ----------
function fmtDate(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  if (Number.isNaN(d.getTime())) return '';
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function fmtSize(bytes) {
  if (!bytes) return '';
  return bytes >= 1024 * 1024
    ? `${(bytes / 1024 / 1024).toFixed(1)} MB`
    : `${Math.round(bytes / 1024)} KB`;
}

async function loadOutputs() {
  const data = await api('/api/outputs');
  state.outputs = data.outputs || [];
  renderResources();
}

// 计算波形峰值（复用一个解码上下文，避免每条都新建 AudioContext）
async function computeResourcePeaks(url, name) {
  if (state.resourcePeaks[name]) return state.resourcePeaks[name];
  const response = await fetch(url);
  const raw = await response.arrayBuffer();
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return [];
  if (!state.wave.ctx) state.wave.ctx = new AudioCtx();
  const buffer = await state.wave.ctx.decodeAudioData(raw.slice(0));
  const channel = buffer.getChannelData(0);
  const count = 120;
  const block = Math.max(1, Math.floor(channel.length / count));
  const peaks = [];
  for (let i = 0; i < count; i += 1) {
    let max = 0;
    for (let j = 0; j < block; j += 1) {
      const idx = i * block + j;
      if (idx >= channel.length) break;
      const v = Math.abs(channel[idx]);
      if (v > max) max = v;
    }
    peaks.push(max);
  }
  const peak = Math.max(...peaks, 0.001);
  const normalized = peaks.map((v) => v / peak);
  state.resourcePeaks[name] = normalized;
  return normalized;
}

function drawResourceWave(canvas, peaks, progress = 0) {
  if (!canvas || !peaks || !peaks.length) return;
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth || 180;
  const height = canvas.clientHeight || 32;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const gap = 1.5;
  const barWidth = Math.max(1, width / peaks.length - gap);
  const mid = height / 2;
  for (let i = 0; i < peaks.length; i += 1) {
    const h = Math.max(2, peaks[i] * (height - 6));
    const x = i * (barWidth + gap);
    ctx.fillStyle = i / peaks.length <= progress ? '#6366f1' : '#cbd0e0';
    ctx.beginPath();
    ctx.roundRect(x, mid - h / 2, barWidth, h, barWidth / 2);
    ctx.fill();
  }
}

function matchesResourceFilters(item) {
  // 时长
  const durVal = $('res-filter-duration').value;
  if (durVal !== 'all') {
    const d = item.duration;
    if (d === null || d === undefined || !Number.isFinite(Number(d))) return false;
    const sec = Number(d);
    if (durVal === '0-30' && !(sec < 30)) return false;
    if (durVal === '30-60' && !(sec >= 30 && sec < 60)) return false;
    if (durVal === '60-90' && !(sec >= 60 && sec < 90)) return false;
    if (durVal === '90-120' && !(sec >= 90 && sec < 120)) return false;
    if (durVal === '120+' && !(sec >= 120)) return false;
  }
  // 大小（KB）
  const sizeVal = $('res-filter-size').value;
  if (sizeVal !== 'all') {
    const kb = Number(item.size || 0) / 1024;
    if (sizeVal === '0-100' && !(kb < 100)) return false;
    if (sizeVal === '100-200' && !(kb >= 100 && kb < 200)) return false;
    if (sizeVal === '200-500' && !(kb >= 200 && kb < 500)) return false;
    if (sizeVal === '500-1024' && !(kb >= 500 && kb < 1024)) return false;
    if (sizeVal === '1024-2048' && !(kb >= 1024 && kb < 2048)) return false;
    if (sizeVal === '2048-5120' && !(kb >= 2048 && kb < 5120)) return false;
    if (sizeVal === '5120+' && !(kb >= 5120)) return false;
  }
  // 生成时间范围（按日期，含当天）
  const from = $('res-filter-from').value;
  const to = $('res-filter-to').value;
  if (from || to) {
    const ts = item.created_at;
    if (!ts) return false;
    const day = new Date(ts * 1000);
    const ymd = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
    if (from && ymd < from) return false;
    if (to && ymd > to) return false;
  }
  return true;
}

function renderResources() {
  const list = state.outputs.filter(matchesResourceFilters);
  const size = state.resourcePageSize;
  const pages = Math.max(1, Math.ceil(list.length / size));
  if (state.resourcePage > pages) state.resourcePage = pages;
  const start = (state.resourcePage - 1) * size;
  const visible = list.slice(start, start + size);

  $('resource-count').textContent = `${list.length} 条`;
  const wrap = $('resource-list');
  wrap.innerHTML = '';
  if (!list.length) {
    wrap.classList.add('is-empty');
    wrap.innerHTML = `
      <div class="empty-state">
        <span class="empty-icon"><svg class="icon"><use href="#i-empty"/></svg></span>
        <div class="empty-title">没有符合条件的音频</div>
        <div class="empty-desc">试试放宽筛选条件</div>
      </div>`;
    renderResourcePager(0, 0);
    return;
  }
  wrap.classList.remove('is-empty');

  visible.forEach((item) => {
    const row = document.createElement('div');
    row.className = 'res-row';
    const modeLabel = item.mode === 'clone' ? '音色克隆' : item.mode === 'design' ? '语音设计' : '语音生成';
    row.innerHTML = `
      <div class="res-row-main">
        <button type="button" class="res-play" title="播放/暂停"><svg class="icon"><use href="#i-play"/></svg></button>
        <canvas class="res-wave" title="点击跳转"></canvas>
        <div class="res-sub">${modeLabel}${item.duration ? ` · ${item.duration} 秒` : ''}${fmtDate(item.created_at) ? ` · ${fmtDate(item.created_at)}` : ''}${fmtSize(item.size) ? ` · ${fmtSize(item.size)}` : ''}</div>
        <div class="res-actions">
          <button type="button" class="res-view ctrl-btn" title="查看文案"><svg class="icon"><use href="#i-eye"/></svg></button>
          <button type="button" class="res-rate ctrl-btn rate-btn" title="播放速度">1x</button>
          <a class="ctrl-btn" href="${item.audio_url}" download="${item.name}" title="下载"><svg class="icon"><use href="#i-download"/></svg></a>
          <button type="button" class="res-del ctrl-btn" title="删除"><svg class="icon"><use href="#i-trash"/></svg></button>
        </div>
      </div>
      <audio class="res-audio" preload="none" src="${item.audio_url}"></audio>
    `;
    const audio = row.querySelector('.res-audio');
    const canvas = row.querySelector('.res-wave');
    const playBtn = row.querySelector('.res-play');
    const rateBtn = row.querySelector('.res-rate');
    state.resourceAudio[item.name] = audio;

    const syncPlayIcon = () => {
      const playing = !audio.paused;
      playBtn.querySelector('use').setAttribute('href', playing ? '#i-pause' : '#i-play');
    };
    playBtn.addEventListener('click', () => {
      if (audio.paused) {
        // 互斥播放：停止其它资源音频并把进度归零（仅保留当前这一条在播放）
        Object.values(state.resourceAudio).forEach((other) => {
          if (other === audio) return;
          if (!other.paused) other.pause();
          if (other.currentTime > 0) {
            try { other.currentTime = 0; } catch { /* ignore */ }
            other.dispatchEvent(new Event('timeupdate'));
          }
        });
        audio.play().then(syncPlayIcon).catch(() => {});
      } else audio.pause();
    });
    audio.addEventListener('play', syncPlayIcon);
    audio.addEventListener('pause', syncPlayIcon);
    audio.addEventListener('ended', syncPlayIcon);
    audio.addEventListener('timeupdate', () => {
      drawResWave(canvas, item.name, audio.duration ? audio.currentTime / audio.duration : 0);
    });
    const rates = [1, 1.25, 2, 0.5];
    let rateIndex = state.resourceRates[item.name] ?? 0;
    rateBtn.addEventListener('click', () => {
      rateIndex = (rateIndex + 1) % rates.length;
      state.resourceRates[item.name] = rateIndex;
      audio.playbackRate = rates[rateIndex];
      rateBtn.textContent = `${rates[rateIndex]}x`;
    });
    canvas.addEventListener('click', (event) => {
      if (!audio.duration) return;
      const rect = canvas.getBoundingClientRect();
      audio.currentTime = ((event.clientX - rect.left) / rect.width) * audio.duration;
    });
    row.querySelector('.res-view').addEventListener('click', () => openResourceText(item));
    row.querySelector('.res-del').addEventListener('click', () => deleteOutput(item));

    // 异步加载波形，逐个填充不阻塞列表渲染
    computeResourcePeaks(item.audio_url, item.name)
      .then(() => drawResWave(canvas, item.name, 0))
      .catch(() => {});

    wrap.appendChild(row);
  });
  renderResourcePager(pages, list.length);
}

function drawResWave(canvas, name, progress) {
  drawResourceWave(canvas, state.resourcePeaks[name] || [], progress);
}

function renderResourcePager(pages, total) {
  const pager = $('resource-pager');
  if (pages <= 1) { pager.hidden = true; pager.innerHTML = ''; return; }
  pager.hidden = false;
  pager.innerHTML = '';
  const addBtn = (label, page, opts = {}) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'pager-btn' + (opts.active ? ' active' : '');
    b.textContent = label;
    if (opts.disabled) b.disabled = true;
    b.addEventListener('click', () => { state.resourcePage = page; renderResources(); });
    pager.appendChild(b);
  };
  addBtn('‹', state.resourcePage - 1, { disabled: state.resourcePage === 1 });
  for (let i = 1; i <= pages; i += 1) {
    addBtn(String(i), i, { active: i === state.resourcePage });
  }
  addBtn('›', state.resourcePage + 1, { disabled: state.resourcePage === pages });
}

function escapeHtml(str) {
  return String(str).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

async function deleteOutput(item) {
  const ok = await showConfirm('删除音频产物', `确定删除这条音频吗？删除后无法恢复。`);
  if (!ok) return;
  try {
    await api(`/api/outputs/${encodeURIComponent(item.name)}`, { method: 'DELETE' });
    Object.values(state.resourceAudio).forEach((a) => { try { a.pause(); } catch {} });
    delete state.resourceAudio[item.name];
    delete state.resourcePeaks[item.name];
    delete state.resourceRates[item.name];
    await loadOutputs();
    setStatus('音频产物已删除。');
  } catch (err) {
    setStatus(err.message, true);
  }
}

function openResourceText(item) {
  const modal = $('resource-text-modal');
  const modeLabel = item.mode === 'clone' ? '音色克隆' : item.mode === 'design' ? '语音设计' : '语音生成';
  const parts = [modeLabel];
  if (item.duration) parts.push(`${item.duration} 秒`);
  if (fmtDate(item.created_at)) parts.push(fmtDate(item.created_at));
  $('rt-meta').textContent = parts.join(' · ');
  $('rt-text').textContent = item.text || '这条是历史产物，未记录合成文本。';
  $('rt-download').onclick = () => {
    const a = document.createElement('a');
    a.href = item.audio_url;
    a.download = item.name;
    a.click();
  };
  modal.hidden = false;
}

function closeResourceText() {
  $('resource-text-modal').hidden = true;
}

function showResult(data) {
  const audio = $('audio-player');
  audio.src = data.audio_url;
  $('download-link').href = data.audio_url;
  $('download-link').download = `omnivoice-${Date.now()}.wav`;
  const modeLabel = data.mode === 'clone' ? '音色克隆' : '语音生成';
  $('result-meta').textContent = `${data.duration} 秒 · ${modeLabel}`;
  $('result-box').hidden = false;
  loadWaveform(data.audio_url);
  audio.play().then(updatePlayIcon).catch(() => {});
}

async function loadWaveform(url) {
  try {
    const response = await fetch(url);
    const raw = await response.arrayBuffer();
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const buffer = await ctx.decodeAudioData(raw.slice(0));
    const channel = buffer.getChannelData(0);
    const count = 180;
    const block = Math.max(1, Math.floor(channel.length / count));
    const peaks = [];
    for (let i = 0; i < count; i += 1) {
      let max = 0;
      for (let j = 0; j < block; j += 1) {
        const idx = i * block + j;
        if (idx >= channel.length) break;
        const v = Math.abs(channel[idx]);
        if (v > max) max = v;
      }
      peaks.push(max);
    }
    const peak = Math.max(...peaks, 0.001);
    state.wave = { peaks: peaks.map((v) => v / peak), duration: buffer.duration, ctx };
    drawWaveform(0);
  } catch {
    state.wave = { peaks: [], duration: 0, ctx: null };
  }
}

function drawWaveform(progress = 0) {
  const canvas = $('wave-canvas');
  if (!canvas) return;
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth || 400;
  const height = canvas.clientHeight || 58;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const peaks = state.wave.peaks;
  if (!peaks.length) return;
  const gap = 2;
  const barWidth = Math.max(1, width / peaks.length - gap);
  const mid = height / 2;
  for (let i = 0; i < peaks.length; i += 1) {
    const h = Math.max(2, peaks[i] * (height - 8));
    const x = i * (barWidth + gap);
    ctx.fillStyle = i / peaks.length <= progress ? '#6366f1' : '#cbd0e0';
    ctx.beginPath();
    ctx.roundRect(x, mid - h / 2, barWidth, h, barWidth / 2);
    ctx.fill();
  }
}

function fmtTime(seconds) {
  if (!Number.isFinite(seconds)) return '0:00';
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}

function updatePlayIcon() {
  const playing = !$('audio-player').paused;
  $('btn-play').querySelector('use').setAttribute('href', playing ? '#i-pause' : '#i-play');
  $('btn-play').title = playing ? '暂停' : '播放';
}

function generateFromForm() {
  const text = $('text-input').value.trim();
  if (!text) return setStatus('请输入要合成的文本。', true);
  const advanced = advancedConfig();

  if (state.tab === 'preset') {
    if (!state.selected) return setStatus('请先选择一个预设音色。', true);
    if (state.selected.source === 'user') {
      return generate({
        mode: 'clone', text,
        voice_id: state.selected.id,
        language: state.selected.language,
        advanced,
      }, '正在用我的音色生成……');
    }
    return generate({
      mode: 'design', text,
      instruct: state.selected.instruct,
      language: state.selected.language,
      advanced,
    }, '正在生成……');
  }

  if (state.tab === 'voice') {
    const instruct = buildDesignInstruct();
    if (instruct === 'Auto') return setStatus('请至少选择一项声音属性。', true);
    return generate({
      mode: 'design', text, instruct,
      language: $('design-language').value,
      advanced,
    }, '正在按设计生成……');
  }

  if (!state.refAudio) return setStatus('请上传参考音频。', true);
  const refText = $('ref-text').value.trim();
  if (!refText) return setStatus('请填写参考音频文字。', true);
  return generate({
    mode: 'clone', text,
    ref_audio: state.refAudio,
    ref_text: refText,
    advanced,
  }, '正在克隆音色……');
}

function previewPreset(p) {
  const text = p.sample || '你好，这是音色试听。';
  if (p.source === 'user') {
    return generate({
      mode: 'clone', text, purpose: 'preview',
      voice_id: p.id, language: p.language,
      advanced: advancedConfig(),
    }, `正在试听「${p.name}」……`);
  }
  return generate({
    mode: 'design', text, purpose: 'preview',
    instruct: p.instruct, language: p.language,
    advanced: advancedConfig(),
  }, `正在试听「${p.name}」……`);
}

function refreshSaveButton() {
  const ready = Boolean(state.refAudio) && Boolean($('ref-text').value.trim());
  $('btn-save-voice').disabled = !ready;
}

function switchTab(tab) {
  state.tab = tab;
  document.querySelectorAll('.tab').forEach((el) => el.classList.toggle('active', el.dataset.tab === tab));
  ['preset', 'voice', 'clone', 'resource'].forEach((name) => {
    $(`panel-${name}`).classList.toggle('active', name === tab);
  });
  // 通用生成区（文本输入、播放器、标签提示）只在三种生成模式显示
  document.querySelectorAll('.audio-card, .advanced').forEach((el) => {
    el.hidden = tab === 'resource';
  });
  updateContext();
  if (tab === 'resource') loadOutputs().catch((err) => setStatus(`产物加载失败：${err.message}`, true));
  const url = new URL(location.href);
  url.searchParams.set('tab', tab);
  history.replaceState(null, '', url);
}

function bindEvents() {
  $('btn-generate').addEventListener('click', generateFromForm);
  $('btn-reset').addEventListener('click', resetPresetFilters);
  ['filter-source', 'filter-gender', 'filter-age', 'filter-trait', 'filter-language', 'filter-dialect'].forEach((id) => {
    $(id).addEventListener('change', () => {
      state.presetPage = 1;
      renderPresets();
    });
  });
  document.querySelectorAll('.tab').forEach((el) => {
    el.addEventListener('click', () => switchTab(el.dataset.tab));
  });

  // 资源管理
  $('btn-refresh-resources').addEventListener('click', () => {
    loadOutputs().then(() => setStatus('资源列表已刷新。')).catch((err) => setStatus(err.message, true));
  });
  ['res-filter-duration', 'res-filter-size', 'res-filter-from', 'res-filter-to'].forEach((id) => {
    $(id).addEventListener('change', () => { state.resourcePage = 1; renderResources(); });
  });
  $('btn-res-reset').addEventListener('click', () => {
    $('res-filter-duration').value = 'all';
    $('res-filter-size').value = 'all';
    $('res-filter-from').value = '';
    $('res-filter-to').value = '';
    state.resourcePage = 1;
    renderResources();
  });
  $('rt-close').addEventListener('click', closeResourceText);
  $('rt-ok').addEventListener('click', closeResourceText);
  $('resource-text-modal').addEventListener('click', (event) => {
    if (event.target === $('resource-text-modal')) closeResourceText();
  });

  // 参考音频来源：上传 / 录音
  document.querySelectorAll('.src-tab').forEach((el) => {
    el.addEventListener('click', () => switchRefSource(el.dataset.src));
  });
  $('btn-record').addEventListener('click', toggleRecording);

  $('btn-insert-example').addEventListener('click', () => {
    insertAtCursor(state.options.multi_speaker_example || '');
  });
  $('ref-file').addEventListener('change', (event) => {
    const file = event.target.files[0];
    if (!file) return;
    $('ref-file-name').textContent = file.name;
    const reader = new FileReader();
    reader.onload = () => {
      state.refAudio = reader.result;
      refreshSaveButton();
      setStatus(`已载入参考音频：${file.name}`);
    };
    reader.readAsDataURL(file);
  });
  $('ref-text').addEventListener('input', refreshSaveButton);
  $('sv-name').addEventListener('input', () => {
    const err = checkVoiceName($('sv-name').value.trim());
    const hint = $('sv-name-err');
    hint.textContent = err;
    $('sv-name').classList.toggle('invalid', Boolean(err));
  });

  // 保存音色弹窗
  $('btn-save-voice').addEventListener('click', openSaveVoiceModal);
  $('sv-close').addEventListener('click', closeSaveVoiceModal);
  $('sv-cancel').addEventListener('click', closeSaveVoiceModal);
  $('sv-save').addEventListener('click', saveVoice);
  $('save-voice-modal').addEventListener('click', (event) => {
    if (event.target === $('save-voice-modal')) closeSaveVoiceModal();
  });
  // 特质 chip 用事件委托（选项动态渲染，含用户新增特质）
  $('sv-traits').addEventListener('click', (event) => {
    const btn = event.target.closest('.trait-opt');
    if (btn) btn.classList.toggle('on');
  });
  // 新增特质
  $('trait-add-toggle').addEventListener('click', () => {
    toggleTraitForm($('trait-add-form').hidden);
  });
  $('trait-new-ok').addEventListener('click', addCustomTrait);
  $('trait-new-cancel').addEventListener('click', () => {
    $('trait-new-name').value = '';
    toggleTraitForm(false);
  });
  $('trait-new-name').addEventListener('input', () => {
    $('trait-new-name').classList.remove('invalid');
    $('trait-new-err').hidden = true;
  });
  $('trait-new-name').addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      addCustomTrait();
    }
  });
  // 音色图标：仅 jpg/jpeg/png
  $('sv-icon-file').addEventListener('change', (event) => {
    const file = event.target.files[0];
    if (!file) return;
    if (!/^image\/(jpeg|png)$/i.test(file.type)) {
      setStatus('图标仅支持 jpg / jpeg / png 格式。', true);
      event.target.value = '';
      return;
    }
    const reader = new FileReader();
    reader.onload = () => setIconPreview(reader.result);
    reader.readAsDataURL(file);
  });
  $('sv-icon-clear').addEventListener('click', () => {
    $('sv-icon-file').value = '';
    setIconPreview(null);
  });

  // 滑块：数值显示与填充进度
  const sliderPairs = [['adv-speed', 'adv-speed-val', 2], ['adv-steps', 'adv-steps-val', 0], ['adv-cfg', 'adv-cfg-val', 1]];
  sliderPairs.forEach(([inputId, outId, digits]) => {
    const input = $(inputId);
    const paint = () => {
      const pct = ((Number(input.value) - Number(input.min)) / (Number(input.max) - Number(input.min))) * 100;
      input.style.setProperty('--fill', `${pct}%`);
      $(outId).textContent = Number(input.value).toFixed(digits);
    };
    input.addEventListener('input', paint);
    paint();
  });

  // 音量：默认 50%，点击图标弹出滑块
  const volumeSlider = $('volume-slider');
  const paintVolume = () => {
    volumeSlider.style.setProperty('--fill', `${volumeSlider.value}%`);
    $('volume-val').textContent = `${volumeSlider.value}%`;
    $('audio-player').volume = Number(volumeSlider.value) / 100;
  };
  volumeSlider.addEventListener('input', paintVolume);
  paintVolume();
  $('btn-volume').addEventListener('click', (event) => {
    event.stopPropagation();
    const pop = $('volume-pop');
    pop.hidden = !pop.hidden;
    $('btn-volume').classList.toggle('active', !pop.hidden);
  });
  document.addEventListener('click', (event) => {
    if (!event.target.closest('.volume-wrap')) {
      $('volume-pop').hidden = true;
      $('btn-volume').classList.remove('active');
    }
  });

  // 倍速：默认 1x，点击按 1 → 1.25 → 2 → 0.5 循环
  const rates = [1, 1.25, 2, 0.5];
  let rateIndex = 0;
  $('btn-rate').addEventListener('click', () => {
    rateIndex = (rateIndex + 1) % rates.length;
    const rate = rates[rateIndex];
    $('audio-player').playbackRate = rate;
    $('btn-rate').textContent = `${rate}x`;
  });

  const audio = $('audio-player');
  $('btn-play').addEventListener('click', () => {
    if (audio.paused) audio.play().then(updatePlayIcon).catch(() => {});
    else audio.pause();
  });
  audio.addEventListener('play', updatePlayIcon);
  audio.addEventListener('pause', updatePlayIcon);
  audio.addEventListener('ended', updatePlayIcon);
  audio.addEventListener('timeupdate', () => {
    $('time-label').textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(audio.duration || state.wave.duration)}`;
    drawWaveform(audio.duration ? audio.currentTime / audio.duration : 0);
  });
  $('wave-canvas').addEventListener('click', (event) => {
    if (!audio.duration) return;
    const rect = event.currentTarget.getBoundingClientRect();
    audio.currentTime = ((event.clientX - rect.left) / rect.width) * audio.duration;
  });
  window.addEventListener('resize', () => drawWaveform(audio.duration ? audio.currentTime / audio.duration : 0));

  $('btn-install').addEventListener('click', async () => {
    if (!state.deferredPrompt) return;
    state.deferredPrompt.prompt();
    await state.deferredPrompt.userChoice;
    state.deferredPrompt = null;
    $('btn-install').hidden = true;
  });
}

async function init() {
  bindEvents();
  const queryTab = new URL(location.href).searchParams.get('tab');
  if (['preset', 'voice', 'clone', 'resource'].includes(queryTab)) switchTab(queryTab);
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
  }
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    state.deferredPrompt = event;
    $('btn-install').hidden = false;
  });
  try {
    await Promise.all([refreshStatus(), loadOptions(), loadPresets()]);
  } catch (err) {
    setStatus(`初始化失败：${err.message}`, true);
  }
}

init();
