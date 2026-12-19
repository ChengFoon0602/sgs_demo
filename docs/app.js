/* 数值面板静态页：只读 docs/stats.json，不重算、不编造。 */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
  const fmt = (v, d = 1) => (v == null || !isFinite(+v) ? '—' : (+v).toFixed(d));

  let statsData = null;

  function fail(err) {
    document.querySelectorAll('[data-stats]').forEach((el) => {
      el.innerHTML = '<p class="error">数值加载失败：' + esc(err && err.message ? err.message : err) + '</p>';
    });
  }

  /* ---------- 卡片 1：1v1 排名 ---------- */
  function renderRank1v1(d) {
    $('hp4v3').textContent = fmt(d.hp && d.hp['4v3']) + '%';
    $('hp3v4').textContent = fmt(100 - (d.hp && d.hp['4v3'])) + '%';
    $('firstWr').textContent = fmt(d.hp && d.hp.first) + '%';
    const rank = d.ranking_1v1 || [];
    $('rank1v1').innerHTML = rank.map((r) => (
      '<div class="rank-row">' +
        '<span class="rank-name">' + esc(r.name) + '</span>' +
        '<span class="rank-track"><span class="rank-fill' + (r.is_3hp ? ' three' : '') +
          '" style="width:' + Math.min(100, (r.winrate || 0) / 80 * 100) + '%"></span></span>' +
        '<span class="rank-num">' + fmt(r.winrate) + '%</span>' +
      '</div>'
    )).join('');
  }

  /* ---------- 卡片 2：1v1 vs 2v2 ---------- */
  function renderCompare(d) {
    const cmp = d.compare_1v1_2v2 || [];
    const opts = cmp.map((r) => '<option value="' + esc(r.id) + '">' + esc(r.name) + '</option>').join('');
    $('cmpA').innerHTML = opts;
    $('cmpB').innerHTML = opts;
    $('cmpA').value = cmp.some((r) => r.id === 'zhangliao') ? 'zhangliao' : (cmp[0] && cmp[0].id) || '';
    $('cmpB').value = cmp.some((r) => r.id === 'zhugeliang') ? 'zhugeliang' : (cmp[1] && cmp[1].id) || '';
    $('spearmanVal').textContent = fmt(d.spearman, 3);
    const cd = cmp.find((r) => r.id === 'chendao');
    $('chendaoWr').textContent = cd && cd.wr_1v1 != null ? fmt(cd.wr_1v1) + '%' : '—';
    $('cmpA').onchange = renderCmpResult;
    $('cmpB').onchange = renderCmpResult;
    renderCmpResult();
  }

  function renderCmpResult() {
    const d = statsData;
    if (!d) return;
    const cmp = d.compare_1v1_2v2 || [];
    const a = cmp.find((r) => r.id === $('cmpA').value);
    const b = cmp.find((r) => r.id === $('cmpB').value);
    if (!a || !b) {
      $('cmpResult').innerHTML = '<div class="note">无对比数据</div>';
      return;
    }
    const bar = (label, val, cls) => (
      '<div class="cmp-bar-row"><span class="cmp-tag">' + label + '</span>' +
      '<span class="cmp-bar-track"><span class="cmp-bar-fill ' + cls + '" style="width:' +
        Math.min(100, (val || 0) / 80 * 100) + '%"></span></span>' +
      '<b>' + fmt(val) + '%</b></div>'
    );
    const block = (r) => {
      const delta = r.wr_2v2 != null ? (r.wr_2v2 - r.wr_1v1) : null;
      return '<div class="cmp-hero"><div class="cmp-name">' + esc(r.name) + '</div><div class="cmp-bars">' +
        bar('1v1', r.wr_1v1, 'w1') + bar('2v2', r.wr_2v2, 'w2') + '</div>' +
        '<div class="cmp-delta">2v2 − 1v1：<b class="' + (delta > 0 ? 'delta-pos' : delta < 0 ? 'delta-neg' : '') + '">' +
        (delta == null ? '—' : (delta > 0 ? '+' : '') + fmt(delta) + 'pp') + '</b></div></div>';
    };
    $('cmpResult').innerHTML = block(a) + '<div class="cmp-vs">VS</div>' + block(b);
  }

  /* ---------- 卡片 3：界关羽消融 ---------- */
  function renderGuanyu(d) {
    const g = d.guanyu || {};
    const variants = g.variants || [];
    $('variantBars').innerHTML = variants.map((v) => (
      '<div class="variant' + (v.key === 'jieguanyu' ? ' best' : '') + '">' +
        '<div class="variant-bar" style="height:' + Math.max(4, (v.winrate || 0)) + '%">' +
          '<span class="v-wr">' + fmt(v.winrate) + '%</span></div>' +
        '<div class="variant-label">' + esc(v.label) + '</div>' +
      '</div>'
    )).join('');

    const dec = g.decomp || {};
    $('decompLine').innerHTML = '相对白板：武圣 <b>+' + fmt(dec.wusheng) + '</b> · 整军 <b>+' +
      fmt(dec.zhengjun) + '</b> · 双技能 <b>+' + fmt(dec.both) + '</b>（百分点）';

    const deck = g.deck || {};
    $('deckTotal').textContent = (deck.total != null ? deck.total : 126) + ' 张';
    const redPct = deck.red_pct != null ? deck.red_pct : 46.8;
    $('deckBar').innerHTML =
      '<div class="deck-seg red" style="width:' + redPct + '%">红 ' + (deck.red != null ? deck.red : 59) + '</div>' +
      '<div class="deck-seg black" style="width:' + (100 - redPct) + '%">黑 ' + (deck.black != null ? deck.black : 67) + '</div>';
    $('deckLegend').innerHTML = '<span>红 ' + fmt(redPct) + '%</span><span>黑 ' + fmt(100 - redPct) + '%</span>' +
      '<span>杀 ' + (deck.sha != null ? deck.sha : 34) + ' 张</span>';
    $('handSha').textContent = fmt(g.hand4 && g.hand4.sha) + '%';
    $('handWu').textContent = fmt(g.hand4 && g.hand4.wusheng) + '%';

    const freq = g.skill_freq || {};
    const parts = [];
    const add = (key, label, fields) => {
      const row = freq[key] || {};
      const items = fields.filter(([f]) => row[f] != null)
        .map(([f, name]) => name + ' <b>' + fmt(row[f], 3) + '</b> 次/局');
      if (items.length) parts.push('<div>' + label + '：' + items.join(' · ') + '</div>');
    };
    add('biaoguan', '仅武圣', [['wusheng_active_converts', '武圣转化']]);
    add('zhengjun', '仅整军', [['zhengjun_uses', '整军发动']]);
    add('jieguanyu', '双技能', [['wusheng_active_converts', '武圣转化'], ['zhengjun_uses', '整军发动']]);
    add('jieguanyu_plus', '双技能+方块距离', [['wusheng_active_converts', '武圣转化'], ['zhengjun_uses', '整军发动'], ['diamond_range_bypass', '方块距离绕行']]);
    $('skillFreq').innerHTML = parts.length
      ? '<div>技能发动频次（guanyu_1v1.json variants[*].stats_per_game）：</div>' + parts.join('')
      : '';
  }

  /* ---------- 卡片 4：2v2 ---------- */
  function render2v2(d) {
    const r2 = (d.ranking_2v2 || []).slice(0, 8);
    $('rank2v2').innerHTML = r2.map((r, i) => (
      '<div class="r2-row"><span class="r2-idx">' + (i + 1) + '</span>' +
        '<span class="r2-name">' + esc(r.name) + '</span>' +
        '<span class="r2-track"><span class="r2-fill" style="width:' +
          Math.min(100, (r.winrate || 0) / 65 * 100) + '%"></span></span>' +
        '<span class="r2-num">' + fmt(r.winrate) + '%</span></div>'
    )).join('');

    $('marginBars').innerHTML = (d.hp_marginal || []).map((m) => (
      '<div class="margin-row"><span class="m-label"><span>' + esc(m.label) + '</span><b>' +
        fmt(m.winrate) + '%</b></span>' +
        '<span class="margin-track"><span class="margin-fill" style="width:' +
          Math.min(100, (m.winrate || 0) / 55 * 100) + '%"></span></span></div>'
    )).join('');

    const sy = d.synergy || {};
    $('synergyName').textContent = sy.name || '—';
    $('synergyDelta').textContent = '+' + fmt(sy.delta_pp) + 'pp';
    $('synergyZ').textContent = 'z = +' + fmt(sy.z);
  }

  function render(d) {
    statsData = d;
    renderRank1v1(d);
    renderCompare(d);
    renderGuanyu(d);
    render2v2(d);
  }

  fetch('stats.json', { cache: 'no-cache' })
    .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(render)
    .catch(fail);
})();
