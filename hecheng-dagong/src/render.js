// 渲染层：纯 Canvas 2D，所有美术均为程序化绘制，零外部图片素材。
const { LEVELS, RULES, QUOTES } = require('./config');

const C = {
  bg0: '#141A2E',
  bg1: '#1E2748',
  board: '#1A2140',
  cell: '#283157',
  text: '#F5F7FF',
  sub: '#9AA6D1',
  accent: '#FFD166',
  danger: '#FF6B6B',
  good: '#5FD0A0',
};

function rr(ctx, x, y, w, h, r) {
  const rad = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.arcTo(x + w, y, x + w, y + h, rad);
  ctx.arcTo(x + w, y + h, x, y + h, rad);
  ctx.arcTo(x, y + h, x, y, rad);
  ctx.arcTo(x, y, x + w, y, rad);
  ctx.closePath();
}

function text(ctx, str, x, y, opt) {
  const o = opt || {};
  const size = o.size || 14;
  ctx.font = (o.weight || 'bold') + ' ' + size + 'px sans-serif';
  ctx.textAlign = o.align || 'left';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = o.color || C.text;
  if (o.maxWidth) {
    let s = size;
    while (s > 8 && ctx.measureText(str).width > o.maxWidth) {
      s -= 1;
      ctx.font = (o.weight || 'bold') + ' ' + s + 'px sans-serif';
    }
  }
  ctx.fillText(str, x, y);
}

function wrap(ctx, str, x, y, maxWidth, lineHeight, opt) {
  const o = opt || {};
  ctx.font = (o.weight || 'normal') + ' ' + (o.size || 14) + 'px sans-serif';
  ctx.textAlign = o.align || 'left';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = o.color || C.text;
  let line = '';
  let yy = y;
  for (const ch of str) {
    if (ctx.measureText(line + ch).width > maxWidth && line) {
      ctx.fillText(line, x, yy);
      line = ch;
      yy += lineHeight;
    } else {
      line += ch;
    }
  }
  if (line) ctx.fillText(line, x, yy);
  return yy + lineHeight;
}

function computeLayout(W, H) {
  const pad = Math.round(W * 0.045);
  const boardSize = Math.min(W - pad * 2, Math.round(H * 0.5));
  const bx = Math.round((W - boardSize) / 2);
  const by = Math.round(H * 0.245);
  const cell = boardSize / 4;
  const below = by + boardSize + Math.round(H * 0.02);
  const btnH = Math.round(H * 0.058);
  const btnY = H - btnH - Math.round(H * 0.03);
  const third = Math.round((boardSize - pad) / 3);
  const ticketW = Math.round(boardSize * 0.34);
  return {
    W, H, pad, boardSize, bx, by, cell,
    gap: Math.max(3, Math.round(cell * 0.055)),
    rects: {
      ticket: { x: bx + boardSize - ticketW, y: below, w: ticketW, h: Math.round(H * 0.05) },
      fish: { x: bx, y: below, w: boardSize - ticketW - pad, h: Math.round(H * 0.05) },
      bubble: { x: bx, y: below + Math.round(H * 0.065), w: boardSize, h: Math.round(H * 0.085) },
      restart: { x: bx, y: btnY, w: third, h: btnH },
      help: { x: bx + third + Math.round(pad / 2), y: btnY, w: third, h: btnH },
      share: { x: bx + (third + Math.round(pad / 2)) * 2, y: btnY, w: third, h: btnH },
      start: { x: bx, y: Math.round(H * 0.72), w: boardSize, h: Math.round(H * 0.075) },
      daily: { x: bx, y: Math.round(H * 0.82), w: boardSize, h: Math.round(H * 0.065) },
      again: { x: bx, y: Math.round(H * 0.78), w: boardSize, h: Math.round(H * 0.07) },
      revive: { x: bx, y: Math.round(H * 0.705), w: boardSize, h: Math.round(H * 0.06) },
      close: { x: W - pad - 44, y: Math.round(H * 0.16), w: 44, h: 44 },
      helpOk: {
        x: bx + Math.round(boardSize * 0.2),
        y: Math.round(H * 0.14) + Math.round(H * 0.68 * 0.87),
        w: Math.round(boardSize * 0.6),
        h: Math.round(H * 0.06),
      },
    },
  };
}

function cellPos(layout, r, c) {
  return { x: layout.bx + c * layout.cell, y: layout.by + r * layout.cell };
}

function drawButton(ctx, rect, label, opt) {
  const o = opt || {};
  rr(ctx, rect.x, rect.y, rect.w, rect.h, rect.h * 0.32);
  ctx.fillStyle = o.bg || '#33407A';
  ctx.fill();
  if (o.stroke) {
    ctx.lineWidth = 2;
    ctx.strokeStyle = o.stroke;
    ctx.stroke();
  }
  text(ctx, label, rect.x + rect.w / 2, rect.y + rect.h / 2, {
    size: o.size || Math.round(rect.h * 0.42),
    align: 'center',
    color: o.color || C.text,
    maxWidth: rect.w * 0.86,
  });
}

function drawWorker(ctx, x, y, s, level, frozen, alpha) {
  const L = LEVELS[level] || LEVELS[1];
  ctx.save();
  ctx.globalAlpha = alpha === undefined ? 1 : alpha;
  const g = ctx.createLinearGradient(x, y, x, y + s);
  g.addColorStop(0, L.color);
  g.addColorStop(1, L.dark);
  rr(ctx, x, y, s, s, s * 0.2);
  ctx.fillStyle = g;
  ctx.fill();

  // 头
  const cx = x + s / 2;
  const cy = y + s * 0.4;
  const hr = s * 0.2;
  ctx.beginPath();
  ctx.arc(cx, cy, hr, 0, Math.PI * 2);
  ctx.fillStyle = '#FFF3E0';
  ctx.fill();

  // 发型：职级越高越"成熟"
  ctx.beginPath();
  ctx.arc(cx, cy - hr * 0.15, hr * 1.02, Math.PI, Math.PI * 2);
  ctx.fillStyle = level >= 8 ? '#3A3A46' : level >= 4 ? '#5B4636' : '#2F2A28';
  ctx.fill();

  // 眼睛 / 墨镜
  if (level >= 10) {
    ctx.fillStyle = '#22222C';
    ctx.fillRect(cx - hr * 0.72, cy - hr * 0.22, hr * 1.44, hr * 0.42);
  } else {
    ctx.fillStyle = '#2B2B2B';
    ctx.beginPath();
    ctx.arc(cx - hr * 0.38, cy, hr * 0.13, 0, Math.PI * 2);
    ctx.arc(cx + hr * 0.38, cy, hr * 0.13, 0, Math.PI * 2);
    ctx.fill();
  }

  // 嘴：实习生紧张，主管以上微笑
  ctx.strokeStyle = '#2B2B2B';
  ctx.lineWidth = Math.max(1.5, s * 0.022);
  ctx.beginPath();
  if (level <= 2) {
    ctx.moveTo(cx - hr * 0.3, cy + hr * 0.5);
    ctx.lineTo(cx + hr * 0.3, cy + hr * 0.5);
  } else {
    ctx.arc(cx, cy + hr * 0.3, hr * 0.36, 0.15 * Math.PI, 0.85 * Math.PI);
  }
  ctx.stroke();

  // 领带：P5 以上
  if (level >= 5) {
    ctx.fillStyle = level >= 9 ? '#FFE08A' : '#D7263D';
    ctx.beginPath();
    ctx.moveTo(cx, cy + hr * 0.95);
    ctx.lineTo(cx + s * 0.045, cy + hr * 1.5);
    ctx.lineTo(cx, cy + hr * 1.9);
    ctx.lineTo(cx - s * 0.045, cy + hr * 1.5);
    ctx.closePath();
    ctx.fill();
  }

  text(ctx, L.tag, x + s * 0.09, y + s * 0.13, { size: Math.round(s * 0.13), color: 'rgba(0,0,0,0.45)' });
  text(ctx, L.name, cx, y + s * 0.84, {
    size: Math.round(s * 0.17),
    align: 'center',
    color: '#FFFFFF',
    maxWidth: s * 0.86,
  });

  if (frozen) {
    rr(ctx, x, y, s, s, s * 0.2);
    ctx.fillStyle = 'rgba(150,205,255,0.42)';
    ctx.fill();
    ctx.lineWidth = Math.max(2, s * 0.035);
    ctx.strokeStyle = 'rgba(220,240,255,0.95)';
    ctx.stroke();
    // 加班角标
    const bw = s * 0.46;
    rr(ctx, x + s - bw - s * 0.06, y + s * 0.06, bw, s * 0.24, s * 0.08);
    ctx.fillStyle = '#2B5B8C';
    ctx.fill();
    text(ctx, '加班', x + s - bw / 2 - s * 0.06, y + s * 0.18, {
      size: Math.round(s * 0.14),
      align: 'center',
      color: '#FFFFFF',
    });
  }
  ctx.restore();
}

function drawWild(ctx, x, y, s, alpha) {
  ctx.save();
  ctx.globalAlpha = alpha === undefined ? 1 : alpha;
  rr(ctx, x, y, s, s, s * 0.2);
  ctx.fillStyle = '#3B2E12';
  ctx.fill();
  const cx = x + s / 2;
  const cy = y + s * 0.46;
  const rad = s * 0.3;
  const g = ctx.createRadialGradient(cx - rad * 0.3, cy - rad * 0.3, rad * 0.1, cx, cy, rad);
  g.addColorStop(0, '#FFE9A8');
  g.addColorStop(1, '#E8A33D');
  ctx.beginPath();
  ctx.arc(cx, cy, rad, 0, Math.PI * 2);
  ctx.fillStyle = g;
  ctx.fill();
  ctx.lineWidth = Math.max(2, s * 0.03);
  ctx.strokeStyle = '#B97A1E';
  ctx.stroke();
  text(ctx, '饼', cx, cy, { size: Math.round(s * 0.28), align: 'center', color: '#7A4B0C' });
  text(ctx, '万能', cx, y + s * 0.86, { size: Math.round(s * 0.15), align: 'center', color: '#FFE9A8' });
  ctx.restore();
}

function createView() {
  const sprites = new Map();
  const floats = [];
  const parts = [];

  function sync(layout, state, merges) {
    if (merges) {
      for (const m of merges) {
        const sp = sprites.get(m.dropId);
        if (sp) {
          const p = cellPos(layout, m.to[0], m.to[1]);
          sp.tx = p.x;
          sp.ty = p.y;
        }
      }
    }
    const alive = new Set();
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        const t = state.grid[r][c];
        if (!t) continue;
        alive.add(t.id);
        const p = cellPos(layout, r, c);
        let sp = sprites.get(t.id);
        if (!sp) {
          sp = { id: t.id, x: p.x, y: p.y, tx: p.x, ty: p.y, s: 0.2, pop: 0, die: false, alpha: 1 };
          sprites.set(t.id, sp);
        }
        sp.tx = p.x;
        sp.ty = p.y;
        if (sp.level !== undefined && (sp.level !== t.level || sp.kind !== t.kind)) sp.pop = 1;
        sp.level = t.level;
        sp.kind = t.kind;
        sp.frozen = t.frozen;
        sp.r = r;
        sp.c = c;
      }
    }
    for (const sp of sprites.values()) {
      if (!alive.has(sp.id) && !sp.die) {
        sp.die = true;
        sp.dieT = 0;
      }
    }
  }

  function update(dt) {
    for (const [id, sp] of sprites) {
      const k = Math.min(1, dt * 16);
      sp.x += (sp.tx - sp.x) * k;
      sp.y += (sp.ty - sp.y) * k;
      if (sp.die) {
        sp.dieT += dt;
        if (sp.dieT > 0.12) {
          sp.alpha -= dt * 7;
          if (sp.alpha <= 0) sprites.delete(id);
        }
      } else {
        sp.s += (1 - sp.s) * Math.min(1, dt * 12);
      }
      if (sp.pop > 0) sp.pop = Math.max(0, sp.pop - dt * 5);
    }
    for (let i = floats.length - 1; i >= 0; i--) {
      const f = floats[i];
      f.y -= dt * 60;
      f.life -= dt;
      if (f.life <= 0) floats.splice(i, 1);
    }
    for (let i = parts.length - 1; i >= 0; i--) {
      const p = parts[i];
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.vy += 420 * dt;
      p.life -= dt;
      if (p.life <= 0) parts.splice(i, 1);
    }
  }

  function drawBoard(ctx, layout, time) {
    rr(ctx, layout.bx - layout.gap, layout.by - layout.gap, layout.boardSize + layout.gap * 2, layout.boardSize + layout.gap * 2, 18);
    ctx.fillStyle = C.board;
    ctx.fill();
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        const p = cellPos(layout, r, c);
        rr(ctx, p.x + layout.gap / 2, p.y + layout.gap / 2, layout.cell - layout.gap, layout.cell - layout.gap, layout.cell * 0.18);
        ctx.fillStyle = C.cell;
        ctx.fill();
      }
    }
    const list = Array.from(sprites.values()).sort((a, b) => (a.die ? 0 : 1) - (b.die ? 0 : 1));
    for (const sp of list) {
      const size = layout.cell - layout.gap;
      const scale = sp.s * (1 + sp.pop * 0.16);
      const shake = sp.frozen && !sp.die ? Math.sin(time * 30) * 1.2 : 0;
      const w = size * scale;
      const ox = sp.x + layout.gap / 2 + (size - w) / 2 + shake;
      const oy = sp.y + layout.gap / 2 + (size - w) / 2;
      if (sp.kind === 'wild') drawWild(ctx, ox, oy, w, sp.alpha);
      else drawWorker(ctx, ox, oy, w, sp.level, sp.frozen, sp.alpha);
    }
  }

  function burst(layout, r, c, color, n) {
    const p = cellPos(layout, r, c);
    const cx = p.x + layout.cell / 2;
    const cy = p.y + layout.cell / 2;
    for (let i = 0; i < (n || 10); i++) {
      const a = Math.random() * Math.PI * 2;
      const v = 80 + Math.random() * 180;
      parts.push({
        x: cx, y: cy, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 80,
        life: 0.35 + Math.random() * 0.3, color, size: 3 + Math.random() * 4,
      });
    }
  }

  function addFloat(layout, r, c, str, color) {
    const p = cellPos(layout, r, c);
    floats.push({ x: p.x + layout.cell / 2, y: p.y + layout.cell * 0.3, text: str, color: color || C.accent, life: 0.9 });
  }

  function drawFx(ctx) {
    for (const p of parts) {
      ctx.globalAlpha = Math.max(0, Math.min(1, p.life * 3));
      ctx.fillStyle = p.color;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    for (const f of floats) {
      ctx.globalAlpha = Math.max(0, Math.min(1, f.life * 2));
      text(ctx, f.text, f.x, f.y, { size: 18, align: 'center', color: f.color });
    }
    ctx.globalAlpha = 1;
  }

  function reset() {
    sprites.clear();
    floats.length = 0;
    parts.length = 0;
  }

  return { sync, update, drawBoard, drawFx, burst, addFloat, reset, spriteCount: () => sprites.size };
}

function drawBackground(ctx, layout) {
  const g = ctx.createLinearGradient(0, 0, 0, layout.H);
  g.addColorStop(0, C.bg1);
  g.addColorStop(1, C.bg0);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, layout.W, layout.H);
}

function drawLadder(ctx, layout, maxLevel) {
  const x0 = layout.bx;
  const w = layout.boardSize / 10;
  const y = Math.round(layout.H * 0.168);
  const h = Math.round(layout.H * 0.028);
  for (let i = 1; i <= 10; i++) {
    const L = LEVELS[i];
    const on = i <= maxLevel;
    rr(ctx, x0 + (i - 1) * w + 2, y, w - 4, h, 5);
    ctx.fillStyle = on ? L.color : '#2A3357';
    ctx.fill();
    text(ctx, String(i), x0 + (i - 0.5) * w, y + h / 2, {
      size: Math.round(h * 0.62),
      align: 'center',
      color: on ? '#1B1F33' : '#6B78A8',
    });
  }
}

function drawHud(ctx, app) {
  const { layout, state } = app;
  const W = layout.W;
  text(ctx, '合成打工人', layout.bx, layout.H * 0.058, { size: Math.round(W * 0.062) });
  text(ctx, '薪资', layout.bx, layout.H * 0.115, { size: Math.round(W * 0.034), color: C.sub, weight: 'normal' });
  text(ctx, String(state.score), layout.bx + W * 0.1, layout.H * 0.113, { size: Math.round(W * 0.055), color: C.accent });
  const top = LEVELS[state.maxLevel];
  text(ctx, '最高职级', layout.W - layout.pad, layout.H * 0.058, {
    size: Math.round(W * 0.032), color: C.sub, align: 'right', weight: 'normal',
  });
  text(ctx, top.tag + ' ' + top.name, layout.W - layout.pad, layout.H * 0.112, {
    size: Math.round(W * 0.042), align: 'right', color: top.color, maxWidth: W * 0.45,
  });
  drawLadder(ctx, layout, state.maxLevel);

  // 摸鱼值
  const f = layout.rects.fish;
  rr(ctx, f.x, f.y, f.w, f.h, f.h * 0.3);
  ctx.fillStyle = '#283157';
  ctx.fill();
  const ratio = Math.min(1, state.fish / RULES.fishNeed);
  if (ratio > 0) {
    rr(ctx, f.x, f.y, Math.max(f.h * 0.6, f.w * ratio), f.h, f.h * 0.3);
    ctx.fillStyle = C.good;
    ctx.fill();
  }
  text(ctx, '摸鱼值 ' + state.fish + '/' + RULES.fishNeed, f.x + f.w / 2, f.y + f.h / 2, {
    size: Math.round(f.h * 0.44), align: 'center', color: '#FFFFFF',
  });

  // 摸鱼券
  const t = layout.rects.ticket;
  const armed = app.ticketArmed;
  drawButton(ctx, t, armed ? '点格子消除' : '摸鱼券 x' + state.tickets, {
    bg: armed ? C.danger : state.tickets > 0 ? '#3E8E7E' : '#2A3357',
    color: state.tickets > 0 || armed ? '#FFFFFF' : '#6B78A8',
    size: Math.round(t.h * 0.42),
  });

  // 老板气泡
  const b = layout.rects.bubble;
  rr(ctx, b.x, b.y, b.w, b.h, 14);
  ctx.fillStyle = '#F5F7FF';
  ctx.fill();
  ctx.beginPath();
  ctx.arc(b.x + b.h * 0.5, b.y + b.h * 0.5, b.h * 0.34, 0, Math.PI * 2);
  ctx.fillStyle = '#2B2F45';
  ctx.fill();
  text(ctx, '老板', b.x + b.h * 0.5, b.y + b.h * 0.5, { size: Math.round(b.h * 0.2), align: 'center', color: '#FFFFFF' });
  wrap(ctx, app.quote || QUOTES.start[0], b.x + b.h * 1.05, b.y + b.h * 0.42, b.w - b.h * 1.15, b.h * 0.3, {
    size: Math.round(b.h * 0.235), color: '#22263A', weight: 'bold',
  });

  drawButton(ctx, layout.rects.restart, '重开', { bg: '#33407A' });
  drawButton(ctx, layout.rects.help, '玩法', { bg: '#33407A' });
  drawButton(ctx, layout.rects.share, '分享', { bg: '#33407A' });

  if (app.hint) {
    text(ctx, app.hint, W / 2, layout.by - layout.H * 0.022, { size: Math.round(W * 0.034), align: 'center', color: C.accent });
  }
}

function drawHome(ctx, app) {
  const { layout } = app;
  const W = layout.W;
  const cx = W / 2;
  text(ctx, '合成打工人', cx, layout.H * 0.13, { size: Math.round(W * 0.11), align: 'center' });
  text(ctx, '滑动合成，一路升到董事长', cx, layout.H * 0.2, {
    size: Math.round(W * 0.04), align: 'center', color: C.sub, weight: 'normal',
  });

  // 职级预览
  const n = 6;
  const cw = Math.min(layout.boardSize / n, W * 0.15);
  const x0 = cx - (cw * n) / 2;
  for (let i = 0; i < n; i++) {
    const lv = i === n - 1 ? 10 : i + 1;
    drawWorker(ctx, x0 + i * cw + cw * 0.08, layout.H * 0.26, cw * 0.84, lv, false, 1);
  }

  const rules = [
    '滑动合成同级打工人，升职加薪',
    '「加班」格冻住不动，把同级推上去即可解救',
    '连击攒摸鱼值，换摸鱼券消除任意一格',
    '小心裁员，也别信画饼（它其实是万能卡）',
  ];
  let y = layout.H * 0.4;
  for (const r of rules) {
    ctx.beginPath();
    ctx.arc(layout.bx + 6, y, 4, 0, Math.PI * 2);
    ctx.fillStyle = C.accent;
    ctx.fill();
    y = wrap(ctx, r, layout.bx + 20, y, layout.boardSize - 24, layout.H * 0.032, {
      size: Math.round(W * 0.036), color: C.text, weight: 'normal',
    }) + layout.H * 0.012;
  }

  const best = app.best || { score: 0, level: 1 };
  text(ctx, '最高薪资 ' + best.score + '　最高职级 ' + LEVELS[best.level].name, cx, layout.H * 0.66, {
    size: Math.round(W * 0.036), align: 'center', color: C.sub, weight: 'normal',
  });

  drawButton(ctx, layout.rects.start, '开始打工', { bg: C.accent, color: '#1B1F33' });
  drawButton(ctx, layout.rects.daily, app.dailyDone ? '今日挑战已完成' : '每日挑战（同一天同一局）', {
    bg: '#33407A', color: app.dailyDone ? '#6B78A8' : C.text,
  });
}

function drawOver(ctx, app) {
  const { layout, state } = app;
  const W = layout.W;
  const cx = W / 2;
  ctx.fillStyle = 'rgba(8,10,20,0.72)';
  ctx.fillRect(0, 0, W, layout.H);

  const cardW = layout.boardSize;
  const cardX = layout.bx;
  const cardY = Math.round(layout.H * 0.13);
  const cardH = Math.round(layout.H * 0.56);
  rr(ctx, cardX, cardY, cardW, cardH, 20);
  ctx.fillStyle = '#F5F7FF';
  ctx.fill();

  text(ctx, '打工人鉴定报告', cx, cardY + cardH * 0.09, { size: Math.round(W * 0.05), align: 'center', color: '#22263A' });
  const title = app.report.title;
  text(ctx, '「' + title.name + '」', cx, cardY + cardH * 0.21, {
    size: Math.round(W * 0.075), align: 'center', color: '#D7263D', maxWidth: cardW * 0.9,
  });
  text(ctx, title.desc, cx, cardY + cardH * 0.31, {
    size: Math.round(W * 0.034), align: 'center', color: '#6B7189', weight: 'normal',
  });

  const top = LEVELS[state.maxLevel];
  const rows = [
    ['最高职级', top.tag + ' ' + top.name],
    ['薪资', String(state.score)],
    ['步数', String(state.steps)],
    ['被裁', state.fired + ' 次'],
    ['解救同事', state.rescued + ' 人'],
    ['最高连击', state.maxCombo + ' 连'],
  ];
  let y = cardY + cardH * 0.42;
  for (let i = 0; i < rows.length; i++) {
    const col = i % 2;
    const row = Math.floor(i / 2);
    const x = cardX + cardW * (col === 0 ? 0.08 : 0.54);
    const yy = y + row * cardH * 0.115;
    text(ctx, rows[i][0], x, yy, { size: Math.round(W * 0.03), color: '#6B7189', weight: 'normal' });
    text(ctx, rows[i][1], x, yy + cardH * 0.05, { size: Math.round(W * 0.04), color: '#22263A', maxWidth: cardW * 0.38 });
  }

  wrap(ctx, '老板：' + (app.quote || QUOTES.over[0]), cardX + cardW * 0.08, cardY + cardH * 0.86, cardW * 0.84, cardH * 0.06, {
    size: Math.round(W * 0.032), color: '#6B7189', weight: 'normal',
  });

  if (app.canRevive) {
    drawButton(ctx, layout.rects.revive, '看视频：清掉 4 格继续', { bg: C.good, color: '#10231C' });
  }
  drawButton(ctx, layout.rects.again, '再来一局', { bg: C.accent, color: '#1B1F33' });
}

function drawHelp(ctx, app) {
  const { layout } = app;
  const W = layout.W;
  ctx.fillStyle = 'rgba(8,10,20,0.8)';
  ctx.fillRect(0, 0, W, layout.H);
  const x = layout.bx;
  const y = Math.round(layout.H * 0.14);
  const w = layout.boardSize;
  const h = Math.round(layout.H * 0.68);
  rr(ctx, x, y, w, h, 18);
  ctx.fillStyle = '#F5F7FF';
  ctx.fill();
  text(ctx, '玩法说明', x + w / 2, y + h * 0.08, { size: Math.round(W * 0.055), align: 'center', color: '#22263A' });
  const lines = [
    '1. 上下左右滑动，两个同级打工人合成更高一级，合成到 P10 董事长即上市。',
    '2. 「加班」格被冻住不会移动。把同级员工推到它上面，可以解救并直接升级。',
    '3. 连续合成会累积摸鱼值，攒满换一张摸鱼券，点一下可消除任意一格。',
    '4. 每隔一段时间老板会裁员，把你最高职级的员工降一级（P8 以上动不了）。',
    '5. 金色的「饼」是万能卡，能和任意职级合成（别把它当真的）。',
    '6. 工位塞满且无法合成时本局结束。',
  ];
  let yy = y + h * 0.17;
  for (const l of lines) {
    yy = wrap(ctx, l, x + w * 0.07, yy, w * 0.86, h * 0.042, {
      size: Math.round(W * 0.036), color: '#22263A', weight: 'normal',
    }) + h * 0.018;
  }
  drawButton(ctx, layout.rects.helpOk, '知道了', { bg: '#33407A' });
}

module.exports = {
  C, computeLayout, cellPos, createView, drawBackground, drawHud, drawHome, drawOver, drawHelp,
  drawWorker, drawWild, drawButton, text, rr, wrap,
};
