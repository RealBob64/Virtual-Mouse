/* A scripted, animated stand-in for a screen recording: a camera pane with a hand skeleton
   on the left, a mock desktop on the right. A small hand movement sends the cursor a long
   way, lifting the index finger left-clicks, lifting the middle finger right-clicks. */
(function () {
  const TAU = Math.PI * 2;
  const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const lerp = (a, b, t) => a + (b - a) * t;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  // hand model (units: hand size 1 ~ wrist to middle knuckle)
  const FING = [
    { k: "thumb", bx: -0.42, by: -0.05, ang: -0.95, len: [0.34, 0.28, 0.24] },
    { k: "index", bx: -0.26, by: -0.62, ang: -0.08, len: [0.36, 0.26, 0.22] },
    { k: "middle", bx: 0.0, by: -0.68, ang: 0.0, len: [0.4, 0.29, 0.23] },
    { k: "ring", bx: 0.25, by: -0.62, ang: 0.07, len: [0.36, 0.26, 0.21] },
    { k: "pinky", bx: 0.46, by: -0.5, ang: 0.2, len: [0.28, 0.2, 0.18] },
  ];

  function drawHand(ctx, cx, cy, s, ext, alpha) {
    // ext[k] in 0..1: 0 = curled (resting on a mouse), 1 = lifted
    const palm = [[-0.42, 0.0], [-0.3, -0.62], [0.0, -0.68], [0.25, -0.62], [0.46, -0.5], [0.4, 0.05], [0, 0.22]];
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.translate(cx, cy);
    ctx.scale(s, s);
    // palm fill
    ctx.beginPath();
    palm.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath();
    const g = ctx.createLinearGradient(0, -0.7, 0, 0.25);
    g.addColorStop(0, "rgba(139,92,246,.26)");
    g.addColorStop(1, "rgba(34,211,238,.10)");
    ctx.fillStyle = g;
    ctx.fill();
    ctx.lineWidth = 0.018;
    ctx.strokeStyle = "rgba(167,139,250,.9)";
    ctx.stroke();

    const nodes = [[0, 0.1]];
    FING.forEach((f) => {
      const e = ext[f.k] || 0;
      const k = 0.5 + 0.5 * e;                  // curled fingers look shorter from the camera
      let x = f.bx, y = f.by, a = f.ang;
      const pts = [[x, y]];
      f.len.forEach((L, i) => {
        x += Math.sin(a) * L * k;
        y -= Math.cos(a) * L * k * (i === 0 ? 1 : 1);
        pts.push([x, y]);
      });
      ctx.beginPath();
      pts.forEach(([px, py], i) => (i ? ctx.lineTo(px, py) : ctx.moveTo(px, py)));
      ctx.strokeStyle = e > 0.5 ? "rgba(34,211,238,1)" : "rgba(244,244,250,.85)";
      ctx.lineWidth = 0.022;
      ctx.lineCap = "round";
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0, 0.1);
      ctx.lineTo(pts[0][0], pts[0][1]);
      ctx.strokeStyle = "rgba(244,244,250,.35)";
      ctx.lineWidth = 0.016;
      ctx.stroke();
      pts.forEach(([px, py], i) => {
        ctx.beginPath();
        ctx.arc(px, py, i === pts.length - 1 ? 0.034 : 0.026, 0, TAU);
        ctx.fillStyle = e > 0.5 && i > 0 ? "#22d3ee" : "#f472b6";
        ctx.shadowColor = e > 0.5 && i > 0 ? "#22d3ee" : "#f472b6";
        ctx.shadowBlur = 0.09;
        ctx.fill();
      });
      ctx.shadowBlur = 0;
    });
    ctx.beginPath();
    ctx.arc(0, 0.1, 0.03, 0, TAU);
    ctx.fillStyle = "#f472b6";
    ctx.fill();
    ctx.restore();
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.roundRect ? ctx.roundRect(x, y, w, h, r) : ctx.rect(x, y, w, h);
  }

  function create(canvas, opts) {
    opts = opts || {};
    const ctx = canvas.getContext("2d");
    const W = 960, H = 540;
    let dpr = 1;
    function size() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = W * dpr;
      canvas.height = H * dpr;
    }
    size();
    addEventListener("resize", size);

    // mock desktop layout (right side)
    const DX = 360, DW = W - DX - 24;
    const targets = [
      { id: "like", label: "♥  Like", x: DX + 50, y: 190, w: 140, h: 54 },
      { id: "play", label: "▶  Play", x: DX + 215, y: 190, w: 140, h: 54 },
      { id: "share", label: "↗  Share", x: DX + 380, y: 190, w: 140, h: 54 },
      { id: "dark", label: "Dark mode", x: DX + 50, y: 340, w: 190, h: 54, toggle: true },
      { id: "save", label: "Save", x: DX + 330, y: 340, w: 140, h: 54 },
    ];
    const state = { like: false, play: false, share: false, dark: true, save: false };
    // script: [target, kind]
    const script = [["like", "left"], ["play", "left"], ["dark", "left"], ["share", "right"], ["save", "left"]];
    const captions = {
      move: ["Move your hand a little", "and the cursor goes a long way"],
      left: ["Left click", "lift your index finger"],
      right: ["Right click", "lift your middle finger"],
    };

    let t0 = performance.now(), last = t0, paused = opts.autoplay === false;
    let step = 0, phase = "move", phaseT = 0;
    let cur = { x: DX + 160, y: 440 }, from = { ...cur }, to = { ...cur };
    let hand = { x: 160, y: 350 }, handFrom = { ...hand }, handTo = { ...hand };
    let ext = { index: 0, middle: 0, ring: 0, pinky: 0, thumb: 0 };
    let ripples = [], menu = null, caption = captions.move, total = 0;
    const PH = { move: 1.5, settle: 0.35, click: 0.7, hold: 0.9 };
    const LOOP = script.length * (PH.move + PH.settle + PH.click + PH.hold);

    function pickTarget() {
      const tg = targets.find((t) => t.id === script[step][0]);
      from = { ...cur };
      to = { x: tg.x + tg.w * 0.5, y: tg.y + tg.h * 0.5 };
      // the hand only moves a little: map cursor travel to a small hand travel
      handFrom = { ...hand };
      handTo = { x: 130 + (to.x - DX) * 0.14, y: 320 + (to.y - 250) * 0.14 };
    }
    pickTarget();

    function advance(dt) {
      phaseT += dt;
      const kind = script[step][1];
      if (phase === "move") {
        const p = ease(clamp(phaseT / PH.move, 0, 1));
        cur.x = lerp(from.x, to.x, p); cur.y = lerp(from.y, to.y, p);
        hand.x = lerp(handFrom.x, handTo.x, p); hand.y = lerp(handFrom.y, handTo.y, p);
        caption = captions.move;
        if (phaseT >= PH.move) { phase = "settle"; phaseT = 0; }
      } else if (phase === "settle") {
        caption = captions[kind];
        if (phaseT >= PH.settle) { phase = "click"; phaseT = 0; }
      } else if (phase === "click") {
        const f = kind === "left" ? "index" : "middle";
        const p = Math.sin(clamp(phaseT / PH.click, 0, 1) * Math.PI);
        ext[f] = clamp(p * 1.4, 0, 1);
        if (!this.fired && phaseT > PH.click * 0.45) {
          this.fired = true;
          ripples.push({ x: cur.x, y: cur.y, t: 0, c: kind === "left" ? "#22d3ee" : "#f472b6" });
          const id = script[step][0];
          if (kind === "left") state[id] = !state[id];
          else menu = { x: cur.x + 8, y: cur.y + 8, t: 0 };
        }
        if (phaseT >= PH.click) { phase = "hold"; phaseT = 0; ext.index = ext.middle = 0; }
      } else if (phase === "hold") {
        if (phaseT >= PH.hold) {
          this.fired = false; menu = null;
          step = (step + 1) % script.length;
          phase = "move"; phaseT = 0;
          pickTarget();
        }
      }
    }

    function frame(now) {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (!paused) { advance.call(frame, dt); total = (total + dt) % LOOP; opts.onTime && opts.onTime(total / LOOP, total, LOOP); }
      draw(now / 1000);
      requestAnimationFrame(frame);
    }

    function draw(t) {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      // ---- camera pane
      const g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, "#161626"); g.addColorStop(1, "#0b0b14");
      ctx.fillStyle = g; ctx.fillRect(0, 0, 340, H);
      ctx.strokeStyle = "rgba(255,255,255,.05)"; ctx.lineWidth = 1;
      for (let x = 0; x < 340; x += 34) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
      for (let y = 0; y < H; y += 34) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(340, y); ctx.stroke(); }
      const glow = ctx.createRadialGradient(hand.x + 20, hand.y, 10, hand.x + 20, hand.y, 220);
      glow.addColorStop(0, "rgba(139,92,246,.28)"); glow.addColorStop(1, "transparent");
      ctx.fillStyle = glow; ctx.fillRect(0, 0, 340, H);
      drawHand(ctx, hand.x + 30, hand.y + 130, 200, ext, 1);
      // live badge
      ctx.fillStyle = "rgba(10,10,18,.7)"; roundRect(ctx, 18, 18, 96, 30, 15); ctx.fill();
      ctx.fillStyle = "#ef4444"; ctx.beginPath(); ctx.arc(36, 33, 5 + Math.sin(t * 5) * 1.2, 0, TAU); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.font = "600 13px Inter,system-ui,sans-serif"; ctx.fillText("CAMERA", 50, 38);
      ctx.fillStyle = "rgba(255,255,255,.5)"; ctx.font = "500 12px Inter,system-ui,sans-serif";
      ctx.fillText("21 points tracked · on your device", 18, H - 20);
      // divider
      ctx.fillStyle = "rgba(255,255,255,.08)"; ctx.fillRect(340, 0, 1, H);

      // ---- desktop pane
      const dg = ctx.createLinearGradient(DX - 20, 0, W, H);
      dg.addColorStop(0, "#1a1530"); dg.addColorStop(1, "#0d1a2a");
      ctx.fillStyle = dg; ctx.fillRect(341, 0, W - 341, H);
      // window
      const wx = DX + 20, wy = 70, ww = DW - 20, wh = 400;
      ctx.fillStyle = state.dark ? "rgba(14,14,24,.92)" : "rgba(244,244,250,.96)";
      roundRect(ctx, wx, wy, ww, wh, 18); ctx.fill();
      ctx.strokeStyle = "rgba(255,255,255,.12)"; ctx.stroke();
      ["#ef4444", "#f59e0b", "#22c55e"].forEach((c, i) => { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(wx + 24 + i * 20, wy + 24, 6, 0, TAU); ctx.fill(); });
      ctx.fillStyle = state.dark ? "rgba(255,255,255,.55)" : "rgba(0,0,0,.5)";
      ctx.font = "600 14px Inter,system-ui,sans-serif"; ctx.fillText("My Playlist", wx + ww / 2 - 36, wy + 29);
      ctx.fillStyle = state.dark ? "#fff" : "#0a0a12"; ctx.font = "800 26px Inter,system-ui,sans-serif";
      ctx.fillText(state.play ? "Now playing ♪" : "Hands-free demo", wx + 40, wy + 98);
      // targets
      targets.forEach((tg) => {
        const on = state[tg.id];
        const hover = Math.abs(cur.x - (tg.x + tg.w / 2)) < tg.w / 2 && Math.abs(cur.y - (tg.y + tg.h / 2)) < tg.h / 2;
        if (tg.toggle) {
          ctx.fillStyle = state.dark ? "rgba(255,255,255,.7)" : "rgba(0,0,0,.65)"; ctx.font = "600 16px Inter,system-ui,sans-serif";
          ctx.fillText(tg.label, tg.x, tg.y + 33);
          const tx = tg.x + 130, ty = tg.y + 12;
          ctx.fillStyle = on ? "#8b5cf6" : "rgba(120,120,140,.5)"; roundRect(ctx, tx, ty, 62, 32, 16); ctx.fill();
          ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(tx + (on ? 46 : 16), ty + 16, 12, 0, TAU); ctx.fill();
          return;
        }
        let fill = on ? "#22d3ee" : state.dark ? "rgba(255,255,255,.08)" : "rgba(0,0,0,.07)";
        if (hover && !on) fill = state.dark ? "rgba(255,255,255,.16)" : "rgba(0,0,0,.13)";
        ctx.fillStyle = fill; roundRect(ctx, tg.x, tg.y, tg.w, tg.h, 16); ctx.fill();
        ctx.fillStyle = on ? "#06232b" : state.dark ? "#fff" : "#0a0a12"; ctx.font = "700 17px Inter,system-ui,sans-serif";
        const lab = tg.id === "like" && on ? "♥  Liked" : tg.id === "save" && on ? "✓  Saved" : tg.id === "play" && on ? "❚❚  Pause" : tg.label;
        ctx.fillText(lab, tg.x + 26, tg.y + 33);
      });
      // progress bar
      ctx.fillStyle = state.dark ? "rgba(255,255,255,.1)" : "rgba(0,0,0,.1)"; roundRect(ctx, wx + 40, wy + 232, ww - 80, 8, 4); ctx.fill();
      ctx.fillStyle = "#8b5cf6"; roundRect(ctx, wx + 40, wy + 232, (ww - 80) * (state.play ? 0.2 + 0.5 * ((t * 0.05) % 1) : 0.2), 8, 4); ctx.fill();

      // ripples
      ripples = ripples.filter((r) => (r.t += 0.025) < 1);
      ripples.forEach((r) => {
        ctx.strokeStyle = r.c; ctx.globalAlpha = 1 - r.t; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.arc(r.x, r.y, 8 + r.t * 46, 0, TAU); ctx.stroke(); ctx.globalAlpha = 1;
      });
      // context menu
      if (menu) {
        menu.t = Math.min(1, menu.t + 0.1);
        ctx.globalAlpha = menu.t; ctx.fillStyle = "rgba(28,28,44,.97)"; roundRect(ctx, menu.x, menu.y, 150, 112, 12); ctx.fill();
        ctx.strokeStyle = "rgba(255,255,255,.14)"; ctx.stroke();
        ctx.fillStyle = "#fff"; ctx.font = "500 14px Inter,system-ui,sans-serif";
        ["Copy link", "Send to…", "Report"].forEach((s, i) => ctx.fillText(s, menu.x + 18, menu.y + 34 + i * 32));
        ctx.globalAlpha = 1;
      }
      // cursor
      ctx.save(); ctx.translate(cur.x, cur.y); ctx.shadowColor = "rgba(0,0,0,.6)"; ctx.shadowBlur = 8; ctx.shadowOffsetY = 3;
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(0, 24); ctx.lineTo(6, 19); ctx.lineTo(11, 30); ctx.lineTo(15, 28); ctx.lineTo(10, 18); ctx.lineTo(18, 18); ctx.closePath();
      ctx.fillStyle = "#fff"; ctx.fill(); ctx.shadowColor = "transparent"; ctx.lineWidth = 2; ctx.strokeStyle = "#0a0a12"; ctx.stroke(); ctx.restore();
      if (opts.captionEl) opts.captionEl.innerHTML = caption[0] + " — <span>" + caption[1] + "</span>";
    }
    requestAnimationFrame(frame);
    return {
      play() { paused = false; },
      pause() { paused = true; },
      get paused() { return paused; },
      get duration() { return LOOP; },
    };
  }

  // small looping gesture thumbnails
  function gestureThumb(canvas, finger) {
    const ctx = canvas.getContext("2d");
    const w = (canvas.width = 480), h = (canvas.height = 300);
    let t = 0;
    (function loop() {
      t += 0.02;
      ctx.clearRect(0, 0, w, h);
      const e = { index: 0, middle: 0, ring: 0, pinky: 0, thumb: 0 };
      if (finger === "move") { /* whole hand drifts */ }
      else e[finger] = clamp(Math.sin(t * 2.2) * 1.5, 0, 1);
      const dx = finger === "move" ? Math.sin(t * 1.4) * 70 : 0;
      const dy = finger === "move" ? Math.cos(t * 1.1) * 18 : 0;
      drawHand(ctx, w / 2 + dx, h / 2 + 90 + dy, 175, e, 1);
      requestAnimationFrame(loop);
    })();
  }

  window.VMDemo = { create, gestureThumb };
})();
