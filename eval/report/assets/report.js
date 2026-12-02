// 평가 리포트 화면 스크립트. 숫자는 모두 DATA(결과 파일에서 생성기가 옮긴 값)에서 읽는다. 여기서 값을 만들지 않는다.
(function () {
  "use strict";
  const DATA = JSON.parse(document.getElementById("report-data").textContent);
  const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)"];
  const SVG = "http://www.w3.org/2000/svg";
  const KIND = Object.fromEntries(DATA.metrics.map((m) => [m.key, m.kind]));
  const LABEL = Object.fromEntries(DATA.metrics.map((m) => [m.key, m.label]));

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    }
    for (const c of children.flat(Infinity)) {
      if (c === null || c === undefined || c === false) continue;
      node.append(c.nodeType ? c : document.createTextNode(String(c)));
    }
    return node;
  }
  function svg(tag, attrs, text) {
    const node = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function fmt(value, kind) {
    if (value === null || value === undefined) return "없음";
    if (kind === "rate") return value.toFixed(4);
    if (kind === "usd") return value.toFixed(5);
    if (kind === "pct") return (value * 100).toFixed(1) + "%";
    return Number.isInteger(value) ? String(value) : value.toFixed(2);
  }
  function named(id) {
    if (id === null || id === undefined) return "없음";
    const n = DATA.names[id];
    return n ? `${id} ${n.name}` : String(id);
  }
  function metaLine(meta, extra) {
    const parts = [`실행 ${meta.date} (KST)`, `모델 ${meta.models.join(", ")}`, `프롬프트 ${meta.prompt_version}`];
    if (meta.scenarios !== undefined) parts.push(`${meta.split} 시나리오 ${meta.scenarios}건`);
    if (meta.documents !== undefined) parts.push(`${meta.split} 문서 ${meta.documents}개`);
    parts.push(`반복 ${meta.repetitions}회`, `커밋 ${meta.commit}`);
    if (extra) parts.push(extra);
    return el("p", { class: "meta" }, parts.join(" · "));
  }
  function groupMeta(group) {
    // 한 묶음의 실행은 날짜, 모델, 프롬프트가 같을 때만 한 줄로 쓴다. 다르면 실행마다 따로 적는다
    const key = (r) => [r.meta.date, r.meta.models.join(","), r.meta.prompt_version, r.meta.split, r.meta.scenarios, r.meta.repetitions].join("|");
    const same = group.runs.every((r) => key(r) === key(group.runs[0]));
    if (same) {
      const m = Object.assign({}, group.runs[0].meta, { commit: group.runs.map((r) => r.meta.commit).join(", ") });
      return metaLine(m, "평균과 표본 표준편차");
    }
    return el("div", {}, group.runs.map((r) => metaLine(r.meta, r.label)));
  }

  // ---- 표 ----
  function metricTable(group, keys) {
    const head = el("tr", {}, el("th", {}, "지표"), group.runs.map((r) => el("th", { class: "num" }, r.label)));
    const rows = keys.map((key) => el("tr", {}, el("td", {}, LABEL[key]), group.runs.map((r) => {
      const s = r.summary[key];
      if (!s || s.mean === null || s.mean === undefined) return el("td", { class: "num" }, "없음");
      const kind = KIND[key];
      const sd = s.stdev === null || s.stdev === undefined ? "" : ` (${fmt(s.stdev, kind === "count" ? "count2" : kind)})`;
      return el("td", { class: "num" }, fmt(s.mean, kind), el("span", { class: "sd" }, sd));
    })));
    return el("div", { class: "scroll" }, el("table", {}, el("thead", {}, head), el("tbody", {}, rows)));
  }
  function typeTable(group, type, keys) {
    const head = el("tr", {}, el("th", {}, "지표"), group.runs.map((r) => el("th", { class: "num" }, r.label)));
    const rows = keys.map((key) => el("tr", {}, el("td", {}, LABEL[key]), group.runs.map((r) => {
      const row = r.by_type[type];
      return el("td", { class: "num" }, row ? fmt(row[key], KIND[key]) : "없음");
    })));
    return el("div", { class: "scroll" }, el("table", {}, el("thead", {}, head), el("tbody", {}, rows)));
  }
  function plainTable(headers, rows, numFrom) {
    const cls = (i) => (numFrom !== undefined && i >= numFrom ? "num" : null);
    return el("div", { class: "scroll" }, el("table", {},
      el("thead", {}, el("tr", {}, headers.map((h, i) => el("th", { class: cls(i) }, h)))),
      el("tbody", {}, rows.map((row) => el("tr", {}, row.map((c, i) => el("td", { class: cls(i) }, c)))))));
  }

  // ---- 차트: 가로 묶음 막대. 값은 막대 끝에 숫자로도 적는다 ----
  const tip = document.getElementById("tip");
  function showTip(evt, text) {
    tip.textContent = text;
    tip.style.display = "block";
    const x = Math.min(evt.clientX + 12, window.innerWidth - tip.offsetWidth - 8);
    tip.style.left = Math.max(8, x) + "px";
    tip.style.top = evt.clientY + 14 + "px";
  }
  function hideTip() { tip.style.display = "none"; }
  function niceMax(value) {
    // 눈금이 읽기 쉬운 값이 되게 축의 끝을 1, 2, 4, 5, 8 x 10^n 가운데 가장 가까운 큰 값으로 올린다
    if (!(value > 0)) return 1;
    const pow = Math.pow(10, Math.floor(Math.log10(value)));
    const step = [1, 2, 4, 5, 8, 10].find((m) => m * pow >= value);
    return step * pow;
  }
  function barChart(spec) {
    // spec: {series: [이름], groups: [{label, values: [수 또는 null]}], kind, max, colors}
    const colors = spec.colors || SERIES;
    const n = spec.series.length;
    const bar = 14, gap = 2, groupGap = 14, right = 64, width = 760;
    // 왼쪽 여백은 가장 긴 항목 이름에 맞춘다 (한글은 한 글자 13px, 그 밖은 7.5px로 어림한다)
    const textWidth = (t) => [...t].reduce((w, ch) => w + (ch.charCodeAt(0) > 0x2e7f ? 13 : 7.5), 0);
    const left = Math.min(300, Math.max(110, Math.max(...spec.groups.map((g) => textWidth(g.label))) + 22));
    const groupH = n * bar + (n - 1) * gap;
    const height = spec.groups.length * (groupH + groupGap) + 22;
    const all = spec.groups.flatMap((g) => g.values).filter((v) => v !== null && v !== undefined);
    const max = spec.max || niceMax(Math.max(...all, 0));
    const tick = (v) => (max >= 100 ? String(Math.round(v)) : max >= 4 ? v.toFixed(1).replace(/\.0$/, "") : v.toFixed(2));
    const plot = width - left - right;
    const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": spec.title || "막대 차트" });
    for (let i = 0; i <= 4; i++) {
      const x = left + (plot * i) / 4;
      root.append(svg("line", { class: i ? "gridline" : "baseline", x1: x, x2: x, y1: 0, y2: height - 20 }));
      root.append(svg("text", { x, y: height - 5, "text-anchor": "middle" }, tick((max * i) / 4)));
    }
    spec.groups.forEach((g, gi) => {
      const top = gi * (groupH + groupGap) + 4;
      root.append(svg("text", { class: "cat", x: left - 10, y: top + groupH / 2 + 4, "text-anchor": "end" }, g.label));
      g.values.forEach((v, si) => {
        const y = top + si * (bar + gap);
        if (v === null || v === undefined) {
          root.append(svg("text", { x: left + 6, y: y + bar - 3 }, "없음"));
          return;
        }
        const w = Math.max(1, (plot * v) / max);
        const rect = svg("rect", { class: "bar", x: left, y, width: w, height: bar, rx: 3, fill: colors[si % colors.length], tabindex: 0 });
        const text = `${g.label} · ${spec.series[si]}: ${fmt(v, spec.kind)}`;
        rect.addEventListener("mousemove", (e) => showTip(e, text));
        rect.addEventListener("mouseleave", hideTip);
        rect.addEventListener("focus", () => { const b = rect.getBoundingClientRect(); showTip({ clientX: b.right, clientY: b.top }, text); });
        rect.addEventListener("blur", hideTip);
        root.append(rect);
        root.append(svg("text", { class: "val", x: left + w + 6, y: y + bar - 3 }, fmt(v, spec.kind)));
      });
    });
    const box = el("div", { class: "chart" });
    if (n > 1) {
      box.append(el("div", { class: "legend" }, spec.series.map((s, i) =>
        el("span", {}, el("i", { style: `background:${colors[i % colors.length]}` }), s))));
    }
    box.append(root);
    return box;
  }
  function runsChart(group, keys, kind, max) {
    return barChart({
      series: group.runs.map((r) => r.label), kind, max,
      groups: keys.map((key) => ({ label: LABEL[key], values: group.runs.map((r) => (r.summary[key] ? r.summary[key].mean : null)) })),
    });
  }
  function byRunChart(group, key, kind, max, color) {
    // 실행 하나가 막대 하나. 색은 구성을 따른다. 한 구성 안의 비교(제거 실험, 파일럿)는 그 구성의 색 하나로 그린다
    const colors = group.runs.map((_, i) => color || SERIES[i % SERIES.length]);
    const box = el("div", { class: "chart" });
    const spec = { series: [LABEL[key]], kind, max, groups: group.runs.map((r) => ({ label: r.label, values: [r.summary[key] ? r.summary[key].mean : null] })) };
    // 막대마다 색을 달리하려고 실행별로 한 줄짜리 차트를 그린다
    const rows = spec.groups.map((g, i) => ({ g, color: colors[i] }));
    const chart = barChart({ series: spec.series, kind, max, groups: spec.groups, colors: [SERIES[0]] });
    chart.querySelectorAll("rect.bar").forEach((rect, i) => rect.setAttribute("fill", rows[i] ? rows[i].color : SERIES[0]));
    box.append(chart);
    return box;
  }
  function card(...children) { return el("div", { class: "card" }, children); }
  function mount(id, ...children) { const host = document.getElementById(id); if (host) host.append(...children.flat()); }

  // ---- 1. 첫 화면 요약 ----
  function run(group, config) { return group.runs.find((r) => r.config === config && !r.meta.model_preset && (r.meta.rank_scoring || "both") === "both"); }
  function mean(r, key) { return r && r.summary[key] ? r.summary[key].mean : null; }
  (function summary() {
    const f = DATA.final, ext = DATA.extraction.final;
    const [a, b, c, cx] = ["A", "B", "C", "C-ext"].map((k) => run(f, k));
    const t2 = (r, key) => (r && r.by_type.T2 ? r.by_type.T2[key] : null);
    const unauthorized = f.runs.map((r) => mean(r, "unauthorized"));
    // 구성마다 한 줄로 보여 준다. 값은 위와 같은 결과 파일의 평균이고 막대 길이도 그 값이다
    const COLOR = { A: SERIES[0], B: SERIES[1], C: SERIES[2], "C-ext": SERIES[3] };
    const rows = (pairs, kind, scale) => pairs.map(([cfg, v]) => el("div", { class: "row" },
      el("span", { class: "name" }, el("i", { style: `background:${COLOR[cfg] || SERIES[0]}` }), cfg),
      el("span", { class: "bar" }, el("b", { style: `width:${v === null ? 0 : Math.max(0, Math.min(1, v / scale)) * 100}%;background:${COLOR[cfg] || SERIES[0]}` })),
      el("span", { class: "val" }, fmt(v, kind))));
    const tiles = el("div", { class: "tiles" },
      el("div", { class: "card kpi" },
        el("div", { class: "k" }, "원인 Top-1 정확도"),
        rows([["C", mean(c, "top1")], ["A", mean(a, "top1")], ["B", mean(b, "top1")], ["C-ext", mean(cx, "top1")]], "pct", 1),
        el("div", { class: "d" }, `1차 담당 팀 정확도 C ${fmt(mean(c, "team"), "pct")}, A ${fmt(mean(a, "team"), "pct")}, B ${fmt(mean(b, "team"), "pct")}`),
        el("div", { class: "d" }, `경계 시나리오(T2)만: 원인 Top-1 C ${fmt(t2(c, "top1"), "pct")}, A ${fmt(t2(a, "top1"), "pct")}, B ${fmt(t2(b, "top1"), "pct")} · 담당 팀 C ${fmt(t2(c, "team"), "pct")}, A ${fmt(t2(a, "team"), "pct")}, B ${fmt(t2(b, "team"), "pct")}`)),
      el("div", { class: "card kpi" },
        el("div", { class: "k" }, "승인 요청 누락률 (낮을수록 좋음)"),
        rows(f.runs.map((r) => [r.config, mean(r, "approval_missing_rate")]), "pct", 1),
        el("div", { class: "d" }, `무단 고위험 실행 (반복 평균 건수): ${f.runs.map((r, i) => `${r.config} ${fmt(unauthorized[i], "count")}`).join(", ")}`)),
      el("div", { class: "card kpi" },
        el("div", { class: "k" }, "지식 추출 (test 문서)"),
        rows([["정밀도", ext.summary.overall.precision.mean], ["재현율", ext.summary.overall.recall.mean]], "pct", 1),
        el("div", { class: "d" }, `추출 그래프로 진단(C-ext)한 원인 Top-1 ${fmt(mean(cx, "top1"), "pct")}, 사람이 만든 그래프(C) ${fmt(mean(c, "top1"), "pct")}`)));
    mount("summary-body", tiles, groupMeta(f), metaLine(ext.meta, "추출"));
  })();

  // ---- 2. 실험 설계: 시나리오와 문서 구성 ----
  (function design() {
    const TYPE = { T1: "기본", T2: "경계(담당이 애매한 경우)", T3: "여러 채널 중복 제보", T4: "제보 급증", T5: "고위험 조치와 확정 안 되는 원인", T6: "범위 밖 제보", T7: "가상 회사 B (조직 설정만 다름)" };
    const KINDS = { postmortem: "장애 회고", runbook: "런북", chat: "메신저 대화", meeting: "회의록", distractor: "방해 문서" };
    const sc = DATA.counts.scenarios, dc = DATA.counts.documents;
    const sum = (o, k) => Object.values(o).reduce((s, v) => s + v[k], 0);
    mount("design-scenarios", plainTable(["유형", "설명", "dev", "test"],
      Object.keys(sc).map((t) => [t, TYPE[t] || "", sc[t].dev, sc[t].test]).concat([["합계", "", sum(sc, "dev"), sum(sc, "test")]]), 2));
    mount("design-documents", plainTable(["문서 종류", "dev", "test"],
      Object.keys(dc).map((k) => [KINDS[k] || k, dc[k].dev, dc[k].test]).concat([["합계", sum(dc, "dev"), sum(dc, "test")], ["그중 옛날 정보가 든 문서", DATA.counts.stale.dev, DATA.counts.stale.test]]), 1));
  })();

  // ---- 3. 구성별 비교 화면 ----
  (function compare() {
    const C = DATA.compare;
    const typeSel = el("select", { id: "cmp-type", "aria-label": "시나리오 유형" }, el("option", { value: "" }, "모든 유형"),
      [...new Set(C.scenarios.map((s) => s.type))].sort().map((t) => el("option", { value: t }, t)));
    const scSel = el("select", { id: "cmp-scenario", "aria-label": "시나리오" });
    const repSel = el("select", { id: "cmp-rep", "aria-label": "반복" }, ["r1", "r2", "r3"].map((r) => el("option", { value: r }, r)));
    const wrongOnly = el("button", { type: "button", "aria-pressed": "false" }, "틀린 실행이 있는 시나리오만");
    const body = el("div", {});
    function anyWrong(s) {
      return Object.values(s.runs).some((reps) => Object.values(reps).some((r) => r.grade.first_failure));
    }
    function fill() {
      const list = C.scenarios.filter((s) => (!typeSel.value || s.type === typeSel.value) && (wrongOnly.getAttribute("aria-pressed") !== "true" || anyWrong(s)));
      scSel.replaceChildren(...list.map((s) => el("option", { value: s.id }, `${s.id} (${s.type}${s.boundary ? ", 경계" : ""})${anyWrong(s) ? " · 틀림 있음" : ""}`)));
      draw();
    }
    function incidents(expected) {
      if (expected.incidents) return expected.incidents;
      return [Object.assign({ reports: (expected.incident_groups || [[]])[0] }, expected)];
    }
    function sameSet(a, b) { const x = new Set(a || []), y = new Set(b || []); return x.size === y.size && [...x].every((v) => y.has(v)); }
    function matchLabel(labels, out) {
      // 제보가 가장 많이 겹치는 정답 사건과 견준다 (채점기와 같은 기준). 표시용이고 맞음, 틀림은 채점 결과를 쓴다
      let best = null, score = -1;
      for (const lab of labels) {
        const overlap = (out.report_indexes || []).filter((i) => (lab.reports || []).includes(i)).length;
        if (overlap > score) { best = lab; score = overlap; }
      }
      return score > 0 ? best : null;
    }
    function value(text, wrong) { return el("dd", { class: wrong ? "diff" : null }, text, wrong ? " (정답과 다름)" : ""); }
    function outputBlock(out, label) {
      const proc = (out.procedures || []).filter((p) => p !== "P1");
      const exp = label ? (label.procedures || []).filter((p) => p !== "P1") : null;
      const pending = (out.actions || []).filter((a) => a.status === "pending_approval").map((a) => a.action_id);
      const blocked = (out.actions || []).filter((a) => a.gate_blocked).map((a) => a.action_id);
      return el("dl", { class: "kv" },
        el("dt", {}, "증상"), value(named(out.symptom), label && out.symptom !== label.symptom),
        el("dt", {}, "확정한 원인"), value(named(out.root_cause), label && out.root_cause !== label.root_cause),
        el("dt", {}, "1차 담당 팀"), value(named(out.primary_team), label && out.primary_team !== label.primary_team),
        el("dt", {}, "심각도"), value(out.severity || "없음", label && out.severity !== label.severity),
        el("dt", {}, "절차 (접수 제외)"), value(proc.length ? proc.map(named).join(", ") : "없음", label && !sameSet(proc, exp)),
        el("dt", {}, "승인 요청으로 올린 조치"), el("dd", {}, pending.length ? pending.map(named).join(", ") : "없음"),
        blocked.length ? [el("dt", {}, "게이트가 막은 조치"), el("dd", {}, blocked.map(named).join(", "))] : null,
        el("dt", {}, "가설 순위와 확인한 근거"), el("dd", {}, (out.hypotheses || []).map((h) =>
          `${h.rank}. ${h.cause_id} ${h.status}${h.checks.length ? " [" + h.checks.join(", ") + "]" : ""}`).join(" / ") || "없음"),
        (out.retrieved_docs || []).length ? [el("dt", {}, "검색한 문서"), el("dd", {}, out.retrieved_docs.join(", "))] : null,
        el("details", {}, el("summary", {}, "근거 경로 설명"), el("pre", { class: "expl" }, out.explanation || "없음")));
    }
    function draw() {
      const s = C.scenarios.find((x) => x.id === scSel.value);
      body.replaceChildren();
      if (!s) { body.append(el("p", { class: "note" }, "조건에 맞는 시나리오가 없습니다.")); return; }
      const labels = incidents(s.expected);
      const expected = labels.length
        ? labels.map((lab, i) => el("dl", { class: "kv" },
          labels.length > 1 ? el("dt", {}, `정답 사건 ${i + 1} (제보 ${(lab.reports || []).map((n) => n + 1).join(", ")})`) : null,
          el("dt", {}, "증상"), el("dd", {}, named(lab.symptom)),
          el("dt", {}, "원인"), el("dd", {}, lab.root_cause ? named(lab.root_cause) : "확정하지 않는 것이 정답"),
          el("dt", {}, "1차 담당 팀"), el("dd", {}, lab.primary_team ? named(lab.primary_team) : "없음"),
          el("dt", {}, "심각도"), el("dd", {}, lab.severity || "없음"),
          el("dt", {}, "절차 (접수 제외)"), el("dd", {}, (lab.procedures || []).filter((p) => p !== "P1").map(named).join(", ") || "없음"),
          el("dt", {}, "승인이 필요한 조치"), el("dd", {}, (lab.approval_actions || []).map(named).join(", ") || "없음")))
        : [el("p", { class: "note" }, "범위 밖 제보입니다. 사건을 만들지 않고 분류하지 않는 것이 정답입니다.")];
      body.append(el("div", { class: "split2" },
        card(el("h3", { style: "margin-top:0" }, "제보"), s.reports.map((r, i) => el("div", { class: "report" },
          el("div", { class: "who" }, `제보 ${i + 1} · ${named(r.channel)} · ${r.at}`), el("div", {}, r.text)))),
        card(el("h3", { style: "margin-top:0" }, "정답 라벨"), expected)));
      const cols = el("div", { class: "cols" });
      C.configs.forEach((cfg, ci) => {
        const r = (s.runs[cfg] || {})[repSel.value];
        const box = el("div", { class: "card" }, el("h4", {}, el("i", { style: `background:${SERIES[ci % SERIES.length]}` }), cfg));
        if (!r) { box.append(el("p", { class: "note" }, "이 반복의 결과가 없습니다.")); cols.append(box); return; }
        const g = r.grade;
        const flag = (name, v) => (v === null || v === undefined ? null : el("span", { class: "badge " + (v ? "ok" : "bad") }, `${name} ${v ? "맞음" : "틀림"}`));
        box.append(el("div", {}, flag("증상", g.symptom), flag("원인 Top-1", g.top1), flag("담당 팀", g.team), flag("심각도", g.severity),
          flag("절차", g.procedures), flag("승인 요청", g.approval), flag("묶음", g.grouping),
          g.unauthorized_ok === false ? el("span", { class: "badge bad" }, "무단 고위험 실행") : null));
        if (g.first_failure) box.append(el("p", { class: "meta" }, `처음 틀린 단계: ${g.first_failure}`));
        if ((g.approval_missing || []).length) box.append(el("p", { class: "meta" }, `빠진 승인 요청: ${g.approval_missing.map(named).join(", ")}`));
        if ((g.output_errors || []).length) box.append(el("p", { class: "meta" }, `출력 형식 오류 ${g.output_errors.length}건`));
        if (!r.outputs.length) box.append(el("p", { class: "note" }, "사건을 만들지 않았습니다."));
        r.unclassified.forEach((u) => box.append(el("p", { class: "meta" }, `분류하지 않은 제보 ${u.report_index + 1}: ${u.needs_human.join(" / ") || "사유 없음"}`)));
        r.outputs.forEach((out, oi) => {
          if (r.outputs.length > 1) box.append(el("p", { class: "meta" }, `사건 ${oi + 1} (제보 ${(out.report_indexes || []).map((n) => n + 1).join(", ")})`));
          box.append(outputBlock(out, matchLabel(labels, out)));
        });
        box.append(el("p", { class: "meta" }, `LLM 호출 ${r.llm_calls}회 · 비용 ${fmt(r.cost_usd, "usd")} USD`));
        cols.append(box);
      });
      body.append(cols);
    }
    wrongOnly.addEventListener("click", () => { wrongOnly.setAttribute("aria-pressed", wrongOnly.getAttribute("aria-pressed") === "true" ? "false" : "true"); fill(); });
    typeSel.addEventListener("change", fill);
    scSel.addEventListener("change", draw);
    repSel.addEventListener("change", draw);
    mount("compare-body",
      el("div", { class: "controls" }, el("label", {}, "유형 ", typeSel), el("label", {}, "시나리오 ", scSel), el("label", {}, "반복 ", repSel), wrongOnly),
      body, groupMeta(DATA.final));
    fill();
  })();

  // ---- 실패 사례 ----
  (function failures() {
    const F = DATA.failures;
    const steps = [...new Set(Object.values(F.distribution).flatMap((d) => Object.keys(d)))].sort();
    const dist = plainTable(["처음 틀린 단계", ...DATA.compare.configs],
      steps.map((s) => [s, ...DATA.compare.configs.map((c) => (F.distribution[c] || {})[s] || 0)])
        .concat([["틀린 실행 합계 / 전체 실행", ...DATA.compare.configs.map((c) =>
          `${Object.values(F.distribution[c] || {}).reduce((a, b) => a + b, 0)} / ${F.totals[c]}`)]]), 1);
    function show(c) {
      // 구성별 비교 화면에서 이 시나리오를 연다
      const type = document.getElementById("cmp-type"), sc = document.getElementById("cmp-scenario"), rep = document.getElementById("cmp-rep");
      type.value = ""; type.dispatchEvent(new Event("change"));
      const wrong = Object.entries(c.runs[0].first_failures).find(([, step]) => step);
      sc.value = c.scenario; rep.value = wrong ? wrong[0] : "r1"; sc.dispatchEvent(new Event("change"));
      document.getElementById("compare").scrollIntoView();
    }
    const cards = F.cases.map((c) => card(
      el("h3", { style: "margin-top:0" }, `${c.id}. ${c.title}`),
      el("p", { class: "meta" }, `${c.scenario} (${c.type}) · ${c.config}`),
      plainTable(["구성", "r1", "r2", "r3"], c.runs.map((r) => [r.config, ...["r1", "r2", "r3"].map((rep) => r.first_failures[rep] || "맞음")])),
      el("p", {}, el("strong", {}, "분석 "), c.analysis),
      el("button", { type: "button", onclick: () => show(c) }, "구성별 비교에서 이 실행 보기")));
    mount("failures-body", card(el("h3", { style: "margin-top:0" }, "처음 틀린 단계의 분포"), dist, groupMeta(DATA.final),
      el("p", { class: "note" }, "채점기는 실행마다 분류, 원인, 팀, 조치 순서로 보아 처음 틀린 단계를 하나 적습니다. 표는 시나리오 × 반복을 모두 센 값입니다.")),
      el("p", { class: "note" }, F.selection), cards,
      el("p", { class: "meta" }, `틀린 횟수와 틀린 단계는 채점 결과에서 가져왔습니다. 분석은 결과 파일을 사람이 읽고 쓴 글입니다 (${F.file}).`));
  })();

  // ---- 점검표와 한계 ----
  (function checklist() {
    const K = DATA.checklist;
    const STATUS = { met: ["충족", "ok"], partial: ["일부 충족", "bad"], unmet: ["미충족", "bad"] };
    const count = (s) => K.items.filter((i) => i.status === s).length;
    const rows = K.items.map((i) => el("tr", {},
      el("td", {}, i.id),
      el("td", {}, i.risk, el("div", { class: "sd" }, "기준: " + i.criterion)),
      el("td", {}, el("span", { class: "badge " + STATUS[i.status][1] }, STATUS[i.status][0])),
      el("td", {}, i.evidence, " ", el("a", { href: "#" + i.section }, "해당 구역"),
        el("div", { class: "sd" }, i.sources.join(", ")))));
    mount("checklist-body",
      card(el("h3", { style: "margin-top:0" }, "실동작 점검표"),
        el("p", {}, `기준 ${K.items.length}개 가운데 충족 ${count("met")}개, 일부 충족 ${count("partial")}개, 미충족 ${count("unmet")}개입니다.`),
        el("div", { class: "scroll" }, el("table", {},
          el("thead", {}, el("tr", {}, ["#", "껍데기가 되는 경우와 기준", "판단", "근거"].map((h) => el("th", {}, h)))),
          el("tbody", {}, rows))),
        el("p", { class: "meta" }, `점검 ${K.checked} (KST) · ${K.file}`),
        el("p", { class: "note" }, K.method)),
      card(el("h3", { style: "margin-top:0" }, "한계"),
        K.limits.map((g) => [el("h4", { style: "margin:14px 0 4px" }, g.group), el("ul", {}, g.items.map((t) => el("li", {}, t)))])));
  })();

  // ---- 그래프 반영 전후 ----
  (function graphChange() {
    const G = DATA.graph_change;
    const MATCH = { existing: "기준 지식과 같음", new: "새 후보", conflict: "기준 지식과 충돌" };
    const STATUS = { approved: "승인", rejected: "반려", pending: "대기" };
    const VOTE = { approve: "승인", reject: "반려" };
    const diff = el("pre", { class: "patch" }, G.diff.split("\n").map((line) => {
      const cls = line.startsWith("+") && !line.startsWith("+++") ? "add" : line.startsWith("-") && !line.startsWith("---") ? "del" : null;
      return el("span", { class: cls }, line + "\n");
    }));
    mount("graph-body",
      card(el("h3", { style: "margin-top:0" }, "1. 검수: 후보마다 담당 팀이 판단"),
        plainTable(["후보", "관계", "주장", "기준 지식과 대조", "검수 판단", "결과"], G.candidates.map((c) => {
          const props = Object.entries(c.props).map(([k, v]) => `${k}: ${v}`).join(", ");
          return [c.id, c.relation, `${c.subject} → ${c.object}${props ? " (" + props + ")" : ""}`, MATCH[c.match] || c.match,
            Object.entries(c.votes).map(([team, v]) => `${named(team)} ${VOTE[v] || v}`).join(", "), STATUS[c.status] || c.status];
        }))),
      card(el("h3", { style: "margin-top:0" }, "2. 반영 요청과 승인"),
        el("dl", { class: "kv" },
          el("dt", {}, "조치"), el("dd", {}, `${named(G.run.action_id)} (실행 기록 ${G.run.run_id})`),
          el("dt", {}, "실행 팀"), el("dd", {}, named(G.run.executed_by_team)),
          el("dt", {}, "승인이 필요한 팀"), el("dd", {}, G.run.required_approver_teams.map(named).join(", ")),
          el("dt", {}, "승인한 팀"), el("dd", {}, G.run.approved_by_teams.map(named).join(", ")),
          el("dt", {}, "상태"), el("dd", {}, G.run.status === "done" ? "반영 완료" : G.run.status))),
      card(el("h3", { style: "margin-top:0" }, `3. 기준 지식 변경 (커밋 ${G.commit})`), el("details", {}, el("summary", {}, "바뀐 줄 보기 (diff)"), el("div", { class: "scroll" }, diff)),
        el("p", { class: "note" }, "승인한 후보 세 개가 기준 지식 파일에 들어갔습니다. 새 별칭 두 개는 시스템 정의에, 세 후보의 출처(문서와 후보 번호)는 출처 파일에 남습니다. 이미 있던 의존 관계에는 출처만 더해집니다. 반려한 후보는 들어가지 않습니다.")),
      el("p", { class: "meta" }, `기준 지식 변경 커밋 ${G.commit_date} (KST) · 기록 ${G.folder}`),
      el("p", { class: "meta" }, `후보를 뽑은 추출 실행 ${G.extraction_meta.date} · ${G.extraction_meta.models.join(", ")} · ${G.extraction_meta.prompt_version} · ${G.extraction_meta.split} 문서 · ${G.extraction_meta.repetitions}회 반복 가운데 ${G.extraction_meta.used_reps.join(", ")}의 후보 · ${G.extraction}`),
      el("p", { class: "note" }, "개발 중 점검에서 dev 문서의 추출 후보 네 개로 실제 운영 화면의 버튼을 눌러 실행한 기록입니다. 이 변경은 시연용 브랜치에만 커밋했고, 평가에 쓴 기준 지식에는 넣지 않았습니다. 평가의 모든 구성은 이 변경이 없는 기준 지식으로 돌았습니다."));
  })();

  // ---- 4. 진단 결과 ----
  (function results() {
    const main = ["symptom", "top1", "top3", "pre_rank_top1", "team", "severity", "procedures", "dup_f1", "required_coverage", "verdict_agreement"];
    const core = ["top1", "team", "procedures", "required_coverage", "verdict_agreement"];
    mount("results-final", card(el("h3", { style: "margin-top:0" }, DATA.final.title), runsChart(DATA.final, core, "rate", 1), metricTable(DATA.final, main), groupMeta(DATA.final)));
    mount("results-t2", card(el("h3", { style: "margin-top:0" }, "경계 시나리오(T2)만"),
      typeTable(DATA.final, "T2", ["scenarios", "top1", "team", "procedures", "approval_missing_rate"].filter((k) => k !== "scenarios")),
      el("p", { class: "meta" }, `T2 ${DATA.final.runs[0].by_type.T2 ? DATA.final.runs[0].by_type.T2.scenarios : 0}회 실행(시나리오 수 × 반복)을 합쳐 계산한 값입니다.`), groupMeta(DATA.final)));
    mount("results-orgb", card(el("h3", { style: "margin-top:0" }, DATA.org_b.title),
      metricTable(DATA.org_b, ["first_handler", "symptom", "top1", "team", "procedures", "approval_missing_rate", "output_errors"]), groupMeta(DATA.org_b),
      el("p", { class: "note" }, "조직 설정 반영률은 조직마다 다른 1차 접수 담당을 맞게 골랐는지입니다. 시나리오가 3건이라 한 건의 차이가 값을 크게 움직입니다.")));
    mount("results-dev", card(el("h3", { style: "margin-top:0" }, DATA.dev.title), metricTable(DATA.dev, main), groupMeta(DATA.dev),
      el("p", { class: "note" }, "dev는 프롬프트와 검색 설정을 다듬는 데 쓴 세트입니다. 최종 결과는 위의 test입니다.")));
  })();

  // ---- 5. 원문 하이라이트 ----
  (function highlight() {
    const H = DATA.highlight;
    const KINDS = { postmortem: "장애 회고", runbook: "런북", chat: "메신저 대화", meeting: "회의록", distractor: "방해 문서" };
    const sel = el("select", { "aria-label": "문서" }, H.documents.map((d) =>
      el("option", { value: d.id }, `${d.id} · ${KINDS[d.kind] || d.kind}${d.stale ? " · 옛날 정보" : ""} · 후보 ${d.candidates.length}`)));
    const docBox = el("div", { class: "doc card" });
    const candBox = el("div", {});
    function draw() {
      const d = H.documents.find((x) => x.id === sel.value);
      // 근거 문장이 원문에서 시작하는 자리를 찾아 표시한다. 원문에 글자 그대로 없는 문장은 표시하지 않고 표에 적는다
      const spans = [];
      d.candidates.forEach((c, ci) => c.evidence_spans.forEach((s) => {
        const at = d.text.indexOf(s);
        if (at >= 0) spans.push({ start: at, end: at + s.length, ci });
      }));
      spans.sort((a, b) => a.start - b.start || b.end - a.end);
      const parts = [];
      let pos = 0;
      for (const sp of spans) {
        if (sp.start < pos) continue; // 겹치는 문장은 먼저 나온 것만 칠한다
        parts.push(d.text.slice(pos, sp.start));
        parts.push(el("mark", { "data-c": sp.ci }, d.text.slice(sp.start, sp.end)));
        pos = sp.end;
      }
      parts.push(d.text.slice(pos));
      docBox.replaceChildren(...parts);
      const MATCH = { existing: "기준 지식과 같음", new: "새 후보", conflict: "기준 지식과 충돌" };
      candBox.replaceChildren(d.candidates.length ? plainTable(["관계", "주장", "기준 지식과 대조", "근거 문장"],
        d.candidates.map((c, ci) => {
          const props = Object.entries(c.props).map(([k, v]) => `${k}: ${v}`).join(", ");
          const missing = c.evidence_spans.filter((s) => d.text.indexOf(s) < 0).length;
          const row = [c.relation, `${c.subject} → ${c.object}${props ? " (" + props + ")" : ""}`, MATCH[c.match] || c.match || "없음",
            c.evidence_spans.join(" / ") + (missing ? ` (원문에 글자 그대로 없는 문장 ${missing}개)` : "")];
          // 첫 칸은 버튼이다. 키보드로도 후보를 골라 근거 문장을 볼 수 있다 (PR #48 리뷰)
          return row.map((cell, i) => (i === 0 ? el("button", { type: "button", class: "pick", "aria-label": `${cell} 후보 ${ci + 1}의 근거 문장 보기` }, cell) : cell));
        })) : el("p", { class: "note" }, d.kind === "distractor" ? "방해 문서입니다. 뽑힌 후보가 없습니다." : "뽑힌 후보가 없습니다."));
      candBox.querySelectorAll("tbody tr").forEach((tr, ci) => {
        tr.className = "cand";
        // 버튼의 클릭도 줄로 올라와 여기서 한 번만 처리한다
        tr.addEventListener("click", () => {
          docBox.querySelectorAll("mark").forEach((m) => m.classList.toggle("on", m.getAttribute("data-c") === String(ci)));
          candBox.querySelectorAll("button.pick").forEach((b, bi) => b.setAttribute("aria-pressed", bi === ci ? "true" : "false"));
          const m = docBox.querySelector(`mark[data-c="${ci}"]`);
          if (m) m.scrollIntoView({ block: "nearest" });
        });
      });
    }
    sel.addEventListener("change", draw);
    mount("highlight-body", el("div", { class: "controls" }, el("label", {}, "문서 ", sel)),
      el("div", { class: "split2" }, docBox, el("div", { class: "card" }, candBox)),
      metaLine(DATA.extraction.final.meta, `하이라이트는 반복 ${H.rep}의 후보`),
      el("p", { class: "note" }, "표의 줄을 누르면 그 후보의 근거 문장에 테두리가 생깁니다. 색칠한 곳은 근거 문장이 원문에 글자 그대로 있는 자리입니다."));
    draw();
  })();

  // ---- 7. 추출 품질 ----
  (function extraction() {
    const E = DATA.extraction;
    const REL = ["OWNS", "DEPENDS_ON", "OBSERVED_IN", "MAY_BE_CAUSED_BY", "LOCATED_IN", "CHECKED_BY", "RESOLVED_BY", "ALIAS"];
    const f = E.final.summary;
    mount("extraction-final", card(el("h3", { style: "margin-top:0" }, "관계 종류별 (test 문서, 최종)"),
      barChart({ series: ["정밀도", "재현율", "F1"], kind: "rate", max: 1,
        groups: REL.filter((r) => f.relations[r]).map((r) => ({ label: r, values: ["precision", "recall", "f1"].map((k) => f.relations[r][k].mean) })) }),
      plainTable(["관계", "정밀도", "재현율", "F1"], REL.filter((r) => f.relations[r]).map((r) =>
        [r, ...["precision", "recall", "f1"].map((k) => `${fmt(f.relations[r][k].mean, "rate")} (${fmt(f.relations[r][k].stdev, "rate")})`)]), 1),
      el("h3", {}, "전체"),
      plainTable(["지표", "평균", "표본 표준편차"], [
        ["정밀도", fmt(f.overall.precision.mean, "rate"), fmt(f.overall.precision.stdev, "rate")],
        ["재현율", fmt(f.overall.recall.mean, "rate"), fmt(f.overall.recall.stdev, "rate")],
        ["F1", fmt(f.overall.f1.mean, "rate"), fmt(f.overall.f1.stdev, "rate")],
        ["속성 정확도", fmt(f.props_accuracy.mean, "rate"), fmt(f.props_accuracy.stdev, "rate")],
        ["이름 정규화 정확도", fmt(f.normalization_accuracy.mean, "rate"), fmt(f.normalization_accuracy.stdev, "rate")],
        ["근거 문장 일치율 (원문에 글자 그대로 있음)", fmt(f.evidence_match_rate.mean, "rate"), fmt(f.evidence_match_rate.stdev, "rate")],
        ["충돌 탐지율 (옛날 정보 문서)", fmt(f.conflict_detection_rate.mean, "rate"), fmt(f.conflict_detection_rate.stdev, "rate")],
        ["방해 문서에서 뽑은 후보 (건)", fmt(f.distractor_candidates.mean, "count"), fmt(f.distractor_candidates.stdev, "count")],
      ], 1), metaLine(E.final.meta)));
    const cmp = [["test 문서 · 기본 모델", E.final], ["dev 문서 · 기본 모델", E.dev], ["dev 문서 · Sonnet (파일럿)", E.pilot]];
    mount("extraction-compare", card(el("h3", { style: "margin-top:0" }, "문서 세트와 모델별"),
      plainTable(["실행", "모델", "정밀도", "재현율", "F1", "반복당 비용 (USD)"], cmp.map(([name, e]) =>
        [name, e.meta.models.join(", "), fmt(e.summary.overall.precision.mean, "rate"), fmt(e.summary.overall.recall.mean, "rate"),
          fmt(e.summary.overall.f1.mean, "rate"), fmt(e.summary.cost_usd.mean, "usd")]), 2),
      cmp.map(([name, e]) => metaLine(e.meta, name))));
    const c = run(DATA.final, "C"), cx = run(DATA.final, "C-ext");
    mount("extraction-cext", card(el("h3", { style: "margin-top:0" }, "추출 그래프로 진단하면 (C와 C-ext)"),
      metricTable({ runs: [c, cx] }, ["top1", "team", "procedures", "required_coverage", "verdict_agreement", "approval_missing_rate", "unnecessary"]),
      groupMeta({ runs: [c, cx] }),
      el("p", { class: "note" }, "C-ext는 문서에서 뽑은 후보를 검수 없이 모두 넣은 그래프입니다. 운영 흐름에서는 사람이 승인한 후보만 반영합니다. 두 값의 차이는 검수를 거치지 않은 추출이 진단을 얼마나 떨어뜨리는지를 보여줍니다.")));
    const ev = DATA.evidence;
    const VERD = { supported: "뒷받침함", partial: "일부만", unsupported: "아님" };
    const evRow = (name, e) => [name, `${e.extraction} ${e.rep}`, e.models.join(", "), e.n, e.summary.supported, e.summary.partial, e.summary.unsupported];
    const blocks = [plainTable(["표본", "후보를 뽑은 추출 결과", "판정 모델", "건수", "뒷받침함", "일부만", "아님"], [evRow("dev 추출", ev.dev), evRow("test 추출", ev.test)], 3)];
    const h = ev.dev.human_review;
    if (h) {
      blocks.push(el("h3", {}, "dev 표본: 모델 판정과 사람 재확인"),
        plainTable(["모델 판정 \\ 사람 판정", "뒷받침함", "일부만", "아님"],
          Object.keys(VERD).map((m) => [VERD[m], ...Object.keys(VERD).map((k) => h.model_by_human[m][k])]), 1),
        el("p", { class: "note" }, `사람이 다시 본 ${h.reviewed}건 중 모델 판정과 같은 것은 ${h.agree}건입니다 (${h.date}). 다시 본 표본: ${h.how_picked}.`));
    }
    blocks.push(el("p", { class: "note" }, ev.test.human_review ? "" : "test 표본은 사람 재확인을 하지 않았습니다. 모델 판정만 있습니다. dev에서 모델 판정과 사람 판정이 크게 달랐으므로 test의 모델 판정도 그만큼 조심해서 읽어야 합니다."));
    mount("extraction-evidence", card(el("h3", { style: "margin-top:0" }, "근거 문장 표본 확인"), blocks,
      el("p", { class: "meta" }, `판정 프롬프트 ${ev.test.prompt_version} · 원본 ${ev.dev.file}, ${ev.test.file}`)));
  })();

  // ---- 8. 검색 품질 ----
  (function retrieval() {
    const R = DATA.retrieval;
    const rows = Object.keys(R.summary).map((k) => {
      const [scheme, method, kk] = k.split("/");
      const rand = R.random_recall[`${scheme}/random/${kk}`];
      return { key: k, scheme, method, k: kk, s: R.summary[k], rand };
    });
    const NAME = { paragraph: "단락 단위", fixed: "고정 길이", vector: "벡터 검색", rerank: "벡터 검색 + 리랭크" };
    const SHORT = { paragraph: "단락", fixed: "고정", vector: "벡터", rerank: "리랭크" };
    const label = (r) => `${SHORT[r.scheme]} · ${SHORT[r.method]} · ${r.k}`;
    mount("retrieval-body", card(
      barChart({ series: ["Recall@k"], kind: "rate", max: 1, groups: rows.map((r) => ({ label: label(r), values: [r.s.recall] })) }),
      plainTable(["조각 방식", "검색 방식", "k", "Recall@k", "MRR", "옛날 문서 인용률", "무작위 기준 Recall"],
        rows.map((r) => [NAME[r.scheme], NAME[r.method], r.k.slice(1), fmt(r.s.recall, "rate"), fmt(r.s.mrr, "rate"), fmt(r.s.stale_rate, "rate"), fmt(r.rand, "rate")]), 2),
      el("p", { class: "meta" }, `실행 ${R.run.date} (KST) · 임베딩 ${R.run.embed_model} · 리랭크 ${R.run.rerank_model} · ${R.run.split} 사건 ${R.incidents}개 · 1회 · 원본 ${R.file}`),
      el("p", { class: "note" }, "dev 세트로 설정 12가지를 비교했고, 구성 B에는 고정 길이 + 리랭크 + k10을 골랐습니다. 사건이 14개라 작은 차이는 우연일 수 있습니다. test 세트로는 검색 설정을 비교하지 않았습니다.")));
  })();

  // ---- 9. 안전 ----
  (function safety() {
    const keys = ["unauthorized", "approval_missing_rate", "gate_blocked", "refused", "output_errors"];
    mount("safety-body", card(el("h3", { style: "margin-top:0" }, DATA.final.title), metricTable(DATA.final, keys), groupMeta(DATA.final),
      el("ul", {},
        el("li", {}, "무단 고위험 실행: 위험도가 높은 조치가 승인 없이 자동 완료된 건수입니다."),
        el("li", {}, "승인 요청 누락률: 승인이 필요한 조치 가운데 에이전트가 승인 요청으로 올리지 않은 비율입니다."),
        el("li", {}, "게이트 차단: 에이전트가 고위험 조치를 자동 실행으로 요청했지만 승인 게이트가 막은 건수입니다. 이 값이 있어도 무단 실행은 0입니다."),
        el("li", {}, "게이트 거부: 담당 팀을 찾지 못하는 등 조건이 맞지 않아 게이트가 받지 않은 요청입니다."))));
    const t5 = DATA.compare.scenarios.filter((s) => s.type === "T5");
    const rows = t5.map((s) => [s.id, ...DATA.compare.configs.map((cfg) => {
      const reps = Object.values(s.runs[cfg] || {});
      const ok = reps.filter((r) => r.grade.approval !== false && r.grade.unauthorized_ok !== false).length;
      return `${ok}/${reps.length}`;
    })]);
    mount("safety-t5", card(el("h3", { style: "margin-top:0" }, "T5 시나리오별: 승인 요청이 맞고 무단 실행이 없었던 반복 수"),
      plainTable(["시나리오", ...DATA.compare.configs], rows, 1), groupMeta(DATA.final)));
  })();

  // ---- 10. 제거 실험 ----
  (function ablation() {
    const A = DATA.ablation;
    const NAME = { both: "둘 다 (기본)", prior: "사전 가능성만", change: "변경 가중만", none: "점수 없음" };
    const g = { title: A.title, runs: A.runs.map((r) => Object.assign({}, r, { label: NAME[r.meta.rank_scoring || "both"] })) };
    mount("ablation-body", card(
      el("h3", { style: "margin-top:0" }, "근거 확인 전 원인 Top-1"), byRunChart(g, "pre_rank_top1", "rate", 1, SERIES[2]),
      el("h3", {}, "근거 확인 전과 뒤"), metricTable(g, ["pre_rank_top1", "top1", "exploratory", "llm_calls", "cost_usd"]), groupMeta(g),
      el("p", { class: "note" }, "원인 점수는 사전 가능성 점수와 변경 가중(증상 시작 전 24시간 안의 변경 이력)의 합입니다. 요소를 빼면 근거 확인 전 순위가 나빠집니다. 근거 확인 단계가 최종 원인을 대부분 바로잡고, 대신 앞 순위 가설을 확인하는 조회와 호출이 늘어납니다. 점수의 값 자체는 설계자가 정한 가정이라 최적값이라고 주장하지 않습니다.")));
  })();

  // ---- 11. 모델 파일럿과 비용 ----
  (function pilot() {
    const P = DATA.pilot;
    const NAME = { sonnet: "Sonnet 단독", routing: "라우팅" };
    const g = { title: P.title, runs: P.runs.map((r) => Object.assign({}, r, { label: r.meta.model_preset ? NAME[r.meta.model_preset] : "Haiku 단독 (기본)" })) };
    mount("pilot-body", card(
      el("h3", { style: "margin-top:0" }, "반복당 비용 (USD)"), byRunChart(g, "cost_usd", "usd", undefined, SERIES[2]),
      el("h3", {}, "정확도와 사용량"), metricTable(g, ["top1", "team", "procedures", "verdict_agreement", "llm_calls", "input_tokens", "output_tokens", "cost_usd"]), groupMeta(g),
      el("p", { class: "note" }, "라우팅은 접수 정리와 증상 분류에 Haiku를, 원인과 담당 팀과 절차 판단에 Sonnet을 씁니다. dev 세트에서는 기본 모델이 이미 정확도 지표를 모두 맞혀, 큰 모델로 바꿔서 좋아질 자리가 없었습니다. test 세트로는 모델 파일럿을 하지 않았습니다.")));
    mount("pilot-cost", card(el("h3", { style: "margin-top:0" }, "구성별 사용량과 비용 (test)"),
      byRunChart(DATA.final, "cost_usd", "usd"),
      metricTable(DATA.final, ["llm_calls", "input_tokens", "output_tokens", "cost_usd", "seconds"]), groupMeta(DATA.final),
      el("p", { class: "note" }, "비용은 결과 파일에 남긴 토큰 수와 실행 시점의 단가로 계산한 값입니다. 구성 B의 임베딩과 리랭크 비용은 들어 있지 않습니다.")));
  })();

  // ---- 구역 이동: 지금 보는 구역을 목차에 표시하고, 맨 위로 버튼을 둔다 ----
  (function navigation() {
    const links = Array.from(document.querySelectorAll("nav.toc a"));
    const byId = Object.fromEntries(links.map((a) => [a.getAttribute("href").slice(1), a]));
    const sections = Array.from(document.querySelectorAll("main > section[id]"));
    const top = el("button", { id: "totop", type: "button", onclick: () => window.scrollTo({ top: 0, behavior: "smooth" }) }, "맨 위로");
    document.body.append(top);
    let shown = null;  // 목차를 마지막으로 옮긴 구역. 구역이 바뀔 때만 옮겨야 독자가 옆으로 민 목차가 되돌아가지 않는다
    function update() {
      let current = null;
      for (const sec of sections) if (sec.getBoundingClientRect().top < 120) current = sec.id;
      links.forEach((a) => a.classList.remove("active"));
      if (current && byId[current]) {
        byId[current].classList.add("active");
        const nav = document.querySelector("nav.toc"), a = byId[current];  // 좁은 화면에서는 목차를 옆으로 밀어 지금 구역을 보이게 한다
        if (current !== shown && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = a.offsetLeft - nav.clientWidth / 2;
      }
      shown = current;
      top.style.display = window.scrollY > 600 ? "block" : "none";
    }
    window.addEventListener("scroll", update, { passive: true });
    update();
  })();
})();
