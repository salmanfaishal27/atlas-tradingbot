const toastStack = document.getElementById('toast-stack');
const modalShell = document.getElementById('modal-shell');
const modalTitle = document.getElementById('modal-title');
const modalEyebrow = document.getElementById('modal-eyebrow');
const modalContent = document.getElementById('modal-content');

function pushToast(title, text) {
  if (!toastStack) return;
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.innerHTML = `<div class="toast-title">${title}</div><div class="toast-text">${text}</div>`;
  toastStack.appendChild(toast);
  window.setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(8px)';
    toast.style.transition = 'all 180ms ease';
    window.setTimeout(() => toast.remove(), 180);
  }, 2600);
}

async function postJSON(url, payload, method = 'POST') {
  const res = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    let detail = `Request failed: ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') {
        detail = body.detail;
      } else if (body?.detail?.message) {
        detail = body.detail.message;
      } else if (typeof body?.message === 'string') {
        detail = body.message;
      }
    } catch (_error) {
      // Keep generic status when backend does not return JSON detail.
    }
    throw new Error(detail);
  }
  return res.json();
}

async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Request failed: ${res.status}`);
  return res.json();
}

function pulseButton(button) {
  button.classList.add('is-pressed', 'is-success');
  window.setTimeout(() => button.classList.remove('is-pressed', 'is-success'), 220);
}

function openModal({ eyebrow, title, content }) {
  if (!modalShell) return;
  modalEyebrow.textContent = eyebrow || 'Atlas';
  modalTitle.textContent = title || 'Editor';
  modalContent.innerHTML = content || '';
  modalShell.classList.remove('hidden');
}

function closeModal() {
  if (!modalShell) return;
  modalShell.classList.add('hidden');
  modalContent.innerHTML = '';
}

function showMessageModal(title, text, eyebrow = 'Atlas update') {
  openModal({
    eyebrow,
    title,
    content: `
      <div class="space-y-4">
        <p class="text-sm leading-6 text-slate-300">${text}</p>
        <div class="flex justify-end">
          <button type="button" data-close-modal class="rounded-2xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white">OK</button>
        </div>
      </div>
    `,
  });
}

function formatNumber(value, fallback = '') {
  const num = Number(value);
  return Number.isFinite(num) ? String(num) : fallback;
}

function formatLot(value, fallback = '0.01') {
  const num = Number(value);
  return Number.isFinite(num) ? num.toFixed(2) : fallback;
}

function renderVolumeGuidance(guidance, signal) {
  if (!guidance) return '';
  const lines = Array.isArray(guidance.reason_lines) ? guidance.reason_lines : [];
  const broker = guidance.broker_limits || {};
  return `
    <div class="rounded-2xl border border-cyan-400/20 bg-cyan-500/5 p-4 text-sm text-cyan-50">
      <div class="grid gap-3 md:grid-cols-2">
        <div>
          <div class="text-xs uppercase tracking-[0.2em] text-cyan-300">Volume in lots</div>
          <div class="mt-2 flex flex-wrap items-center gap-2">
            <span class="rounded-full bg-cyan-400/15 px-3 py-1 text-sm font-semibold text-cyan-100">Recommended ${formatLot(guidance.recommended_volume)} lot</span>
            <span class="rounded-full bg-slate-950/70 px-3 py-1 text-sm font-semibold text-white">Default ${formatLot(guidance.default_volume ?? guidance.recommended_volume)} lot</span>
            <span class="rounded-full bg-slate-950/70 px-3 py-1 text-sm font-semibold text-white">Selected ${formatLot(guidance.requested_volume ?? guidance.recommended_volume)} lot</span>
          </div>
        </div>
        <div>
          <div class="text-xs uppercase tracking-[0.2em] text-cyan-300">Broker lot rules</div>
          <div class="mt-2 text-xs text-cyan-200">${signal?.status || 'signal'} · min ${formatLot(broker.min, '?')} · step ${formatLot(broker.step, '?')} · max ${formatLot(broker.max, '?')}</div>
        </div>
      </div>
      <p class="mt-3 text-xs leading-5 text-cyan-100/85">${guidance.explanation || ''}</p>
      ${lines.length ? `<ul class="mt-3 list-disc space-y-1 pl-5 text-xs leading-5 text-cyan-100/80">${lines.map((line) => `<li>${line}</li>`).join('')}</ul>` : ''}
    </div>
  `;
}

function renderRuntimeSummary(summary) {
  const volume = summary?.volume || {};
  const indicatorBasis = summary?.indicator_basis || {};
  const params = Array.isArray(indicatorBasis.params) ? indicatorBasis.params : [];
  const guards = Array.isArray(summary?.guard_status) ? summary.guard_status : [];
  const strategies = Array.isArray(summary?.active_strategies) ? summary.active_strategies : [];
  const policy = summary?.execution_policy || summary?.operator_controls?.execution_policy || {};
  return `
    <div class="space-y-4 text-sm text-slate-300">
      <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4">
        <div class="text-xs uppercase tracking-[0.2em] text-cyan-300">Effective runtime config</div>
        <div class="mt-3 grid gap-3 md:grid-cols-2">
          <div><strong>Primary strategy:</strong> ${summary?.strategy_name || '—'} ${summary?.strategy_code ? `(${summary.strategy_code})` : ''}</div>
          <div><strong>Strategy mode:</strong> ${summary?.strategy_mode || '—'} · order ${(summary?.execution_order || []).join(' → ') || '—'}</div>
          <div><strong>Symbol / timeframe:</strong> ${summary?.symbol || '—'} · ${summary?.timeframe || '—'}</div>
          <div><strong>Environment:</strong> ${summary?.environment || '—'} · MT5 hint ${summary?.account_environment_detected || 'UNKNOWN'} · Bot ${summary?.bot_status || '—'}</div>
          <div><strong>Session authorization:</strong> ${summary?.session_authorization?.active ? `ACTIVE (${summary?.session_authorization?.scope || summary?.environment || '—'})` : 'Not active'}</div>
          <div><strong>Volume:</strong> ${formatLot(volume.effective_lot, '0.00')} lot · ${summary?.volume?.mode || '—'}</div>
        </div>
        <div class="mt-3 text-slate-400">${summary?.read_only_reason || ''}</div>
      </div>

      <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4">
        <div class="text-xs uppercase tracking-[0.2em] text-slate-500">Signal basis</div>
        <div class="mt-2 leading-6">${summary?.signal_basis || '—'}</div>
        <div class="mt-3 text-xs text-slate-400"><strong>Mandatory:</strong> ${(indicatorBasis.mandatory || []).join(' · ') || '—'}</div>
        <div class="mt-2 text-xs text-slate-400"><strong>Optional:</strong> ${(indicatorBasis.optional || []).join(' · ') || '—'}</div>
        ${params.length ? `<div class="mt-3 grid gap-2 md:grid-cols-2">${params.map((item) => `<div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-2"><div class="text-[11px] uppercase tracking-[0.18em] text-slate-500">${item.label}</div><div class="mt-1 text-sm text-white">${item.value}</div></div>`).join('')}</div>` : ''}
      </div>

      <div class="grid gap-4 lg:grid-cols-2">
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4">
          <div class="text-xs uppercase tracking-[0.2em] text-slate-500">SL / TP behavior</div>
          <div class="mt-2 leading-6">${summary?.sl_tp_behavior || '—'}</div>
          <div class="mt-3 text-xs text-slate-400">Broker min ${formatLot(volume?.broker_limits?.min, '0.00')} · step ${formatLot(volume?.broker_limits?.step, '0.00')} · max ${formatLot(volume?.broker_limits?.max, '0.00')}</div>
        </div>
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4">
          <div class="text-xs uppercase tracking-[0.2em] text-slate-500">Guard / permission status</div>
          <div class="mt-3 space-y-2">${guards.map((item) => `<div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-2"><div class="flex items-center justify-between gap-3"><span class="text-white">${item.label}</span><span class="text-xs font-semibold ${item.status === 'PASS' ? 'text-emerald-300' : item.status === 'BLOCKED' ? 'text-rose-300' : 'text-amber-300'}">${item.status}</span></div><div class="mt-1 text-xs text-slate-400">${item.detail}</div></div>`).join('')}</div>
        </div>
      </div>

      <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4">
        <div class="flex items-center justify-between gap-3"><div class="text-xs uppercase tracking-[0.2em] text-slate-500">Active strategy stack</div><div class="text-xs text-slate-400">Mode ${summary?.strategy_mode || '—'} · order ${(summary?.execution_order || []).join(' → ') || '—'}</div></div>
        <div class="mt-3 space-y-2">${strategies.map((item) => `<div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-3"><div class="flex flex-wrap items-center gap-2"><span class="text-xs font-semibold text-blue-200">P${item.priority}</span><span class="text-xs text-slate-400">${item.style}</span><span class="font-medium text-white">${item.name}</span></div><div class="mt-2 text-xs text-slate-400">${item.code} · ${item.timeframe} · ${item.market}</div></div>`).join('')}</div>
      </div>

      <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4">
        <div class="text-xs uppercase tracking-[0.2em] text-slate-500">Execution policy</div>
        <div class="mt-3 grid gap-2 md:grid-cols-2">
          <div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-2 text-xs text-slate-300">Max total open positions: <span class="text-white">${policy.max_total_open_positions ?? '—'}</span></div>
          <div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-2 text-xs text-slate-300">Max positions per strategy: <span class="text-white">${policy.max_positions_per_strategy ?? '—'}</span></div>
          <div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-2 text-xs text-slate-300">Max positions per symbol: <span class="text-white">${policy.max_positions_per_symbol ?? '—'}</span></div>
          <div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-2 text-xs text-slate-300">Opposite-direction conflict: <span class="text-white">${policy.opposite_signal_policy || '—'}</span></div>
          <div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-2 text-xs text-slate-300">Same-direction stacking: <span class="text-white">${policy.same_direction_stacking ? 'allow' : 'block'}</span></div>
          <div class="rounded-2xl border border-white/10 bg-slate-900/70 px-3 py-2 text-xs text-slate-300">Cooldown: <span class="text-white">${policy.cooldown_seconds ?? 0}s</span></div>
        </div>
      </div>
    </div>
  `;
}

async function submitAction(payload, { reload = true, title = 'Broker action', eyebrow = 'Execution result' } = {}) {
  const data = await postJSON('/api/actions', payload);
  pushToast(title, data.message);
  showMessageModal(title, data.message, eyebrow);
  if (reload) {
    window.setTimeout(() => window.location.reload(), 900);
  }
  return data;
}

function openMoveSlModal(button) {
  const ticket = button.dataset.entityId;
  const currentSl = formatNumber(button.dataset.positionSl);
  const currentTp = formatNumber(button.dataset.positionTp);
  const lot = button.dataset.positionLot || 'Unknown';
  const side = button.dataset.positionSide || 'Unknown';
  const symbol = button.dataset.positionSymbol || 'Unknown';

  openModal({
    eyebrow: 'Broker protection',
    title: `Move SL/TP · ${ticket}`,
    content: `
      <form id="move-sltp-form" class="space-y-4">
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4 text-sm text-slate-400">
          ${symbol} · ${side} · ${lot} lot. Isi minimal satu field. Harga dikirim ke broker apa adanya, jadi cek level stop/freeze.
        </div>
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field"><span>New SL</span><input name="sl" type="number" step="0.01" inputmode="decimal" value="${currentSl}" placeholder="Contoh 3025.50" /></label>
          <label class="field"><span>New TP</span><input name="tp" type="number" step="0.01" inputmode="decimal" value="${currentTp}" placeholder="Contoh 3055.00" /></label>
        </div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white">Send to Broker</button>
        </div>
      </form>
    `,
  });

  document.getElementById('move-sltp-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const sl = form.get('sl')?.toString().trim() || '';
    const tp = form.get('tp')?.toString().trim() || '';
    if (!sl && !tp) {
      pushToast('Validation', 'Isi SL dan/atau TP dulu.');
      return;
    }
    await submitAction({
      action: 'move_sl',
      entity_id: ticket,
      value: JSON.stringify({
        sl: sl || null,
        tp: tp || null,
      }),
    }, { title: 'SL/TP update' });
  });
}

function openPartialCloseModal(button) {
  const ticket = button.dataset.entityId;
  const currentLot = formatNumber(button.dataset.positionLot);
  const symbol = button.dataset.positionSymbol || 'Unknown';
  const side = button.dataset.positionSide || 'Unknown';

  openModal({
    eyebrow: 'Scale out',
    title: `Partial Close · ${ticket}`,
    content: `
      <form id="partial-close-form" class="space-y-4">
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4 text-sm text-slate-400">
          ${symbol} · ${side} · open ${currentLot || 'Unknown'} lot. Volume harus lolos rule broker dan menyisakan lot valid.
        </div>
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field"><span>Close volume</span><input name="volume" type="number" min="0.01" step="0.01" inputmode="decimal" required placeholder="Contoh 0.10" /></label>
          <label class="field"><span>Deviation</span><input name="deviation" type="number" min="0" max="50" step="1" placeholder="Default backend" /></label>
          <label class="field md:col-span-2"><span>Comment</span><input name="comment" maxlength="31" value="Atlas partial close" /></label>
        </div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white">Send to Broker</button>
        </div>
      </form>
    `,
  });

  document.getElementById('partial-close-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await submitAction({
      action: 'partial_close',
      entity_id: ticket,
      value: JSON.stringify({
        volume: form.get('volume'),
        deviation: form.get('deviation'),
        comment: form.get('comment'),
      }),
    }, { title: 'Partial close' });
  });
}

async function confirmStartBot(button) {
  const data = await fetchJSON('/api/runtime-summary');
  const summary = data.runtime_summary || {};
  openModal({
    eyebrow: 'Start bot review',
    title: 'Review runtime config before Start Bot',
    content: `
      <form id="start-bot-form" class="space-y-4">
        ${renderRuntimeSummary(summary)}
        <div class="rounded-2xl border border-dashed border-white/10 bg-slate-950/30 p-3 text-xs leading-5 text-slate-400">Tidak ada field manual di sini. Start Bot akan memakai config backend yang sama seperti summary di atas. Kalau environment = REAL, tombol ini adalah otorisasi session-level bahwa REAL auto-trading boleh berjalan tanpa approval per order sampai Stop/Emergency Stop ditekan.</div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-white">Confirm Start Bot</button>
        </div>
      </form>
    `,
  });

  document.getElementById('start-bot-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const result = await postJSON('/api/actions', { action: 'start_bot', entity_id: null });
    pushToast('Start Bot', result.message);
    showMessageModal('Start Bot', `${result.message}\n\nRuntime: ${summary.strategy_name || '—'} · ${summary.symbol || '—'} · ${formatLot(summary?.volume?.effective_lot, '0.00')} lot`, 'Runtime confirmed');
    window.setTimeout(() => window.location.reload(), 900);
  });
}

async function runAction(button) {
  const action = button.dataset.apiAction;
  const entityId = button.dataset.entityId || null;
  pulseButton(button);

  if (action === 'move_sl') {
    openMoveSlModal(button);
    return;
  }

  if (action === 'partial_close') {
    openPartialCloseModal(button);
    return;
  }

  if (action === 'start_bot') {
    await confirmStartBot(button);
    return;
  }

  const data = await postJSON('/api/actions', { action, entity_id: entityId });
  pushToast('Saved', data.message);

  const modalActions = new Set(['view_rules', 'inspect_indicator', 'open_analytics', 'compare_strategy', 'inspect_performance', 'replay_trade', 'validate_mt5_path']);
  if (modalActions.has(action)) {
    showMessageModal('Atlas insight', data.message);
    return;
  }

  window.setTimeout(() => window.location.reload(), 260);
}

function statusClass(enabled) {
  return enabled
    ? 'rounded-full px-2.5 py-1 text-[11px] font-semibold bg-emerald-500/15 text-emerald-300'
    : 'rounded-full px-2.5 py-1 text-[11px] font-semibold bg-rose-500/15 text-rose-300';
}

async function handleToggle(input) {
  const kind = input.dataset.toggleKind;
  const code = input.dataset.code;
  const prev = !input.checked;
  try {
    const data = await postJSON(`/api/${kind}s/${code}/toggle`, { enabled: input.checked });
    const badge = document.querySelector(`[data-status-for="${input.id}"]`);
    if (badge) {
      badge.textContent = input.checked ? 'ON' : 'OFF';
      badge.className = statusClass(input.checked);
    }
    pushToast(code, data.message);
  } catch (error) {
    input.checked = prev;
    pushToast('Toggle failed', error.message);
  }
}

async function openStrategyEditor(code) {
  const strategy = await fetchJSON(`/api/strategies/${code}`);
  openModal({
    eyebrow: 'Strategy editor',
    title: strategy.name,
    content: `
      <form id="strategy-form" class="space-y-4">
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field"><span>Name</span><input name="name" value="${strategy.name}" required /></label>
          <label class="field"><span>Priority</span><input name="priority" type="number" value="${strategy.priority}" required /></label>
          <label class="field"><span>Timeframe</span><input name="timeframe" value="${strategy.timeframe}" required /></label>
          <label class="field"><span>Market</span><input name="market" value="${strategy.market}" required /></label>
          <label class="field md:col-span-2"><span>Description</span><textarea name="description" rows="4" required>${strategy.description}</textarea></label>
          <label class="field"><span>RR profile</span><input name="rr" value="${strategy.rr}" required /></label>
        </div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white">Save Strategy</button>
        </div>
      </form>
    `,
  });

  document.getElementById('strategy-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries(form.entries());
    payload.priority = Number(payload.priority);
    const data = await postJSON(`/api/strategies/${code}`, payload, 'PUT');
    pushToast('Strategy saved', data.message);
    closeModal();
    window.setTimeout(() => window.location.reload(), 180);
  });
}

async function openIndicatorEditor(code) {
  const indicator = await fetchJSON(`/api/indicators/${code}`);
  openModal({
    eyebrow: 'Indicator editor',
    title: indicator.name,
    content: `
      <form id="indicator-form" class="space-y-4">
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field"><span>Name</span><input name="name" value="${indicator.name}" required /></label>
          <label class="field"><span>Role</span><input name="role" value="${indicator.role}" required /></label>
          <label class="field md:col-span-2"><span>Function</span><textarea name="function" rows="4" required>${indicator.function}</textarea></label>
          <label class="field md:col-span-2"><span>Parameters</span><input name="params" value="${indicator.params}" required /></label>
        </div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white">Save Indicator</button>
        </div>
      </form>
    `,
  });

  document.getElementById('indicator-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries(form.entries());
    const data = await postJSON(`/api/indicators/${code}`, payload, 'PUT');
    pushToast('Indicator saved', data.message);
    closeModal();
    window.setTimeout(() => window.location.reload(), 180);
  });
}

async function openMt5Editor() {
  const data = await fetchJSON('/api/mt5/discovery');
  const mt5 = data.mt5;
  openModal({
    eyebrow: 'MT5 readiness',
    title: 'MT5 terminal config',
    content: `
      <form id="mt5-form" class="space-y-4">
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4 text-sm text-slate-400">
          Auto-detect sekarang aman scan lokasi umum. Kamu bisa override manual kalau tahu path exact terminal64.exe.
        </div>
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field md:col-span-2"><span>Terminal path</span><input name="terminal_path" value="${mt5.terminal_path || ''}" placeholder="C:/Program Files/MetaTrader 5/terminal64.exe" /></label>
          <label class="field"><span>Login label</span><input name="login" value="${mt5.account.login || ''}" placeholder="demo-session-active" /></label>
          <label class="field"><span>Server</span><input name="server" value="${mt5.account.server || ''}" placeholder="Broker-Demo" /></label>
          <label class="field md:col-span-2"><span>Notes</span><textarea name="notes" rows="4" placeholder="Contoh: MT5 sudah login demo, tinggal bind path terminal.">${mt5.login_state_hint || ''}</textarea></label>
        </div>
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4">
          <div class="text-xs uppercase tracking-[0.24em] text-slate-500">Detected candidates</div>
          <div class="mt-3 space-y-2 text-sm text-slate-300">
            ${(mt5.detected_paths || []).length ? mt5.detected_paths.map((item) => `<div class="rounded-xl border border-white/10 bg-slate-900/70 px-3 py-2 break-all">${item}</div>`).join('') : '<div class="text-slate-400">Belum ada candidate path yang terdeteksi.</div>'}
          </div>
        </div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white">Save MT5 Config</button>
        </div>
      </form>
    `,
  });

  document.getElementById('mt5-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries(form.entries());
    const saved = await postJSON('/api/mt5/config', payload, 'PUT');
    pushToast('MT5 config', saved.message);
    closeModal();
    window.setTimeout(() => window.location.reload(), 180);
  });
}


async function openOperatorConfigEditor() {
  const state = await fetchJSON('/api/state');
  const summary = (state.runtime_summary || {}).operator_controls || {};
  const strategies = state.strategies || [];
  const indicatorNames = [...new Set((state.indicators || []).map((item) => item.name))];
  const selectedCodes = Array.isArray(summary.selected_strategy_codes) ? summary.selected_strategy_codes : [];
  const executionPolicy = summary.execution_policy || {};
  openModal({
    eyebrow: 'Operator-safe config',
    title: 'Volume / strategy / indicator mode',
    content: `
      <form id="operator-config-form" class="space-y-4">
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4 text-sm text-slate-400">Panel ini jadi path resmi operator untuk pilih environment DEMO/REAL, ubah volume, pilih strategy stack, pilih beberapa strategy sekaligus, dan atur execution policy multi-strategy. Semua perubahan disimpan di backend dan langsung muncul di runtime summary.</div>
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field"><span>Environment</span><select name="selected_environment"><option value="DEMO" ${summary.selected_environment === 'REAL' ? '' : 'selected'}>DEMO</option><option value="REAL" ${summary.selected_environment === 'REAL' ? 'selected' : ''}>REAL</option></select><small class="mt-2 block text-xs text-slate-500">REAL harus dipilih eksplisit. Start Bot nanti menjadi otorisasi session-level untuk REAL auto-trading.</small></label>
          <label class="field"><span>Volume (lot)</span><input name="volume_lot" type="number" min="0.01" max="100" step="0.01" value="${formatLot(summary.volume_lot, '0.01')}" required /></label>
          <label class="field"><span>Strategy mode</span><select name="strategy_mode"><option value="stack" ${summary.strategy_mode === 'stack' ? 'selected' : ''}>Use enabled stack</option><option value="multi_stack" ${summary.strategy_mode === 'multi_stack' ? 'selected' : ''}>Selected multi-strategy stack</option><option value="single" ${summary.strategy_mode === 'single' ? 'selected' : ''}>Single strategy only</option></select></label>
          <label class="field"><span>Primary strategy</span><select name="strategy_code">${strategies.map((item) => `<option value="${item.code}" ${summary.strategy_code === item.code ? 'selected' : ''}>${item.code} · ${item.name}</option>`).join('')}</select></label>
          <label class="field md:col-span-2"><span>Selected strategies (multi mode)</span><select name="selected_strategy_codes" multiple size="${Math.min(Math.max(strategies.length, 3), 6)}">${strategies.map((item) => `<option value="${item.code}" ${selectedCodes.includes(item.code) ? 'selected' : ''}>P${item.priority} · ${item.code} · ${item.name}</option>`).join('')}</select><small class="mt-2 block text-xs text-slate-500">Mode multi-stack akan scan dan eksekusi sesuai urutan priority strategy yang dipilih di sini.</small></label>
          <label class="field"><span>Indicator mode</span><select name="indicator_mode"><option value="strategy_default" ${summary.indicator_mode === 'strategy_default' ? 'selected' : ''}>Strategy default stack</option><option value="single_indicator_review" ${summary.indicator_mode === 'single_indicator_review' ? 'selected' : ''}>Single-indicator review only</option></select></label>
          <label class="field"><span>Single indicator</span><select name="single_indicator">${indicatorNames.map((item) => `<option value="${item}" ${summary.single_indicator === item ? 'selected' : ''}>${item}</option>`).join('')}</select></label>
          <label class="field"><span>Max total open positions</span><input name="max_total_open_positions" type="number" min="1" max="10" step="1" value="${executionPolicy.max_total_open_positions ?? 2}" required /></label>
          <label class="field"><span>Max positions per strategy</span><input name="max_positions_per_strategy" type="number" min="1" max="10" step="1" value="${executionPolicy.max_positions_per_strategy ?? 1}" required /></label>
          <label class="field"><span>Max positions per symbol</span><input name="max_positions_per_symbol" type="number" min="1" max="10" step="1" value="${executionPolicy.max_positions_per_symbol ?? 2}" required /></label>
          <label class="field"><span>Opposite-direction conflict</span><select name="opposite_signal_policy"><option value="block" ${(executionPolicy.opposite_signal_policy || 'block') === 'block' ? 'selected' : ''}>block opposite overlap</option><option value="allow" ${(executionPolicy.opposite_signal_policy || 'block') === 'allow' ? 'selected' : ''}>allow</option></select></label>
          <label class="field"><span>Same-direction stacking</span><select name="same_direction_stacking"><option value="false" ${executionPolicy.same_direction_stacking ? '' : 'selected'}>block</option><option value="true" ${executionPolicy.same_direction_stacking ? 'selected' : ''}>allow</option></select></label>
          <label class="field"><span>Cooldown seconds</span><input name="cooldown_seconds" type="number" min="0" max="3600" step="5" value="${executionPolicy.cooldown_seconds ?? 120}" required /></label>
          <label class="field md:col-span-2"><span>Operator note</span><textarea name="note" rows="3" placeholder="Opsional">${summary.note || ''}</textarea></label>
        </div>
        <div class="rounded-2xl border border-dashed border-white/10 bg-slate-950/30 p-3 text-xs leading-5 text-slate-400">Kalau mau multi-strategy yang rapi: pilih Selected multi-strategy stack, tandai beberapa strategy, lalu set policy limit. Kalau mau pakai 1 indikator: pilih Single-indicator review mode + indicator yang diinginkan. Karena evaluator sekarang masih multi-signal, backend akan blok execution live di mode itu.</div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-fuchsia-500 px-4 py-2 text-sm font-semibold text-white">Save Operator Config</button>
        </div>
      </form>
    `,
  });

  document.getElementById('operator-config-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    const payload = Object.fromEntries(form.entries());
    payload.selected_strategy_codes = Array.from(formEl.querySelector('[name="selected_strategy_codes"]')?.selectedOptions || []).map((option) => option.value);
    payload.volume_lot = Number(payload.volume_lot);
    payload.max_total_open_positions = Number(payload.max_total_open_positions);
    payload.max_positions_per_strategy = Number(payload.max_positions_per_strategy);
    payload.max_positions_per_symbol = Number(payload.max_positions_per_symbol);
    payload.cooldown_seconds = Number(payload.cooldown_seconds);
    payload.same_direction_stacking = payload.same_direction_stacking === 'true';
    const saved = await postJSON('/api/operator-config', payload, 'PUT');
    pushToast('Operator config', saved.message);
    closeModal();
    window.setTimeout(() => window.location.reload(), 220);
  });
}

async function openRiskEditor() {
  const state = await fetchJSON('/api/state');
  const risk = state.risk_profile;
  openModal({
    eyebrow: 'Risk guardrails',
    title: 'Risk profile',
    content: `
      <form id="risk-form" class="space-y-4">
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field"><span>Risk per trade %</span><input name="risk_per_trade_pct" type="number" min="0.01" max="5" step="0.01" value="${risk.risk_per_trade_pct}" required /></label>
          <label class="field"><span>Max daily loss %</span><input name="max_daily_loss_pct" type="number" min="0.1" max="20" step="0.1" value="${risk.max_daily_loss_pct}" required /></label>
          <label class="field"><span>Max open positions</span><input name="max_open_positions" type="number" min="1" max="10" step="1" value="${risk.max_open_positions}" required /></label>
          <label class="field"><span>Spread guard pts</span><input name="spread_guard_pts" type="number" min="1" max="200" step="1" value="${risk.spread_guard_pts}" required /></label>
          <label class="field"><span>Allow scalping</span><select name="allow_scalping"><option value="true" ${risk.allow_scalping ? 'selected' : ''}>true</option><option value="false" ${!risk.allow_scalping ? 'selected' : ''}>false</option></select></label>
          <label class="field"><span>News guard</span><select name="news_guard"><option value="true" ${risk.news_guard ? 'selected' : ''}>true</option><option value="false" ${!risk.news_guard ? 'selected' : ''}>false</option></select></label>
        </div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white">Save Risk</button>
        </div>
      </form>
    `,
  });

  document.getElementById('risk-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries(form.entries());
    payload.risk_per_trade_pct = Number(payload.risk_per_trade_pct);
    payload.max_daily_loss_pct = Number(payload.max_daily_loss_pct);
    payload.max_open_positions = Number(payload.max_open_positions);
    payload.spread_guard_pts = Number(payload.spread_guard_pts);
    payload.allow_scalping = payload.allow_scalping === 'true';
    payload.news_guard = payload.news_guard === 'true';
    const saved = await postJSON('/api/risk-profile', payload, 'PUT');
    pushToast('Risk profile', saved.message);
    closeModal();
    window.setTimeout(() => window.location.reload(), 180);
  });
}

function openTradeFilter() {
  const cards = [...document.querySelectorAll('[data-trade-strategy]')].map((node) => node.dataset.tradeStrategy);
  const uniqueStrategies = [...new Set(cards)];
  const stateNode = document.getElementById('trade-filter-state');
  const currentResult = stateNode?.dataset.result || 'ALL';
  const currentStrategy = stateNode?.dataset.strategy || 'ALL';
  openModal({
    eyebrow: 'Trade filters',
    title: 'Filter trade history',
    content: `
      <form id="trade-filter-form" class="space-y-4">
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field">
            <span>Result</span>
            <select name="result">
              <option value="ALL" ${currentResult === 'ALL' ? 'selected' : ''}>ALL</option>
              <option value="WIN" ${currentResult === 'WIN' ? 'selected' : ''}>WIN</option>
              <option value="LOSS" ${currentResult === 'LOSS' ? 'selected' : ''}>LOSS</option>
              <option value="BE" ${currentResult === 'BE' ? 'selected' : ''}>BE</option>
            </select>
          </label>
          <label class="field">
            <span>Strategy</span>
            <select name="strategy">
              <option value="ALL" ${currentStrategy === 'ALL' ? 'selected' : ''}>ALL</option>
              ${uniqueStrategies.map((item) => `<option value="${item}" ${currentStrategy === item ? 'selected' : ''}>${item}</option>`).join('')}
            </select>
          </label>
        </div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white">Apply Filter</button>
        </div>
      </form>
    `,
  });

  document.getElementById('trade-filter-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries(form.entries());
    const data = await postJSON('/api/trades/filter', payload, 'PUT');
    pushToast('Filter applied', data.message);
    closeModal();
    window.setTimeout(() => window.location.reload(), 180);
  });
}

document.querySelectorAll('[data-api-action]').forEach((button) => {
  button.addEventListener('click', async () => {
    try {
      await runAction(button);
    } catch (error) {
      pushToast('Action failed', error.message);
    }
  });
});

document.querySelectorAll('[data-toggle-kind]').forEach((input) => {
  input.addEventListener('change', () => handleToggle(input));
});

document.querySelectorAll('[data-editor="strategy"]').forEach((button) => {
  button.addEventListener('click', () => openStrategyEditor(button.dataset.code));
});

document.querySelectorAll('[data-editor="indicator"]').forEach((button) => {
  button.addEventListener('click', () => openIndicatorEditor(button.dataset.code));
});

document.querySelectorAll('[data-open-filter]').forEach((button) => {
  button.addEventListener('click', openTradeFilter);
});

document.querySelectorAll('[data-open-editor="mt5"]').forEach((button) => {
  button.addEventListener('click', openMt5Editor);
});

document.querySelectorAll('[data-open-editor="risk"]').forEach((button) => {
  button.addEventListener('click', openRiskEditor);
});

document.querySelectorAll('[data-open-editor="operator-config"]').forEach((button) => {
  button.addEventListener('click', openOperatorConfigEditor);
});

document.addEventListener('click', (event) => {
  const target = event.target;
  if (target instanceof HTMLElement && target.hasAttribute('data-close-modal')) {
    closeModal();
  }
});

document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') closeModal();
});


async function openSignalModal(signalId, executeMode = false) {
  const data = await fetchJSON('/api/signals');
  const signal = (data.signal_engine.queue || []).find((item) => item.id === signalId) || Object.values(data.signal_engine.latest_by_strategy || {}).find((item) => item.id === signalId);
  if (!signal) {
    throw new Error('Signal not found');
  }
  const guidance = signal.volume_guidance || null;
  const recommendedVolume = formatLot(guidance?.recommended_volume, '0.01');
  const defaultVolume = formatLot(guidance?.default_volume ?? guidance?.recommended_volume, '0.01');
  const brokerMin = formatLot(guidance?.broker_limits?.min, '0.01');
  const brokerStep = formatLot(guidance?.broker_limits?.step, '0.01');
  const brokerMax = formatLot(guidance?.broker_limits?.max, '100.00');
  const planSource = signal.plan_source || null;
  const confidenceAudit = signal?.context?.confidence || null;
  openModal({
    eyebrow: executeMode ? 'Supervised confirm' : 'Signal preview',
    title: `${signal.strategy_code} ? ${signal.direction || 'WAIT'}`,
    content: `
      <form id="signal-confirm-form" class="space-y-4">
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4 text-sm text-slate-300">
          <div><strong>Status:</strong> ${signal.status}</div>
          <div class="mt-2"><strong>Approval state:</strong> ${signal.approval_status || 'pending_review'}</div>
          <div class="mt-2"><strong>Confirm state:</strong> ${signal.confirm_status || 'new'}</div>
          <div class="mt-2"><strong>Reason:</strong> ${signal.reason}</div>
          <div class="mt-2"><strong>Plan:</strong> entry ${signal.entry ?? '?'} | SL ${signal.sl ?? '?'} | TP ${signal.tp ?? '?'} | RR ${signal.rr ?? '?'}</div>
          ${confidenceAudit ? `<div class="mt-2"><strong>Confidence:</strong> ${confidenceAudit.score || 0}/100 · passed ${confidenceAudit.passed_count || 0}/${confidenceAudit.factor_count || 0} · RR floor ${confidenceAudit.rr_floor ?? '?'}</div>
          ${(confidenceAudit.reasons || []).length ? `<div class="mt-1 text-xs text-emerald-300">Pass: ${(confidenceAudit.reasons || []).slice(0, 4).join(' · ')}</div>` : ''}
          ${(confidenceAudit.warnings || []).length ? `<div class="mt-1 text-xs text-amber-300">Watch: ${(confidenceAudit.warnings || []).slice(0, 4).join(' · ')}</div>` : ''}` : ''}
          ${planSource ? `<div class="mt-2"><strong>Plan source:</strong> ${planSource.label}</div><div class="mt-1 text-xs text-slate-400">${planSource.detail}</div>` : ''}
          <div class="mt-2 text-amber-300">${(signal.guard_issues || []).length ? `Guard issues: ${signal.guard_issues.join(', ')}` : 'No extra guard issue from evaluator.'}</div>
        </div>
        ${renderVolumeGuidance(guidance, signal)}
        <div class="grid gap-4 md:grid-cols-2">
          <label class="field md:col-span-2">
            <span>Volume (lots, editable)</span>
            <input name="volume" type="number" min="${brokerMin}" max="${brokerMax}" step="${brokerStep}" value="${defaultVolume}" required />
            <small class="mt-2 block text-xs text-slate-500">Broker min ${brokerMin} lot · step ${brokerStep} · max ${brokerMax}. Default diisi dari recommended/default volume Atlas, lalu tetap bisa kamu edit manual.</small>
          </label>
          <label class="field"><span>Deviation</span><input name="deviation" type="number" min="0" max="50" step="1" placeholder="Default backend" /></label>
          <label class="field"><span>Quick reset volume</span><button type="button" id="signal-volume-reset" class="mt-2 rounded-2xl border border-cyan-400/20 bg-cyan-500/10 px-4 py-2 text-sm font-medium text-cyan-100">Use default ${defaultVolume} lot</button></label>
          <label class="field md:col-span-2"><span>Comment</span><input name="comment" maxlength="31" value="${executeMode ? `Sig ${signal.strategy_code}` : `Preview ${signal.strategy_code}`}" /></label>
        </div>
        <div class="rounded-2xl border border-dashed border-white/10 bg-slate-950/30 p-3 text-xs leading-5 text-slate-400">Workflow ini tetap supervised dan demo-safe. Preview tidak mengirim order. Execute tetap butuh signal sudah di-approve operator, MT5 handshake valid, spread lolos guard, dan execution live masih dijaga backend.</div>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl ${executeMode ? 'bg-emerald-500' : 'bg-blue-500'} px-4 py-2 text-sm font-semibold text-white">${executeMode ? 'Confirm supervised execution' : 'Preview with selected volume'}</button>
        </div>
      </form>
    `,
  });

  document.getElementById('signal-volume-reset')?.addEventListener('click', () => {
    const input = document.querySelector('#signal-confirm-form input[name="volume"]');
    if (input) input.value = defaultVolume;
  });

  document.getElementById('signal-confirm-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const selectedVolume = Number(form.get('volume'));
    const payload = {
      volume: selectedVolume,
      deviation: form.get('deviation') ? Number(form.get('deviation')) : null,
      comment: form.get('comment')?.toString() || null,
      mode: executeMode ? 'execute' : 'preview',
      confirm: executeMode,
    };
    const result = await postJSON(`/api/signals/${signalId}/confirm`, payload);
    const outcome = result.confirm_status || result.status;
    const planVolume = result.plan?.volume ?? selectedVolume;
    pushToast(executeMode ? 'Signal confirmed' : 'Signal previewed', `${result.message || outcome} | volume ${formatLot(planVolume)} lot`);
    showMessageModal(
      executeMode ? 'Signal confirmed' : 'Signal preview',
      `${result.message || `Status: ${result.status}`}\nEvaluator: ${result.signal_status || signal.status}\nConfirm state: ${outcome}\nVolume: ${formatLot(planVolume)} lot\nSuggested: ${formatLot(result.plan?.volume_guidance?.recommended_volume ?? guidance?.recommended_volume)} lot`
    );
    window.setTimeout(() => window.location.reload(), 900);
  });
}

document.querySelectorAll('[data-signal-preview]').forEach((button) => {
  button.addEventListener('click', async () => {
    try {
      await openSignalModal(button.dataset.signalPreview, false);
    } catch (error) {
      pushToast('Signal preview failed', error.message);
    }
  });
});

document.querySelectorAll('[data-signal-execute]').forEach((button) => {
  button.addEventListener('click', async () => {
    try {
      await openSignalModal(button.dataset.signalExecute, true);
    } catch (error) {
      pushToast('Signal confirm failed', error.message);
    }
  });
});

async function openSignalDecisionModal(signalId, decision) {
  const data = await fetchJSON('/api/signals');
  const signal = (data.signal_engine.queue || []).find((item) => item.id === signalId) || Object.values(data.signal_engine.latest_by_strategy || {}).find((item) => item.id === signalId);
  if (!signal) throw new Error('Signal not found');
  openModal({
    eyebrow: 'Operator approval',
    title: `${decision === 'approve' ? 'Approve' : 'Reject'} ${signal.strategy_code}`,
    content: `
      <form id="signal-decision-form" class="space-y-4">
        <div class="rounded-2xl border border-white/10 bg-slate-950/50 p-4 text-sm text-slate-300">
          <div><strong>Direction:</strong> ${signal.direction || 'WAIT'}</div>
          <div class="mt-2"><strong>Plan:</strong> entry ${signal.entry ?? '?'} | SL ${signal.sl ?? '?'} | TP ${signal.tp ?? '?'} | RR ${signal.rr ?? '?'}</div>
          <div class="mt-2"><strong>Reason:</strong> ${signal.reason}</div>
        </div>
        ${renderVolumeGuidance(signal.volume_guidance || null, signal)}
        <label class="field"><span>Note</span><textarea name="note" rows="4" placeholder="Catatan operator (opsional)"></textarea></label>
        <div class="flex justify-end gap-3 pt-2">
          <button type="button" data-close-modal class="rounded-2xl border border-white/10 px-4 py-2 text-sm text-slate-300">Cancel</button>
          <button type="submit" class="rounded-2xl ${decision === 'approve' ? 'bg-emerald-500' : 'bg-rose-500'} px-4 py-2 text-sm font-semibold text-white">${decision === 'approve' ? 'Approve signal' : 'Reject signal'}</button>
        </div>
      </form>
    `,
  });
  document.getElementById('signal-decision-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const result = await postJSON(`/api/signals/${signalId}/approval`, { decision, note: form.get('note')?.toString() || null });
    pushToast(`Signal ${decision}`, result.message || decision);
    showMessageModal('Signal approval', result.message || decision);
    window.setTimeout(() => window.location.reload(), 700);
  });
}

document.querySelectorAll('[data-signal-approve]').forEach((button) => {
  button.addEventListener('click', async () => {
    try {
      await openSignalDecisionModal(button.dataset.signalApprove, 'approve');
    } catch (error) {
      pushToast('Signal approval failed', error.message);
    }
  });
});

document.querySelectorAll('[data-signal-reject]').forEach((button) => {
  button.addEventListener('click', async () => {
    try {
      await openSignalDecisionModal(button.dataset.signalReject, 'reject');
    } catch (error) {
      pushToast('Signal reject failed', error.message);
    }
  });
});
