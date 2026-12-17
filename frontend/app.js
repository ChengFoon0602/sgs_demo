/* ============================================================
   三国杀 1v1 数值实验室 · 前端逻辑
   - 所有规则判断来自后端 state.pending / pending.legal，前端只做展示与交互
   - 所有 fetch 路径严格对齐 HANDOFF §4 / backend/app.py
   - 断网/接口失败显示友好提示，不白屏
   ============================================================ */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const POLL_MS = 420;

  /* ---------------- 全局状态 ---------------- */
  let heroes = [];
  let statsData = null;
  let gameId = null;
  let state = null;
  let prevState = null;
  let pollTimer = null;
  let busy = false;
  let lastPendingId = null;
  let lastSetup = { hero_id: null, enemy_id: null, seed: '' };
  let pollFailedShown = false;

  // 当前交互选择（按 pending 生命周期重置）
  let sel = freshSel();
  function freshSel() {
    return { cardId: null, path: 'normal', targets: [], skillId: null,
             skillCards: [], discard: [], responseCard: null, guanxing: {},
             weaponCards: [], zhangbaCards: [] };
  }
  function resetSel() { sel = freshSel(); }

  /* ---------------- 通用工具 ---------------- */
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function fmt(v, digits) {
    if (v == null || v === '' || isNaN(Number(v))) return '—';
    return Number(v).toFixed(digits == null ? 1 : digits);
  }
  function logText(l) {
    if (l == null) return '';
    if (typeof l === 'string') return l;
    return l.text || l.message || l.msg || l.content || '';
  }
  function isRed(card) {
    if (!card) return false;
    const sym = card.suit_symbol || '';
    if (sym && (sym.indexOf('♥') >= 0 || sym.indexOf('♦') >= 0)) return true;
    const s = String(card.suit || '').toLowerCase();
    return /heart|diamond|红|h|d/.test(s);
  }
  function cardNum(c) { return c.number_str || (c.number != null ? String(c.number) : '?'); }
  function cardType(c) {
    const t = String(c.type || c.card_type || '');
    const map = { basic: '基本牌', trick: '锦囊牌', equip: '装备牌', equipment: '装备牌' };
    if (map[t.toLowerCase()]) return map[t.toLowerCase()];
    return t || '牌';
  }
  function phaseLabel(p) {
    if (p == null) return '—';
    const s = String(p);
    const map = {
      prepare: '准备', judge: '判定', draw: '摸牌', play: '出牌',
      discard: '弃牌', finish: '结束', end: '结束',
      PREPARE: '准备', JUDGE: '判定', DRAW: '摸牌', PLAY: '出牌',
      DISCARD: '弃牌', FINISH: '结束', END: '结束',
    };
    return map[s] || s;
  }
  function humanSeat(s) {
    const p = (s && s.players || []).find((x) => x.is_human);
    return p ? p.seat : 0;
  }
  function seatName(s, seat) {
    const p = (s && s.players || []).find((x) => x.seat === seat);
    return p ? (p.hero_name || p.name) : ('座位' + seat);
  }

  /* ---------------- API ---------------- */
  async function request(url, options) {
    let resp;
    try {
      resp = await fetch(url, options);
    } catch (e) {
      throw new Error('无法连接本地服务（请确认已运行 run_demo.bat）');
    }
    let data;
    try { data = await resp.json(); } catch (e) { throw new Error('服务返回了非 JSON 内容 (' + resp.status + ')'); }
    if (!resp.ok || data.ok === false) throw new Error(data.error || ('请求失败 (' + resp.status + ')'));
    return data;
  }
  const apiGet = (url) => request(url);
  function apiPost(url, body) {
    return request(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  }

  let errorRetry = null;
  function showError(msg, retry) {
    $('errorText').textContent = msg;
    errorRetry = retry || null;
    $('errorRetry').classList.toggle('hidden', !retry);
    $('errorBanner').classList.remove('hidden');
    setStatus('err', '出错');
  }
  function clearError() { $('errorBanner').classList.add('hidden'); }
  function setStatus(kind, text) {
    $('statusDot').className = 'status-dot' + (kind ? ' ' + kind : '');
    $('globalStatus').textContent = text;
  }
  let toastTimer = null;
  function toast(msg) {
    $('toast').textContent = msg;
    $('toast').classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => $('toast').classList.add('hidden'), 1800);
  }
  function setBusy(v) {
    busy = v;
    if (v) setStatus('busy', '处理中…');
    else setStatus('', gameId ? '对局进行中' : '就绪');
  }

  /* ---------------- 页签 ---------------- */
  function initTabs() {
    document.querySelectorAll('.tab').forEach((t) => {
      t.addEventListener('click', () => {
        const name = t.dataset.tab;
        document.querySelectorAll('.tab').forEach((x) => {
          const on = x === t;
          x.classList.toggle('active', on);
          x.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        $('viewBattle').classList.toggle('active', name === 'battle');
        $('viewBattle').classList.toggle('hidden', name !== 'battle');
        $('viewStats').classList.toggle('active', name === 'stats');
        $('viewStats').classList.toggle('hidden', name !== 'stats');
        if (name === 'stats' && !statsData) loadStats();
      });
    });
  }
  function gotoStats() {
    document.querySelectorAll('.tab').forEach((x) => {
      const on = x.dataset.tab === 'stats';
      x.classList.toggle('active', on);
      x.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    $('viewBattle').classList.add('hidden');
    $('viewBattle').classList.remove('active');
    $('viewStats').classList.remove('hidden');
    $('viewStats').classList.add('active');
  }
  function gotoBattleAndSetEnemy(heroId) {
    const selEl = $('enemyHero');
    if (Array.from(selEl.options).some((o) => o.value === heroId)) {
      selEl.value = heroId;
      updateHeroMeta();
    } else {
      toast('该武将不在当前 Demo 可选池内');
    }
    document.querySelectorAll('.tab').forEach((x) => {
      const on = x.dataset.tab === 'battle';
      x.classList.toggle('active', on);
      x.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    $('viewStats').classList.add('hidden');
    $('viewStats').classList.remove('active');
    $('viewBattle').classList.remove('hidden');
    $('viewBattle').classList.add('active');
    if (!$('setupScreen').classList.contains('hidden')) {
      // 已在选将页，保持
    }
  }

  /* ---------------- 选将页 ---------------- */
  async function loadHeroes() {
    try {
      const d = await apiGet('/api/heroes');
      heroes = d.heroes || [];
      fillHeroSelects();
      clearError();
    } catch (e) {
      fillHeroSelects();
      showError('无法加载武将列表：' + e.message + '。选将页暂不可用，请检查后端服务。', loadHeroes);
    }
  }
  function fillHeroSelects() {
    const a = $('playerHero'), b = $('enemyHero');
    const prevA = a.value, prevB = b.value;
    a.innerHTML = ''; b.innerHTML = '';
    if (!heroes.length) {
      ['— 无可用武将 —'].forEach((t) => {
        const o = document.createElement('option'); o.value = ''; o.textContent = t; a.appendChild(o); b.appendChild(o.cloneNode(true));
      });
      updateHeroMeta(); return;
    }
    heroes.forEach((h) => {
      const o1 = document.createElement('option'); o1.value = h.id; o1.textContent = h.name;
      const o2 = o1.cloneNode(true);
      a.appendChild(o1); b.appendChild(o2);
    });
    a.value = prevA && heroes.some((h) => h.id === prevA) ? prevA : (heroes.find((h) => h.id === 'zhangliao') || heroes[0]).id;
    b.value = prevB && heroes.some((h) => h.id === prevB) ? prevB : (heroes.find((h) => h.id === 'lvbu') || heroes[1] || heroes[0]).id;
    if (a.value === b.value) b.value = (heroes.find((h) => h.id !== a.value) || heroes[0]).id;
    updateHeroMeta();
  }
  function heroById(id) { return heroes.find((h) => h.id === id) || null; }
  function updateHeroMeta() {
    const set = (selectId, portraitId, wrId, hpId) => {
      const h = heroById($(selectId).value);
      const p = $(portraitId);
      $(wrId).textContent = h && h.winrate_1v1 != null ? fmt(h.winrate_1v1) + '%' : '—';
      $(hpId).textContent = h && h.max_hp != null ? String(h.max_hp) : '—';
      const glyph = h ? h.name.replace(/^界/, '').slice(0, 1) : '?';
      p.querySelector('.portrait-glyph').textContent = glyph;
      p.classList.toggle('has-hero', !!h);
    };
    set('playerHero', 'playerPortrait', 'playerWr', 'playerHp');
    set('enemyHero', 'enemyPortrait', 'enemyWr', 'enemyHp');
  }

  async function startGame() {
    const a = $('playerHero').value, b = $('enemyHero').value;
    if (!a || !b || a === b) { toast('请选择两名不同的武将'); return; }
    const seed = $('seedInput').value.trim();
    const body = { hero_id: a, enemy_id: b };
    if (seed !== '') body.seed = seed;
    lastSetup = { hero_id: a, enemy_id: b, seed: seed };
    setBusy(true);
    $('startBtn').disabled = true;
    try {
      const d = await apiPost('/api/new', body);
      gameId = d.game_id;
      lastPendingId = null;
      resetSel();
      prevState = null;
      applyState(d.state || null, true);
      $('setupScreen').classList.add('hidden');
      $('tableScreen').classList.remove('hidden');
      $('resultOverlay').classList.add('hidden');
      startPolling();
      clearError();
    } catch (e) {
      showError('开始对局失败：' + e.message, startGame);
    } finally {
      setBusy(false);
      $('startBtn').disabled = false;
    }
  }

  function leaveGame() {
    stopPolling();
    gameId = null; state = null; prevState = null; lastPendingId = null;
    resetSel();
    $('resultOverlay').classList.add('hidden');
    $('tableScreen').classList.add('hidden');
    $('setupScreen').classList.remove('hidden');
    setStatus('', '就绪');
  }

  /* ---------------- 轮询 ---------------- */
  function startPolling() { stopPolling(); pollFailedShown = false; pollTimer = setInterval(pollOnce, POLL_MS); }
  function stopPolling() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }
  async function pollOnce() {
    if (!gameId || busy) return;
    try {
      const d = await apiGet('/api/state?game_id=' + encodeURIComponent(gameId));
      if (d.state) applyState(d.state);
      if (!pollFailedShown) { clearError(); }
    } catch (e) {
      if (!pollFailedShown) {
        pollFailedShown = true;
        setStatus('err', '轮询失败');
      }
      // 轮询失败不弹窗刷屏；用户主动操作时给提示
    }
  }

  /* ---------------- 核心渲染 ---------------- */
  function applyState(s, force) {
    if (!s) return;
    if (!force && state && JSON.stringify(s) === JSON.stringify(state)) return;
    const pid = s.pending ? s.pending.id : null;
    if (pid !== lastPendingId) { resetSel(); lastPendingId = pid; }
    state = s;
    renderHUD(s);
    renderZones(s);
    renderSkills(s);
    renderPlayLog(s);
    renderResponseBar(s);
    renderActionBar(s);
    animateDiff(prevState, s);
    prevState = s;
    if (s.finished) { stopPolling(); showResult(s); }
    else if (!s.pending) setStatus('', '等待对手行动…');
    else if (!busy) setStatus('', '轮到你行动');
  }

  function renderHUD(s) {
    $('hudRound').textContent = s.round != null ? s.round : '—';
    $('hudPhase').textContent = phaseLabel(s.phase);
    $('hudDeck').textContent = s.deck_count != null ? s.deck_count : '—';
    $('hudDiscard').textContent = s.discard_count != null ? s.discard_count : '—';
    $('hudSeed').textContent = s.seed != null ? s.seed : '—';
    const firstSeat = s.first_seat != null ? s.first_seat : (s.current_seat != null ? s.current_seat : 0);
    $('hudFirst').textContent = seatName(s, firstSeat);
  }

  function hpOrbs(p) {
    const max = p.max_hp || 0, hp = Math.max(0, p.hp || 0);
    let html = '';
    for (let i = 0; i < max; i++) html += '<span class="hp-orb' + (i < hp ? '' : ' empty') + '"></span>';
    return html || '<span class="hp-orb empty"></span>';
  }
  function equipHtml(eq, opts) {
    const slots = [['weapon', '武器'], ['armor', '防具'], ['horse_minus', '-马'], ['horse_plus', '+马']];
    const clickable = opts && opts.clickable;
    return slots.map(([k, label]) => {
      const v = eq && eq[k];
      let name = '';
      let badge = '';
      if (v && typeof v === 'object') name = v.name || v.card_name || '';
      else if (v) name = String(v);
      if (name) {
        if (k === 'weapon' && v && typeof v === 'object' && v.range != null && v.range !== '') badge = '范围' + v.range;
        else if (k === 'horse_minus') badge = '距离-1';
        else if (k === 'horse_plus') badge = '距离+1';
      }
      const badgeHtml = badge ? '<span class="equip-badge">' + esc(badge) + '</span>' : '';
      const cid = v && typeof v === 'object' && v.id ? v.id : '';
      const cls = 'equip-slot' + (name ? ' filled' : '') + (clickable && cid ? ' selectable' : '');
      return '<div class="' + cls + '"' + (cid ? ' data-equip-id="' + esc(cid) + '"' : '') + '>' +
        label + '：' + esc(name || '—') + badgeHtml + '</div>';
    }).join('');
  }

  function judgeHtml(area) {
    const cards = (area || []).filter(Boolean);
    if (!cards.length) return '<span class="judge-empty">判定区 —</span>';
    return cards.map((c) => {
      const name = (c && (c.name || c.card_name)) || '?';
      return '<div class="judge-card">' + esc(name) + '</div>';
    }).join('');
  }

  function renderZones(s) {
    const me = (s.players || []).find((p) => p.is_human) || (s.players || [])[0];
    const opp = (s.players || []).find((p) => !p.is_human) || (s.players || [])[1];
    const hseat = me ? me.seat : 0;

    if (opp) {
      $('oppName').textContent = opp.hero_name || opp.name || '对手';
      $('oppHp').innerHTML = hpOrbs(opp);
      $('oppEquip').innerHTML = equipHtml(opp.equip || opp.equipment);
      $('oppJudge').innerHTML = judgeHtml(opp.judge_area);
      $('oppAvatar').textContent = (opp.hero_name || '?').replace(/^界/, '').slice(0, 1);
      const n = opp.hand_count != null ? opp.hand_count : (opp.hand || []).length;
      let backs = '';
      for (let i = 0; i < Math.min(n, 12); i++) backs += '<div class="hand-back"></div>';
      $('opponentHand').innerHTML = backs + '<span class="hand-count-badge">' + n + '</span>';
    }
    if (me) {
      $('meName').textContent = (me.hero_name || me.name || '你') + ' · 你';
      $('meHp').innerHTML = hpOrbs(me);
      $('meEquip').innerHTML = equipHtml(me.equip || me.equipment, { clickable: true });
      $('meEquip').querySelectorAll('.equip-slot[data-equip-id]').forEach((el) => {
        el.addEventListener('click', (ev) => { ev.stopPropagation(); onHandCardClick(el.dataset.equipId); });
      });
      $('meJudge').innerHTML = judgeHtml(me.judge_area);
      $('meAvatar').textContent = (me.hero_name || '我').replace(/^界/, '').slice(0, 1);
      renderHand(s, me);
    }

    // 目标高亮
    const info = currentSelectionInfo(s);
    const candidates = info ? candidateSeats(info) : [];
    $('opponentZone').classList.toggle('targetable', candidates.indexOf(opp ? opp.seat : 1) >= 0);
    $('playerZone').classList.toggle('targetable', candidates.indexOf(hseat) >= 0 && info && info.allowSelf);
    $('oppTargetBadge').classList.toggle('hidden', sel.targets.indexOf(opp ? opp.seat : 1) < 0);
    $('meTargetBadge').classList.toggle('hidden', sel.targets.indexOf(hseat) < 0);
    $('opponentZone').classList.toggle('is-turn', s.current_seat === (opp ? opp.seat : 1));
    $('playerZone').classList.toggle('is-turn', s.current_seat === hseat);
  }

  function renderHand(s, me) {
    const pending = s.pending || {};
    const L = getLegal(s);
    const hand = me.hand || [];
    let html = '';
    hand.forEach((c) => {
      const li = L.cards && L.cards[c.id] || {};
      const usable = (pending.type === 'play' && (li.usable === true || c.usable === true ||
                       (li.via_zhangba && li.via_zhangba.usable === true))) ||
                     (pending.type === 'discard');
      const chosen = sel.cardId === c.id || sel.skillCards.indexOf(c.id) >= 0 || sel.discard.indexOf(c.id) >= 0 ||
                     sel.zhangbaCards.indexOf(c.id) >= 0;
      const cls = ['card', isRed(c) ? 'suit-red' : 'suit-black',
                   usable ? 'selectable' : 'unusable', chosen ? 'selected' : ''].join(' ');
      const via = (li.via_wusheng && li.via_wusheng.usable ? '<span class="card-via">武圣</span>' : '') +
                  (li.via_zhangba && li.via_zhangba.usable ? '<span class="card-via">丈八</span>' : '');
      html += '<div class="' + cls + '" data-card-id="' + esc(c.id) + '">' + via +
        '<div class="card-corner"><span class="card-num">' + esc(cardNum(c)) + '</span>' +
        '<span class="card-suit">' + esc(c.suit_symbol || '') + '</span></div>' +
        '<div class="card-name">' + esc(c.name || c.card_name || '') + '</div>' +
        '<div class="card-type">' + esc(cardType(c)) + '</div>' +
        (c.description ? '<div class="card-desc">' + esc(c.description) + '</div>' : '') +
        '</div>';
    });
    $('playerHand').innerHTML = html || '<span class="play-log-empty">（无手牌）</span>';
    $('playerHand').querySelectorAll('.card').forEach((el) => {
      el.addEventListener('click', () => onHandCardClick(el.dataset.cardId));
    });
  }

  function renderSkills(s) {
    const me = (s.players || []).find((p) => p.is_human) || {};
    const L = getLegal(s);
    const skills = me.skills || [];
    let html = '';
    skills.forEach((sk) => {
      const sid = sk.id || sk.skill_id;
      const legalSkill = (L.skills || []).find((x) => (x.skill_id || x.id) === sid);
      const usable = (s.pending && s.pending.type === 'play') &&
                     (sk.usable === true || (legalSkill && legalSkill.usable !== false));
      html += '<button class="skill-btn' + (usable ? '' : ' disabled') + (sel.skillId === sid ? ' active' : '') +
        '" data-skill-id="' + esc(sid) + '">' + esc(sk.name || sid) +
        '<span class="skill-tip">' + esc(sk.description || legalSkill && legalSkill.description || '主动技能') + '</span></button>';
    });
    $('skillRow').innerHTML = html;
    $('skillRow').querySelectorAll('.skill-btn').forEach((el) => {
      el.addEventListener('click', () => onSkillClick(el.dataset.skillId));
    });
  }

  function isJudgeEntry(l) {
    const t = String((l && l.type) || '').toLowerCase();
    const txt = logText(l);
    return /judge|判定|乐不思蜀|兵粮寸断|闪电/.test(t) || /判定|乐不思蜀|兵粮寸断|闪电/.test(txt);
  }
  function aiActionClass(a) {
    const t = String((a && a.type) || '').toLowerCase();
    const txt = logText(a);
    if (isJudgeEntry(a)) return 'judge';
    if (/damage|sha|kill|杀|伤|决斗|万箭|南蛮|损失/.test(t) || /伤害|杀|决斗|万箭|南蛮|损失/.test(txt)) return 'dmg';
    if (/skill|技能|发动|武圣|整军|突袭|英姿|反间|制衡|无双|咆哮|观星|空城/.test(t) ||
        /发动【|技能【/.test(txt)) return 'skill';
    if (/equip|装备/.test(t)) return 'equip';
    if (/heal|桃|回复|治疗/.test(t) || /回复|治疗/.test(txt)) return 'heal';
    return 'sys';
  }
  function aiActionIcon(cls) {
    return { judge: '判', dmg: '伤', skill: '技', equip: '装', heal: '桃', sys: '·' }[cls] || '·';
  }
  function centerLogHtml(log) {
    if (!log || !log.length) return '';
    const seen = new Set();
    const shown = [];
    log.forEach((l, i) => {
      if (!(i >= log.length - 6 || isJudgeEntry(l))) return;
      const key = (l && l.seq != null) ? 's' + l.seq : 'i' + i;
      if (seen.has(key)) return;
      seen.add(key);
      shown.push(l);
    });
    return '<div class="play-log-inner">' + shown.map((l) => {
      const t = logText(l);
      let cls = 'play-line sys';
      if (isJudgeEntry(l)) cls = 'play-line judge';
      else if (/伤|杀|闪|决斗|万箭|南蛮|损失/.test(t)) cls = 'play-line dmg';
      else if (/发动|技能|武圣|整军|突袭|英姿|反间|制衡|无双|咆哮|观星|空城/.test(t)) cls = 'play-line skill';
      else if (/桃|回复|治疗/.test(t)) cls = 'play-line heal';
      return '<div class="' + cls + '">' + esc(t) + '</div>';
    }).join('') + '</div>';
  }

  function renderPlayLog(s) {
    const log = s.log || [];
    const centerHtml = centerLogHtml(log);
    const actions = s.ai_actions || [];
    const aiHtml = actions.length
      ? '<div class="ai-actions"><div class="ai-actions-title">对手行动</div>' +
        actions.map((a) => {
          const cls = aiActionClass(a);
          return '<div class="ai-action ' + cls + '">' +
            '<span class="ai-action-icon">' + esc(aiActionIcon(cls)) + '</span>' +
            '<span class="ai-action-text">' + esc(logText(a)) + '</span></div>';
        }).join('') + '</div>'
      : '';
    if (!centerHtml && !aiHtml) {
      $('playLog').innerHTML = '<div class="play-log-inner"><div class="play-log-empty">对局开始，等待行动…</div></div>';
    } else {
      $('playLog').innerHTML = aiHtml + centerHtml;
      $('playLog').scrollTop = $('playLog').scrollHeight;
    }
    // 折叠战报
    $('battleLog').innerHTML = log.slice(-120).map((l) => {
      const t = logText(l);
      let cls = 'log-entry';
      if (/伤|杀|闪/.test(t)) cls += ' damage';
      else if (/发动|技能/.test(t)) cls += ' skill';
      return '<div class="' + cls + '">' + esc(t) + '</div>';
    }).join('');
    const bl = $('battleLog');
    bl.scrollTop = bl.scrollHeight;
  }

  /* ---------------- 合法性 / 选择 ---------------- */
  function getLegal(s) {
    const p = (s && s.pending) || {};
    if (p.legal) return p.legal;
    if (s && s.legal) return s.legal;
    if (p.cards) return { cards: p.cards, skills: p.skills || [] };
    return { cards: {}, skills: [] };
  }
  function legalForCard(s, cardId) {
    const L = getLegal(s);
    const li = (L.cards && L.cards[cardId]) || {};
    if (li.usable != null || li.target_mode || li.via_wusheng || li.via_zhangba) return li;
    const me = (s.players || []).find((p) => p.is_human) || {};
    const c = (me.hand || []).find((x) => x.id === cardId) || {};
    return { usable: c.usable === true, reason: c.reason || '当前不可用',
             target_mode: 'none', target_sets: [[]] };
  }
  function pathInfo(s, cardId, path) {
    const li = legalForCard(s, cardId);
    if (path === 'wusheng' && li.via_wusheng) return li.via_wusheng;
    if (path === 'zhangba' && li.via_zhangba) return li.via_zhangba;
    return li;
  }
  function availablePaths(s, cardId) {
    const li = legalForCard(s, cardId);
    const out = [];
    if (li.usable === true) out.push('normal');
    if (li.via_wusheng && li.via_wusheng.usable === true) out.push('wusheng');
    if (li.via_zhangba && li.via_zhangba.usable === true) out.push('zhangba');
    return out;
  }
  function pathLabel(p) { return ({ normal: '普通', wusheng: '武圣', zhangba: '丈八' })[p] || p; }
  function candidateSeats(info) {
    const out = [];
    (info.target_sets || []).forEach((set) => (set || []).forEach((x) => { if (out.indexOf(x) < 0) out.push(x); }));
    (info.candidates || []).forEach((x) => { if (out.indexOf(x) < 0) out.push(x); });
    return out;
  }
  function currentSelectionInfo(s) {
    if (!s || !s.pending) return null;
    if (s.pending.type === 'play' && sel.cardId) {
      const info = pathInfo(s, sel.cardId, sel.path) || {};
      return Object.assign({}, info, { allowSelf: candidateSeats(info).indexOf(humanSeat(s)) >= 0 });
    }
    if (s.pending.type === 'play' && sel.skillId) {
      const L = getLegal(s);
      const sk = (L.skills || []).find((x) => (x.skill_id || x.id) === sel.skillId);
      if (!sk) return { target_mode: 'single', target_sets: [], candidates: [], allowSelf: false };
      return Object.assign({}, sk, { target_mode: sk.target_mode || (sk.needs_target ? 'single' : 'none'),
        target_sets: sk.target_sets || [], candidates: sk.candidates || [], allowSelf: false });
    }
    return null;
  }
  function isTargetSetValid(info, targets) {
    if (!info) return false;
    const mode = info.target_mode || (info.target_sets && info.target_sets.length ? 'single' : 'none');
    if (mode === 'none' || !info.target_sets || !info.target_sets.length) {
      const min = info.min_targets || 0, max = info.max_targets != null ? info.max_targets : min;
      return targets.length >= min && targets.length <= max;
    }
    const key = (arr) => arr.slice().sort((a, b) => a - b).join(',');
    return info.target_sets.some((set) => key(set || []) === key(targets));
  }

  function onHandCardClick(cardId) {
    const s = state;
    if (!s || !s.pending) return;
    const type = s.pending.type;
    if (type === 'discard') {
      const i = sel.discard.indexOf(cardId);
      if (i >= 0) sel.discard.splice(i, 1); else sel.discard.push(cardId);
      renderZones(s); renderActionBar(s);
      return;
    }
    if (type === 'play') {
      const me = (s.players || []).find((p) => p.is_human) || {};
      const card = (me.hand || []).find((c) => c.id === cardId) ||
        Object.values(me.equip || me.equipment || {}).find((c) => c && c.id === cardId);
      const paths = availablePaths(s, cardId);

      if (sel.skillId) {
        const L = getLegal(s);
        const sk = (L.skills || []).find((x) => (x.skill_id || x.id) === sel.skillId) || {};
        if (sk.needs_card) {
          const i = sel.skillCards.indexOf(cardId);
          if (i >= 0) sel.skillCards.splice(i, 1); else sel.skillCards.push(cardId);
          renderZones(s); renderActionBar(s);
          return;
        }
        toast('当前技能不需要选牌');
        return;
      }
      if (!paths.length) { toast((card && card.reason) || legalForCard(s, cardId).reason || '此牌当前不可用'); return; }
      if (sel.path === 'zhangba') {
        const li = legalForCard(s, cardId);
        if (!(li.via_zhangba && li.via_zhangba.usable === true)) { toast('此牌不能用于丈八蛇矛'); return; }
        const zi = sel.zhangbaCards.indexOf(cardId);
        if (zi >= 0) sel.zhangbaCards.splice(zi, 1);
        else {
          if (sel.zhangbaCards.length >= 2) { toast('丈八蛇矛需选 2 张手牌'); return; }
          sel.zhangbaCards.push(cardId);
        }
        sel.cardId = sel.zhangbaCards[0] || null;
        sel.targets = [];
        renderZones(s); renderActionBar(s);
        return;
      }
      if (sel.cardId === cardId) { sel.cardId = null; sel.targets = []; sel.path = 'normal'; sel.zhangbaCards = []; }
      else { sel.cardId = cardId; sel.path = paths[0]; sel.targets = [];
             sel.zhangbaCards = paths[0] === 'zhangba' ? [cardId] : [];
             if (paths.length > 1) toast('可在下方切换出牌方式（' + paths.map(pathLabel).join(' / ') + '）'); }
      renderZones(s); renderActionBar(s);
      return;
    }
  }
  function onSkillClick(skillId) {
    const s = state;
    if (!s || !s.pending || s.pending.type !== 'play') { toast('当前不是出牌阶段'); return; }
    const me = (s.players || []).find((p) => p.is_human) || {};
    const sk = (me.skills || []).find((x) => (x.id || x.skill_id) === skillId) || {};
    if (sk.usable === false) { toast('该技能当前不可发动'); return; }
    if (sel.skillId === skillId) { sel.skillId = null; }
    else { sel.skillId = skillId; sel.cardId = null; sel.targets = []; sel.skillCards = []; }
    resetTargetsOnly();
    renderZones(s); renderSkills(s); renderActionBar(s);
  }
  function resetTargetsOnly() { sel.targets = []; }
  function onZoneClick(seat) {
    const s = state;
    if (!s || !s.pending || s.pending.type !== 'play') return;
    const info = currentSelectionInfo(s);
    if (!info) { toast('请先选择一张牌或技能'); return; }
    const cand = candidateSeats(info);
    if (info.target_mode === 'none' || (!cand.length && !info.target_sets.length)) {
      toast('此牌/技能无需选择目标'); return;
    }
    if (cand.length && cand.indexOf(seat) < 0) { toast('非法目标：不在可选范围内'); return; }
    const i = sel.targets.indexOf(seat);
    if (info.target_mode === 'multi' || (info.max_targets || 0) > 1) {
      if (i >= 0) sel.targets.splice(i, 1);
      else if (sel.targets.length < (info.max_targets || cand.length)) sel.targets.push(seat);
      else toast('目标数量已达上限');
    } else {
      sel.targets = i >= 0 ? [] : [seat];
    }
    renderZones(s); renderActionBar(s);
  }

  /* ---------------- 操作条 ---------------- */
  function renderActionBar(s) {
    const hint = $('selectionHint'), box = $('actionButtons');
    const p = s.pending || {};
    let html = '';
    if (!p.type) {
      hint.textContent = s.finished ? '本局已结束' : '等待对手行动…';
      box.innerHTML = ''; return;
    }
    if (p.type === 'play') {
      if (sel.skillId) {
        const L = getLegal(s);
        const sk = (L.skills || []).find((x) => (x.skill_id || x.id) === sel.skillId) || {};
        let txt = '技能【' + esc(sk.name || sel.skillId) + '】';
        if (sk.needs_card) txt += '：已选 ' + sel.skillCards.length + ' 张牌';
        if ((sk.needs_target || sk.target_mode === 'single') && sel.targets.length) txt += '，目标 ' + sel.targets.map((x) => esc(seatName(s, x))).join('、');
        hint.innerHTML = txt + ' · <b>点牌/点目标，再确认</b>';
      } else if (sel.cardId) {
        const me = (s.players || []).find((x) => x.is_human) || {};
        const card = (me.hand || []).find((c) => c.id === sel.cardId) ||
          Object.values(me.equip || me.equipment || {}).find((c) => c && c.id === sel.cardId) || {};
        const info = pathInfo(s, sel.cardId, sel.path) || {};
        let t = '已选【' + esc(card.name || card.card_name || '') + '】';
        if (sel.path === 'zhangba') {
          t = '丈八蛇矛：已选 ' + sel.zhangbaCards.length + ' / 2 张手牌（当杀使用）';
        }
        if (info.target_mode && info.target_mode !== 'none') {
          if (sel.targets.length) {
            t += ' · 目标 ' + sel.targets.map((x) => esc(seatName(s, x))).join('、');
          } else if ((info.min_targets || 0) === 0 && (card.card_name || info.card_name) === '铁索连环') {
            t += ' · <b>不选目标直接确认 = 重铸（弃此牌摸 1 张）</b>';
          } else {
            t += ' · 目标（未选）';
          }
        }
        hint.innerHTML = t;
      } else {
        hint.textContent = '出牌阶段：点手牌 → 点合法目标 → 确认；或点技能；丈八蛇矛可点两张手牌当杀；或结束出牌';
      }
      const paths = sel.cardId ? availablePaths(s, sel.cardId) : [];
      if (paths.length > 1) {
        html += '<button class="btn btn-ghost btn-tiny" data-act="path-normal">' +
          (sel.path === 'normal' ? '● ' : '') + '按牌名出</button>';
        if (paths.indexOf('wusheng') >= 0) {
          html += '<button class="btn btn-ghost btn-tiny" data-act="path-wusheng">' +
            (sel.path === 'wusheng' ? '● ' : '') + '武圣当杀</button>';
        }
        if (paths.indexOf('zhangba') >= 0) {
          html += '<button class="btn btn-ghost btn-tiny" data-act="path-zhangba">' +
            (sel.path === 'zhangba' ? '● ' : '') + '丈八当杀</button>';
        }
      }
      const valid = currentSelectionInfo(s) && isTargetSetValid(currentSelectionInfo(s), sel.targets) &&
        (sel.path === 'zhangba' ? sel.zhangbaCards.length === 2 :
          (sel.cardId || (sel.skillId && (!((getLegal(s).skills || []).find((x) => (x.skill_id || x.id) === sel.skillId) || {}).needs_card || sel.skillCards.length))));
      html += '<button class="btn btn-primary btn-confirm" data-act="confirm"' + (valid ? '' : ' disabled') + '>确认</button>';
      html += '<button class="btn btn-end" data-act="end_play">结束出牌</button>';
    } else if (p.type === 'discard') {
      const need = p.count || 0;
      hint.innerHTML = '弃牌阶段：请选择 <b>' + need + '</b> 张牌弃置（已选 ' + sel.discard.length + '）';
      html += '<button class="btn btn-primary btn-confirm" data-act="discard"' + (sel.discard.length === need ? '' : ' disabled') + '>确认弃牌</button>';
    } else {
      hint.textContent = p.prompt || '等待你的决定…';
    }
    box.innerHTML = html;
    box.querySelectorAll('[data-act]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const a = btn.dataset.act;
        if (a === 'path-normal') { sel.path = 'normal'; sel.targets = []; sel.zhangbaCards = []; renderZones(state); renderActionBar(state); }
        else if (a === 'path-wusheng') { sel.path = 'wusheng'; sel.targets = []; sel.zhangbaCards = []; renderZones(state); renderActionBar(state); }
        else if (a === 'path-zhangba') {
          sel.path = 'zhangba'; sel.targets = [];
          sel.zhangbaCards = sel.cardId ? [sel.cardId] : [];
          renderZones(state); renderActionBar(state);
        }
        else if (a === 'confirm') confirmPlay();
        else if (a === 'discard') submitDiscard();
        else if (a === 'end_play') postAction({ type: 'end_play' });
      });
    });
  }

  /* ---------------- 响应 / 确认窗口 ---------------- */
  const CHOICE_TYPES = ['respond', 'skill_card', 'choose_card', 'show_card', 'huogong_discard'];
  const CONFIRM_TYPES = ['suit', 'guanxing', 'zhuque', 'tuxi', 'confirm', 'confirm_bagua'];
  const WEAPON_TYPES = ['weapon_discard', 'weapon_pick'];

  function renderResponseBar(s) {
    const bar = $('responseBar');
    const p = s.pending || {};
    if (!p.type || (p.type !== 'respond' && CHOICE_TYPES.indexOf(p.type) < 0 &&
        CONFIRM_TYPES.indexOf(p.type) < 0 && WEAPON_TYPES.indexOf(p.type) < 0)) {
      bar.classList.add('hidden'); bar.innerHTML = ''; return;
    }
    let html = '<div class="response-prompt">' + esc(p.prompt || choicePrompt(p.type)) + '</div>';
    if (WEAPON_TYPES.indexOf(p.type) >= 0) {
      const opts = (p.options || []).filter((c) => c && typeof c === 'object');
      const need = p.count || 0;
      const picked = sel.weaponCards;
      html += '<div class="response-prompt">请选择 <b>' + need + '</b> 张牌（已选 ' + picked.length + '）</div>';
      html += '<div class="response-cards">';
      opts.forEach((c) => {
        const chosen = picked.indexOf(c.id) >= 0;
        html += '<div class="card' + (isRed(c) ? ' suit-red' : ' suit-black') + (chosen ? ' selected' : '') +
          '" data-wopt="' + esc(c.id) + '">' +
          '<div class="card-corner"><span class="card-num">' + esc(cardNum(c)) + '</span><span class="card-suit">' + esc(c.suit_symbol || '') + '</span></div>' +
          '<div class="card-name">' + esc(c.name || c.card_name || '') + '</div>' +
          '<div class="card-type">' + esc(cardType(c)) + '</div>' +
          (c.zone ? '<div class="card-desc">' + esc(c.zone) + '</div>' : '') + '</div>';
      });
      html += '</div>';
      if (!opts.length) html += '<div class="response-prompt">（无可选择的牌）</div>';
      html += '<div class="response-buttons">';
      html += '<button class="btn btn-respond" data-act="weapon-use"' +
        (picked.length === need ? '' : ' disabled') + '>发动</button>';
      if (p.can_pass !== false) html += '<button class="btn btn-respond btn-pass" data-act="weapon-pass">不发动</button>';
      html += '</div>';
    } else if (CHOICE_TYPES.indexOf(p.type) >= 0) {
      const opts = p.options || [];
      html += '<div class="response-cards">';
      opts.forEach((c) => {
        if (!c || typeof c !== 'object') {
          html += '<button class="btn btn-respond" data-opt="' + esc(c) + '">' + esc(c) + '</button>'; return;
        }
        const chosen = sel.responseCard === c.id;
        html += '<div class="card' + (isRed(c) ? ' suit-red' : ' suit-black') + (chosen ? ' selected' : '') +
          '" data-opt="' + esc(c.id) + '">' + (c.via_wusheng ? '<span class="card-via">武圣</span>' : '') +
          '<div class="card-corner"><span class="card-num">' + esc(cardNum(c)) + '</span><span class="card-suit">' + esc(c.suit_symbol || '') + '</span></div>' +
          '<div class="card-name">' + esc(c.name || c.card_name || '') + '</div>' +
          '<div class="card-type">' + esc(cardType(c)) + '</div></div>';
      });
      html += '</div><div class="response-buttons">';
      html += '<button class="btn btn-respond" data-act="choose"' + (sel.responseCard == null ? ' disabled' : '') + '>打出</button>';
      if (p.type === 'respond' && p.pass !== false) html += '<button class="btn btn-respond btn-pass" data-act="pass">不出</button>';
      html += '</div>';
    } else if (p.type === 'suit') {
      const suits = p.options || (p.suits || ['spade', 'heart', 'club', 'diamond']);
      const labels = { spade: '♠ 黑桃', heart: '♥ 红桃', club: '♣ 梅花', diamond: '♦ 方块' };
      html += '<div class="response-buttons">';
      suits.forEach((s) => {
        const v = typeof s === 'object' ? (s.value || s.id || s.name) : s;
        html += '<button class="btn btn-respond" data-suit="' + esc(v) + '">' + esc(labels[v] || v) + '</button>';
      });
      html += '</div>';
    } else if (p.type === 'guanxing') {
      const opts = p.options || [];
      html += '<div class="response-cards">';
      opts.forEach((c) => {
        const pos = sel.guanxing[c.id];
        const mark = pos === 'top' ? '【顶】' : pos === 'bottom' ? '【底】' : '';
        html += '<div class="card' + (isRed(c) ? ' suit-red' : ' suit-black') + (pos ? ' selected' : '') +
          '" data-gx="' + esc(c.id) + '">' + (mark ? '<span class="card-via">' + mark + '</span>' : '') +
          '<div class="card-corner"><span class="card-num">' + esc(cardNum(c)) + '</span><span class="card-suit">' + esc(c.suit_symbol || '') + '</span></div>' +
          '<div class="card-name">' + esc(c.name || '') + '</div><div class="card-type">' + esc(cardType(c)) + '</div></div>';
      });
      html += '</div><div class="response-buttons"><button class="btn btn-respond" data-act="guanxing-confirm">确定顺序</button></div>';
    } else if (p.type === 'zhuque' || p.type === 'tuxi' || p.type === 'confirm' || p.type === 'confirm_bagua') {
      html += '<div class="response-buttons">' +
        '<button class="btn btn-respond" data-bool="true">是 / 发动</button>' +
        '<button class="btn btn-respond btn-pass" data-bool="false">否 / 不发动</button></div>';
    }
    bar.innerHTML = html;
    bar.classList.remove('hidden');

    bar.querySelectorAll('[data-wopt]').forEach((el) => el.addEventListener('click', () => {
      const id = el.dataset.wopt;
      const need = p.count || 0;
      const i = sel.weaponCards.indexOf(id);
      if (i >= 0) sel.weaponCards.splice(i, 1);
      else {
        if (sel.weaponCards.length >= need) { toast('最多选择 ' + need + ' 张牌'); return; }
        sel.weaponCards.push(id);
      }
      renderResponseBar(s);
    }));
    bar.querySelectorAll('[data-opt]').forEach((el) => el.addEventListener('click', () => {
      sel.responseCard = sel.responseCard === el.dataset.opt ? null : el.dataset.opt;
      renderResponseBar(s);
    }));
    bar.querySelectorAll('[data-act]').forEach((el) => el.addEventListener('click', () => {
      const a = el.dataset.act;
      if (a === 'choose') submitChoice(p, sel.responseCard);
      else if (a === 'pass') submitChoice(p, null);
      else if (a === 'guanxing-confirm') submitGuanxing(p);
      else if (a === 'weapon-use') submitWeapon(p, true);
      else if (a === 'weapon-pass') submitWeapon(p, false);
    }));
    bar.querySelectorAll('[data-suit]').forEach((el) => el.addEventListener('click', () => {
      submitConfirm({ suit: el.dataset.suit, value: el.dataset.suit });
    }));
    bar.querySelectorAll('[data-bool]').forEach((el) => el.addEventListener('click', () => {
      const v = el.dataset.bool === 'true';
      submitConfirm({ value: v, use: v, pass: !v });
    }));
    bar.querySelectorAll('[data-gx]').forEach((el) => el.addEventListener('click', () => {
      const id = el.dataset.gx;
      const cur = sel.guanxing[id];
      sel.guanxing[id] = cur === 'top' ? 'bottom' : cur === 'bottom' ? null : 'top';
      renderResponseBar(s);
    }));
  }
  function choicePrompt(type) {
    const m = { respond: '请响应', skill_card: '请选择技能所需的牌', choose_card: '请选择一张牌',
      show_card: '请选择要展示的牌', huogong_discard: '请弃置一张同花色牌',
      suit: '请选择花色', guanxing: '观星：点击牌设为「顶 / 底」', zhuque: '是否发动朱雀羽扇？', tuxi: '是否发动突袭？',
      weapon_discard: '是否发动武器效果？', weapon_pick: '是否发动武器效果？' };
    return m[type] || '请做出选择';
  }

  /* ---------------- 动作提交 ---------------- */
  async function postAction(action) {
    if (!gameId || !state) return;
    const pid = state.pending ? state.pending.id : null;
    const payload = Object.assign({}, action);
    payload.pending_id = pid;
    setBusy(true);
    try {
      const d = await apiPost('/api/action', {
        game_id: gameId,
        pending_id: pid,
        action: payload,
      });
      if (d.error && !d.ok) throw new Error(d.error);
      if (d.state) applyState(d.state);
      else await pollOnce();
      clearError();
    } catch (e) {
      showError('操作失败：' + e.message, () => postAction(action));
    } finally {
      setBusy(false);
    }
  }

  function confirmPlay() {
    const s = state;
    if (!s || !s.pending || s.pending.type !== 'play') return;
    if (sel.skillId) {
      const L = getLegal(s);
      const sk = (L.skills || []).find((x) => (x.skill_id || x.id) === sel.skillId) || {};
      const needTarget = sk.needs_target || sk.target_mode === 'single';
      if (needTarget && !isTargetSetValid(currentSelectionInfo(s), sel.targets)) { toast('请选择合法目标'); return; }
      if (sk.needs_card && !sel.skillCards.length) { toast('请先选择手牌'); return; }
      flyCard(sk.name || sel.skillId, null, sel.targets[0]);
      postAction({ type: 'use_skill', skill_id: sel.skillId, card_ids: sel.skillCards.slice(), target_ids: sel.targets.slice() });
      return;
    }
    if (!sel.cardId) { toast('请先选择手牌'); return; }
    const info = currentSelectionInfo(s);
    if (!isTargetSetValid(info, sel.targets)) { toast('请选择合法的出牌目标'); return; }
    const action = { type: 'play_card', card_id: sel.cardId, target_ids: sel.targets.slice() };
    if (sel.path === 'wusheng') { action.via = 'wusheng'; action.skill_id = 'wusheng'; }
    if (sel.path === 'zhangba') {
      if (sel.zhangbaCards.length !== 2) { toast('丈八蛇矛需选 2 张手牌'); return; }
      action.card_id = sel.zhangbaCards[0];
      action.card_ids = sel.zhangbaCards.slice();
      action.via = 'zhangba';
    }
    flyCard(null, sel.cardId, sel.targets[0]);
    sel.cardId = null; sel.targets = [];
    sel.zhangbaCards = [];
    postAction(action);
  }
  function submitDiscard() {
    const p = state.pending || {};
    if (sel.discard.length !== (p.count || 0)) { toast('弃牌数量不符'); return; }
    const ids = sel.discard.slice();
    sel.discard = [];
    postAction({ type: 'discard', card_ids: ids });
  }
  function submitChoice(p, cardId) {
    if (cardId == null && p.type !== 'respond') { toast('请选择一张牌'); return; }
    // 卡片类请求统一用 respond 提交 card_id，并附带 pending 类型字段兜底
    postAction({ type: 'respond', card_id: cardId, pending_type: p.type,
      value: cardId, pass: cardId == null });
  }
  function submitConfirm(fields) {
    // confirm 类：尽量把可能的字段都带上，后端取所需
    postAction(Object.assign({ type: 'confirm' }, fields));
  }
  function submitWeapon(p, use) {
    const need = p.count || 0;
    if (use && sel.weaponCards.length !== need) { toast('请选择 ' + need + ' 张牌'); return; }
    const ids = use ? sel.weaponCards.slice() : [];
    sel.weaponCards = [];
    postAction({ type: 'weapon', weapon: p.weapon, use: !!use, card_ids: ids });
  }
  function submitGuanxing(p) {
    const opts = p.options || [];
    const top = opts.filter((c) => sel.guanxing[c.id] === 'top').map((c) => c.id);
    const bottom = opts.filter((c) => sel.guanxing[c.id] === 'bottom').map((c) => c.id);
    const undecided = opts.filter((c) => !sel.guanxing[c.id]).map((c) => c.id);
    if (undecided.length) {
      // 未指定的牌按原顺序置于底部
      bottom.push.apply(bottom, undecided);
    }
    postAction({ type: 'confirm', top_ids: top, bottom_ids: bottom, order: top.concat(bottom) });
  }

  /* ---------------- 结束遮罩 ---------------- */
  function showResult(s) {
    const hseat = humanSeat(s);
    const win = s.winner_seat === hseat;
    const card = $('resultOverlay').querySelector('.result-card');
    card.classList.toggle('win', win);
    card.classList.toggle('lose', !win);
    $('resultCrown').textContent = win ? '✦' : '✧';
    $('resultTitle').textContent = win ? '胜利' : (s.winner_seat === -1 ? '平局' : '败北');
    $('resultSubtitle').textContent = '第 ' + (s.round || '—') + ' 轮 · ' +
      (s.winner_seat === -1 ? '无人存活' : (seatName(s, s.winner_seat) + ' 获胜')) +
      ' · 种子 ' + (s.seed != null ? s.seed : '—');

    const stats = s.stats || {};
    const log = (s.log || []).map(logText).join('\n');
    const pick = (keys, fallback) => {
      for (const k of keys) if (stats[k] != null) return stats[k];
      return fallback;
    };
    const cnt = (re) => (log.match(re) || []).length;
    const rows = [
      ['造成伤害', pick(['damage', 'damage_dealt'], cnt(/造成伤害|造成\s*\d+\s*点伤害/g))],
      ['出杀次数', pick(['sha_count', 'sha'], cnt(/【杀】|使用杀/g))],
      ['技能发动', pick(['skill_count', 'skills'], cnt(/发动【|技能【/g))],
      ['本局轮数', s.round != null ? s.round : '—'],
    ];
    $('resultStats').innerHTML = rows.map((r) =>
      '<div class="rstat"><span class="rs-label">' + esc(r[0]) + '</span><b>' + esc(r[1]) + '</b></div>').join('');
    $('replayBtn').classList.toggle('hidden', !lastSetup.seed);
    $('resultOverlay').classList.remove('hidden');
  }

  /* ---------------- 动画特效 ---------------- */
  function centerOf(id) {
    const el = $(id);
    if (!el) return { x: window.innerWidth / 2, y: window.innerHeight / 2 };
    const r = el.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }
  function floatDamage(amount, seat) {
    const c = centerOf(seat === 0 ? 'meAvatar' : 'oppAvatar');
    const el = document.createElement('div');
    el.className = 'fx-damage';
    el.textContent = '-' + amount;
    el.style.left = c.x + 'px'; el.style.top = (c.y - 24) + 'px';
    $('fxLayer').appendChild(el);
    setTimeout(() => el.remove(), 1050);
  }
  function floatSkill(text) {
    const c = centerOf('playLog');
    const el = document.createElement('div');
    el.className = 'fx-skill';
    el.textContent = '【技能发动】';
    el.style.left = c.x + 'px'; el.style.top = (c.y - 50) + 'px';
    $('fxLayer').appendChild(el);
    setTimeout(() => el.remove(), 1250);
  }
  function shakeScreen() {
    const app = $('app');
    app.classList.remove('shake');
    void app.offsetWidth;
    app.classList.add('shake');
    setTimeout(() => app.classList.remove('shake'), 500);
  }
  function flyCard(cardName, fromCardId, toSeat) {
    let start;
    if (fromCardId) {
      const el = document.querySelector('[data-card-id="' + CSS.escape(String(fromCardId)) + '"]');
      if (el) { const r = el.getBoundingClientRect(); start = { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }
    }
    if (!start) start = centerOf('playerHand');
    const end = centerOf(toSeat === 0 || toSeat == null ? 'meAvatar' : 'oppAvatar');
    const el = document.createElement('div');
    el.className = 'fx-card';
    el.textContent = cardName ? String(cardName).slice(0, 4) : '出牌';
    el.style.left = (start.x - 27) + 'px'; el.style.top = (start.y - 39) + 'px';
    $('fxLayer').appendChild(el);
    requestAnimationFrame(() => {
      el.style.transform = 'translate(' + (end.x - start.x) + 'px,' + (end.y - start.y) + 'px) scale(.6)';
      el.style.opacity = '0.1';
    });
    setTimeout(() => el.remove(), 540);
  }
  function animateDiff(prev, s) {
    if (!prev || !prev.players || !s.players) return;
    const hseat = humanSeat(s);
    prev.players.forEach((p, i) => {
      const cur = s.players[i];
      if (!cur) return;
      if (cur.hp < p.hp) {
        shakeScreen();
        floatDamage(p.hp - cur.hp, cur.seat);
      }
    });
    const oldLog = prev.log || [], newLog = s.log || [];
    if (newLog.length > oldLog.length) {
      const fresh = newLog.slice(oldLog.length).map(logText).join(' ');
      if (/发动|技能|武圣|整军|突袭|英姿|反间|制衡|无双|咆哮|观星|空城/.test(fresh)) floatSkill(fresh);
    }
    // 回合横幅：轮次变化或当前行动方变化
    if (prev.round !== s.round || prev.current_seat !== s.current_seat) {
      showBanner((seatName(s, s.current_seat) || '回合') + ' 的回合');
    }
  }
  function showBanner(text) {
    const b = $('turnBanner');
    b.textContent = text;
    b.classList.remove('hidden');
    b.style.animation = 'none'; void b.offsetWidth; b.style.animation = '';
    clearTimeout(showBanner._t);
    showBanner._t = setTimeout(() => b.classList.add('hidden'), 1500);
  }

  /* ---------------- 数值面板 ---------------- */
  async function loadStats() {
    try {
      const d = await apiGet('/api/stats');
      statsData = d;
      renderStats(d);
      clearError();
    } catch (e) {
      document.querySelectorAll('.rank-bars, .cmp-result, .variant-bars, .rank-list-2v2').forEach((el) => {
        el.innerHTML = '<div class="loading-line">数值加载失败：' + esc(e.message) + '</div>';
      });
      showError('数值面板加载失败：' + e.message, loadStats);
    }
  }
  function renderStats(d) {
    /* 卡片1 */
    $('hp4v3').textContent = fmt(d.hp && d.hp['4v3']) + '%';
    $('hp3v4').textContent = fmt(100 - (d.hp && d.hp['4v3'] || 0)) + '%';
    $('firstWr').textContent = fmt(d.hp && d.hp.first) + '%';
    const rank = d.ranking_1v1 || [];
    $('rankBars1v1').innerHTML = rank.map((r) => {
      const w = Math.min(100, (r.winrate || 0) / 80 * 100);
      return '<div class="rank-row" data-hero="' + esc(r.id) + '" title="设为对手">' +
        '<span class="rank-name">' + esc(r.name) + '</span>' +
        '<span class="rank-track"><span class="rank-fill' + (r.is_3hp ? ' three' : '') + '" style="width:' + w + '%"></span></span>' +
        '<span class="rank-num">' + fmt(r.winrate) + '%</span></div>';
    }).join('');
    $('rankBars1v1').querySelectorAll('.rank-row').forEach((el) =>
      el.addEventListener('click', () => gotoBattleAndSetEnemy(el.dataset.hero)));

    /* 卡片2 */
    const cmp = d.compare_1v1_2v2 || [];
    ['cmpA', 'cmpB'].forEach((id) => {
      $(id).innerHTML = cmp.map((r) => '<option value="' + esc(r.id) + '">' + esc(r.name) + '</option>').join('');
    });
    $('cmpA').value = cmp.some((r) => r.id === 'zhangliao') ? 'zhangliao' : (cmp[0] && cmp[0].id) || '';
    $('cmpB').value = cmp.some((r) => r.id === 'zhugeliang') ? 'zhugeliang' : (cmp[1] && cmp[1].id) || '';
    $('spearmanVal').textContent = fmt(d.spearman, 3);
    const cd = cmp.find((r) => r.id === 'chendao');
    $('chendaoWr').textContent = cd && cd.wr_1v1 != null ? fmt(cd.wr_1v1) + '%' : '54.9%';
    ['cmpA', 'cmpB'].forEach((id) => $(id).addEventListener('change', renderCmpResult));
    renderCmpResult();

    /* 卡片3 */
    const g = d.guanyu || {};
    const variants = g.variants || [];
    const maxWr = Math.max.apply(null, variants.map((v) => v.winrate || 0).concat([1]));
    $('variantBars').innerHTML = variants.map((v) => {
      const h = Math.max(4, (v.winrate || 0) / 100 * 100);
      return '<div class="variant' + (v.key === 'jieguanyu' ? ' best' : '') + '">' +
        '<div class="variant-bar" style="height:' + h + '%"><span class="v-wr">' + fmt(v.winrate) + '%</span></div>' +
        '<div class="variant-label">' + esc(v.label) + '</div></div>';
    }).join('');
    const dec = g.decomp || {};
    $('decompLine').innerHTML = '武圣 <b>+' + fmt(dec.wusheng) + '</b> · 整军 <b>+' + fmt(dec.zhengjun) +
      '</b> · 双技能 <b>+' + fmt(dec.both) + '</b>（百分点）';
    const deck = g.deck || {};
    $('deckTotal').textContent = (deck.total != null ? deck.total : 126) + ' 张';
    const redPct = deck.red_pct != null ? deck.red_pct : 46.8;
    $('deckBar').innerHTML = '<div class="deck-seg red" style="width:' + redPct + '%">红 ' + (deck.red != null ? deck.red : 59) + '</div>' +
      '<div class="deck-seg black" style="width:' + (100 - redPct) + '%">黑 ' + (deck.black != null ? deck.black : 67) + '</div>';
    $('deckLegend').innerHTML = '<span>红 ' + fmt(redPct) + '%</span><span>黑 ' + fmt(100 - redPct) + '%</span>' +
      '<span>杀 ' + (deck.sha != null ? deck.sha : 34) + ' 张</span>';
    $('handSha').textContent = fmt(g.hand4 && g.hand4.sha) + '%';
    $('handWu').textContent = fmt(g.hand4 && g.hand4.wusheng) + '%';

    /* 卡片4 */
    const r2 = (d.ranking_2v2 || []).slice(0, 8);
    $('rank2v2').innerHTML = r2.map((r, i) =>
      '<div class="r2-row"><span class="r2-idx">' + (i + 1) + '</span>' +
      '<span class="r2-name">' + esc(r.name) + '</span>' +
      '<span class="r2-track"><span class="r2-fill" style="width:' + Math.min(100, (r.winrate || 0) / 65 * 100) + '%"></span></span>' +
      '<span class="r2-num">' + fmt(r.winrate) + '%</span></div>').join('');
    $('marginBars').innerHTML = (d.hp_marginal || []).map((m) =>
      '<div class="margin-row"><span class="m-label"><span>' + esc(m.label) + '</span><b>' + fmt(m.winrate) + '%</b></span>' +
      '<span class="margin-track"><span class="margin-fill" style="width:' + Math.min(100, (m.winrate || 0) / 55 * 100) + '%"></span></span></div>').join('');
    const sy = d.synergy || {};
    $('synergyName').textContent = sy.name || '诸葛亮 + 界张辽';
    $('synergyDelta').textContent = '+' + fmt(sy.delta_pp) + 'pp';
    $('synergyZ').textContent = 'z = +' + fmt(sy.z);
  }
  function renderCmpResult() {
    const d = statsData;
    if (!d) return;
    const cmp = d.compare_1v1_2v2 || [];
    const a = cmp.find((r) => r.id === $('cmpA').value);
    const b = cmp.find((r) => r.id === $('cmpB').value);
    if (!a || !b) { $('cmpResult').innerHTML = '<div class="loading-line">无对比数据</div>'; return; }
    const bar = (label, val, cls) => '<div class="cmp-bar-row"><span class="cmp-tag">' + label + '</span>' +
      '<span class="cmp-bar-track"><span class="cmp-bar-fill ' + cls + '" style="width:' + Math.min(100, (val || 0) / 80 * 100) + '%"></span></span>' +
      '<b>' + fmt(val) + '%</b></div>';
    function heroBlock(r) {
      const delta = r.wr_2v2 != null ? (r.wr_2v2 - r.wr_1v1) : null;
      return '<div class="cmp-hero"><div class="cmp-name">' + esc(r.name) + '</div><div class="cmp-bars">' +
        bar('1v1', r.wr_1v1, 'w1') + bar('2v2', r.wr_2v2, 'w2') + '</div>' +
        '<div class="cmp-delta">2v2 − 1v1：<b class="' + (delta > 0 ? 'delta-pos' : delta < 0 ? 'delta-neg' : '') + '">' +
        (delta == null ? '—' : (delta > 0 ? '+' : '') + fmt(delta) + 'pp') + '</b></div></div>';
    }
    $('cmpResult').innerHTML = heroBlock(a) + '<div class="cmp-vs">VS</div>' + heroBlock(b);
  }

  /* ---------------- 事件绑定 & 启动 ---------------- */
  function init() {
    initTabs();
    $('playerHero').addEventListener('change', updateHeroMeta);
    $('enemyHero').addEventListener('change', updateHeroMeta);
    $('startBtn').addEventListener('click', startGame);
    $('backToSetupBtn').addEventListener('click', leaveGame);
    $('logToggle').addEventListener('click', () => $('battleLogPanel').classList.toggle('open'));
    $('errorClose').addEventListener('click', () => { clearError(); });
    $('errorRetry').addEventListener('click', () => { const f = errorRetry; clearError(); if (f) f(); });
    $('replayBtn').addEventListener('click', () => {
      const seed = lastSetup.seed || (state && state.seed != null ? String(state.seed) : '');
      $('seedInput').value = seed;
      $('playerHero').value = lastSetup.hero_id || $('playerHero').value;
      $('enemyHero').value = lastSetup.enemy_id || $('enemyHero').value;
      leaveGame();
      startGame();
    });
    $('backBtn').addEventListener('click', leaveGame);
    // 点击牌桌区域（目标选择）
    $('opponentZone').addEventListener('click', () => {
      const opp = (state && state.players || []).find((p) => !p.is_human);
      if (opp) onZoneClick(opp.seat);
    });
    $('playerZone').addEventListener('click', (e) => {
      // 避开手牌/技能按钮自身的点击
      if (e.target.closest('.card') || e.target.closest('.skill-btn')) return;
      const me = (state && state.players || []).find((p) => p.is_human);
      if (me) onZoneClick(me.seat);
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        if (!$('errorBanner').classList.contains('hidden')) clearError();
      }
    });
    loadHeroes();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
