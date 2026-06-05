// Workflows modal: list / editor / run / runs.
// Vanilla JS, same-origin fetch (session cookie). Mirrors presets.js/memory.js style.
import { selectSession, loadSessions } from './sessions.js';

const API_BASE = window.location.origin;

let _actionCatalog = [];   // [{name, description}]
let _currentId = null;     // id of workflow being edited (null = new)

const $ = (id) => document.getElementById(id);

function setStatus(msg, isError = false) {
  const el = $('wf-status-msg');
  if (!el) return;
  el.textContent = msg || '';
  el.style.color = isError ? 'var(--accent-error, #e55)' : '';
  if (msg && !isError) setTimeout(() => { if (el.textContent === msg) el.textContent = ''; }, 3000);
}

async function api(path, opts = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  let body = null;
  try { body = await res.json(); } catch { /* empty */ }
  if (!res.ok) {
    const detail = (body && (body.detail || body.error)) || `HTTP ${res.status}`;
    const err = new Error(detail); err.status = res.status; throw err;
  }
  return body;
}

// ── Modal open/close ──────────────────────────────────────────────
function openModal() {
  const m = $('workflows-modal');
  if (!m) return;
  m.classList.remove('hidden');
  switchTab('editor');
  loadActionCatalog();
  loadWorkflows();
}
function closeModal() { $('workflows-modal')?.classList.add('hidden'); }

function switchTab(which) {
  document.querySelectorAll('[data-wftab]').forEach(t =>
    t.classList.toggle('active', t.dataset.wftab === which));
  document.querySelectorAll('[data-wfpanel]').forEach(p =>
    p.classList.toggle('hidden', p.dataset.wfpanel !== which));
  if (which === 'runs' && _currentId) loadRuns(_currentId);
}

// ── List ──────────────────────────────────────────────────────────
async function loadWorkflows() {
  const wrap = $('workflow-list');
  if (!wrap) return;
  try {
    const data = await api('/api/workflows');
    wrap.innerHTML = '';
    (data.workflows || []).forEach(w => {
      const row = document.createElement('button');
      row.className = 'memory-toolbar-btn';
      row.style.cssText = 'text-align:left;width:100%;display:block';
      row.textContent = w.name || '(untitled)';
      if (w.id === _currentId) row.style.fontWeight = '600';
      row.addEventListener('click', () => openWorkflow(w.id));
      wrap.appendChild(row);
    });
    if (!(data.workflows || []).length) {
      wrap.innerHTML = '<div style="opacity:0.5;font-size:12px;padding:8px">No workflows yet.</div>';
    }
  } catch (e) { setStatus(`Load failed: ${e.message}`, true); }
}

// ── Editor ────────────────────────────────────────────────────────
function newWorkflow() {
  _currentId = null;
  $('wf-id').value = '';
  $('wf-name').value = '';
  $('wf-description').value = '';
  $('wf-goal').value = '';
  $('wf-model').value = '';
  $('wf-endpoint').value = '';
  $('workflow-inputs').innerHTML = '';
  $('workflow-steps').innerHTML = '';
  switchTab('editor');
  setStatus('New workflow');
}

async function openWorkflow(id) {
  try {
    const wf = await api(`/api/workflows/${id}`);
    _currentId = wf.id;
    $('wf-id').value = wf.id;
    $('wf-name').value = wf.name || '';
    $('wf-description').value = wf.description || '';
    $('wf-goal').value = wf.goal || '';
    $('wf-model').value = wf.model || '';
    $('wf-endpoint').value = wf.endpoint_url || '';
    $('workflow-inputs').innerHTML = '';
    (wf.input_schema || []).forEach(addInputRow);
    $('workflow-steps').innerHTML = '';
    (wf.steps || []).forEach(s => addStepRow(s.step_type, s));
    switchTab('editor');
    loadWorkflows();
  } catch (e) { setStatus(`Open failed: ${e.message}`, true); }
}

function addInputRow(input = {}) {
  const row = document.createElement('div');
  row.className = 'wf-input-row';
  row.style.cssText = 'display:flex;gap:6px;align-items:center';
  row.innerHTML = `
    <input class="wf-input wf-in-name" placeholder="name" style="flex:1" />
    <input class="wf-input wf-in-label" placeholder="label" style="flex:1" />
    <label style="font-size:12px;display:flex;align-items:center;gap:4px"><input type="checkbox" class="wf-in-required" /> req</label>
    <input class="wf-input wf-in-default" placeholder="default" style="flex:1" />
    <button class="memory-toolbar-btn danger wf-in-del" style="padding:2px 6px">✕</button>`;
  row.querySelector('.wf-in-name').value = input.name || '';
  row.querySelector('.wf-in-label').value = input.label || '';
  row.querySelector('.wf-in-required').checked = !!input.required;
  row.querySelector('.wf-in-default').value = input.default || '';
  row.querySelector('.wf-in-del').addEventListener('click', () => row.remove());
  $('workflow-inputs').appendChild(row);
}

function addStepRow(type = 'agent', step = {}) {
  const row = document.createElement('div');
  row.className = 'wf-step-row';
  row.dataset.stepType = type;
  row.style.cssText = 'border:1px solid var(--border);border-radius:8px;padding:8px;display:flex;flex-direction:column;gap:6px';

  const actionOptions = _actionCatalog
    .map(a => `<option value="${a.name}">${a.name}</option>`).join('');

  row.innerHTML = `
    <div style="display:flex;gap:6px;align-items:center">
      <select class="wf-input wf-step-type" style="width:90px">
        <option value="agent">agent</option>
        <option value="fixed">fixed</option>
      </select>
      <input class="wf-input wf-step-name" placeholder="step name" style="flex:1" />
      <button class="memory-toolbar-btn wf-step-up" style="padding:2px 6px" title="Move up">↑</button>
      <button class="memory-toolbar-btn wf-step-down" style="padding:2px 6px" title="Move down">↓</button>
      <button class="memory-toolbar-btn danger wf-step-del" style="padding:2px 6px">✕</button>
    </div>
    <div class="wf-fixed-fields" style="display:flex;gap:6px;align-items:center">
      <select class="wf-input wf-step-action" style="flex:1">${actionOptions}</select>
    </div>
    <textarea class="wf-input wf-step-instruction" rows="2" placeholder="Instruction (supports {{inputs.x}}, {{previous_output}})"></textarea>
    <div style="display:flex;gap:6px;align-items:center">
      <select class="wf-input wf-step-onresult" style="width:120px">
        <option value="continue">continue</option>
        <option value="skip_next">skip_next</option>
        <option value="stop">stop</option>
      </select>
      <input class="wf-input wf-step-condition" placeholder="condition e.g. output_contains:error" style="flex:1" />
    </div>`;

  const typeSel = row.querySelector('.wf-step-type');
  const fixedFields = row.querySelector('.wf-fixed-fields');
  const instr = row.querySelector('.wf-step-instruction');
  const applyType = () => {
    const t = typeSel.value;
    row.dataset.stepType = t;
    fixedFields.style.display = t === 'fixed' ? 'flex' : 'none';
    instr.style.display = t === 'agent' ? 'block' : 'none';
  };
  typeSel.value = step.step_type || type;
  applyType();
  typeSel.addEventListener('change', applyType);

  row.querySelector('.wf-step-name').value = step.name || '';
  if (step.action) row.querySelector('.wf-step-action').value = step.action;
  instr.value = step.instruction || '';
  row.querySelector('.wf-step-onresult').value = step.on_result || 'continue';
  row.querySelector('.wf-step-condition').value = step.condition || '';

  row.querySelector('.wf-step-del').addEventListener('click', () => row.remove());
  row.querySelector('.wf-step-up').addEventListener('click', () => {
    const prev = row.previousElementSibling;
    if (prev) row.parentNode.insertBefore(row, prev);
  });
  row.querySelector('.wf-step-down').addEventListener('click', () => {
    const next = row.nextElementSibling;
    if (next) row.parentNode.insertBefore(next, row);
  });

  $('workflow-steps').appendChild(row);
}

function collectWorkflowPayload() {
  const inputs = [...document.querySelectorAll('#workflow-inputs .wf-input-row')]
    .map(r => ({
      name: r.querySelector('.wf-in-name').value.trim(),
      label: r.querySelector('.wf-in-label').value.trim() || null,
      required: r.querySelector('.wf-in-required').checked,
      default: r.querySelector('.wf-in-default').value || null,
    }))
    .filter(i => i.name);

  const steps = [...document.querySelectorAll('#workflow-steps .wf-step-row')].map(r => {
    const stepType = r.querySelector('.wf-step-type').value;
    return {
      step_type: stepType,
      name: r.querySelector('.wf-step-name').value.trim() || null,
      action: stepType === 'fixed' ? (r.querySelector('.wf-step-action').value || null) : null,
      action_args: {},
      instruction: stepType === 'agent' ? (r.querySelector('.wf-step-instruction').value || null) : null,
      on_result: r.querySelector('.wf-step-onresult').value,
      condition: r.querySelector('.wf-step-condition').value.trim() || null,
    };
  });

  return {
    name: $('wf-name').value.trim() || 'Untitled Workflow',
    description: $('wf-description').value.trim() || null,
    goal: $('wf-goal').value.trim() || null,
    model: $('wf-model').value.trim() || null,
    endpoint_url: $('wf-endpoint').value.trim() || null,
    inputs,
    steps,
  };
}

async function saveWorkflow() {
  const payload = collectWorkflowPayload();
  if (!payload.name) { setStatus('Name is required', true); return; }
  try {
    let out;
    if (_currentId) {
      out = await api(`/api/workflows/${_currentId}`, { method: 'PUT', body: JSON.stringify(payload) });
    } else {
      out = await api('/api/workflows', { method: 'POST', body: JSON.stringify(payload) });
    }
    _currentId = out.workflow?.id || _currentId;
    $('wf-id').value = _currentId || '';
    setStatus('Saved');
    loadWorkflows();
  } catch (e) { setStatus(`Save failed: ${e.message}`, true); }
}

async function deleteWorkflow() {
  if (!_currentId) { newWorkflow(); return; }
  if (!confirm('Delete this workflow?')) return;
  try {
    await api(`/api/workflows/${_currentId}`, { method: 'DELETE' });
    setStatus('Deleted');
    newWorkflow();
    loadWorkflows();
  } catch (e) { setStatus(`Delete failed: ${e.message}`, true); }
}

async function runWorkflow() {
  if (!_currentId) { setStatus('Save the workflow first', true); return; }
  let wf;
  try { wf = await api(`/api/workflows/${_currentId}`); }
  catch (e) { setStatus(`Run failed: ${e.message}`, true); return; }

  const inputs = {};
  for (const i of (wf.input_schema || [])) {
    const val = prompt(`Input "${i.label || i.name}"${i.required ? ' (required)' : ''}:`, i.default || '');
    if (val !== null && val !== '') inputs[i.name] = val;
  }
  try {
    const out = await api(`/api/workflows/${_currentId}/run`, {
      method: 'POST', body: JSON.stringify({ inputs }),
    });
    setStatus('Running…');
    if (out.session_id) {
      closeModal();
      await loadSessions();
      await selectSession(out.session_id);
    }
  } catch (e) { setStatus(`Run failed: ${e.message}`, true); }
}

async function loadRuns(id) {
  const wrap = $('workflow-runs');
  if (!wrap) return;
  try {
    const data = await api(`/api/workflows/${id}/runs`);
    wrap.innerHTML = '';
    (data.runs || []).forEach(r => {
      const div = document.createElement('div');
      div.style.cssText = 'border:1px solid var(--border);border-radius:6px;padding:8px;font-size:12px';
      const steps = (r.step_results || []).map(s => `${s.position}:${s.status}`).join('  ');
      div.innerHTML = `<b>${r.status}</b> <span style="opacity:0.6">${r.id}</span>` +
        (r.error ? `<div style="color:var(--accent-error,#e55)">${r.error}</div>` : '') +
        (steps ? `<div style="opacity:0.7;margin-top:4px">${steps}</div>` : '');
      wrap.appendChild(div);
    });
    if (!(data.runs || []).length) {
      wrap.innerHTML = '<div style="opacity:0.5;font-size:12px;padding:8px">No runs yet.</div>';
    }
  } catch (e) { setStatus(`Runs load failed: ${e.message}`, true); }
}

async function loadActionCatalog() {
  if (_actionCatalog.length) return;
  try {
    const data = await api('/api/workflows/actions');
    _actionCatalog = data.actions || [];
  } catch { _actionCatalog = []; }
}

// ── Wire up ───────────────────────────────────────────────────────
function init() {
  $('tool-workflows-btn')?.addEventListener('click', openModal);
  $('close-workflows')?.addEventListener('click', closeModal);
  $('wf-new-btn')?.addEventListener('click', newWorkflow);
  $('wf-add-input')?.addEventListener('click', (e) => { e.preventDefault(); addInputRow(); });
  $('wf-add-agent-step')?.addEventListener('click', (e) => { e.preventDefault(); addStepRow('agent'); });
  $('wf-add-fixed-step')?.addEventListener('click', (e) => { e.preventDefault(); addStepRow('fixed'); });
  $('wf-save-btn')?.addEventListener('click', saveWorkflow);
  $('wf-run-btn')?.addEventListener('click', runWorkflow);
  $('wf-delete-btn')?.addEventListener('click', deleteWorkflow);
  document.querySelectorAll('[data-wftab]').forEach(t =>
    t.addEventListener('click', () => switchTab(t.dataset.wftab)));
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}
