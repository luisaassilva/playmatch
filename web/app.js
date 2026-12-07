"use strict";
const API = window.PLAYMATCH_API_URL.replace(/\/$/, "");
const MAX = 5;
const $ = (id) => document.getElementById(id);
const state = { selected: [], suggestions: [], active: -1, lastQuery: null, modelVersion: null };

function el(tag, props = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null) n.setAttribute(k, v);
  }
  for (const c of children) n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return n;
}

async function api(path, opts = {}, timeoutMs = 90000) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const r = await fetch(API + path, { ...opts, signal: ctrl.signal,
      headers: { "Content-Type": "application/json" } });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) {
      const d = body.detail;
      const msg = Array.isArray(d) ? d.map((x) => x.msg.replace(/^Value error, /, "")).join(" ") : d;
      throw Object.assign(new Error(msg || "Erro na API."), { status: r.status });
    }
    return body;
  } finally { clearTimeout(t); }
}

const money = (p) => (p === null ? "preço não informado" : p === 0 ? "gratuito" : "US$ " + p.toFixed(2));

// ------------------------------------------------------------ busca com autocompletar
let debounce;
$("q").addEventListener("input", () => {
  clearTimeout(debounce);
  const q = $("q").value.trim();
  $("msg-busca").textContent = "";
  if (q.length < 3) return hideSuggestions();
  debounce = setTimeout(() => search(q), 150);
});

async function search(q) {
  try {
    const { items } = await api("/games/search?q=" + encodeURIComponent(q) + "&limit=8", {}, 60000);
    if ($("q").value.trim() !== q) return;
    state.suggestions = items;
    state.active = -1;
    const ul = $("sugestoes");
    ul.replaceChildren();
    if (!items.length) {
      hideSuggestions();
      $("msg-busca").textContent = "Nenhum jogo encontrado com esse nome.";
      return;
    }
    items.forEach((g, i) => {
      const li = el("li", { role: "option", id: "sug-" + i, "aria-selected": "false",
        class: g.available ? "" : "indisp", onmousedown: (e) => { e.preventDefault(); pick(i); } },
        g.title, g.available ? "" : " (poucos dados)");
      ul.append(li);
    });
    ul.hidden = false;
    $("q").setAttribute("aria-expanded", "true");
  } catch (e) {
    $("msg-busca").textContent = "Não foi possível buscar agora. " + friendly(e);
  }
}

function hideSuggestions() {
  $("sugestoes").hidden = true;
  $("q").setAttribute("aria-expanded", "false");
  $("q").removeAttribute("aria-activedescendant");
}

$("q").addEventListener("keydown", (e) => {
  const n = state.suggestions.length;
  if ($("sugestoes").hidden || !n) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    state.active = (state.active + (e.key === "ArrowDown" ? 1 : -1) + n) % n;
    [...$("sugestoes").children].forEach((li, i) => li.setAttribute("aria-selected", String(i === state.active)));
    $("q").setAttribute("aria-activedescendant", "sug-" + state.active);
  } else if (e.key === "Enter") {
    e.preventDefault();
    pick(state.active >= 0 ? state.active : 0);
  } else if (e.key === "Escape") hideSuggestions();
});
$("q").addEventListener("blur", () => setTimeout(hideSuggestions, 100));

function pick(i) {
  const g = state.suggestions[i];
  hideSuggestions();
  if (!g) return;
  if (!g.available) { $("msg-busca").textContent = `Ainda não há dados suficientes sobre ${g.title}.`; return; }
  if (state.selected.some((s) => s.app_id === g.app_id)) {
    $("msg-busca").textContent = `${g.title} já está na lista.`; return;
  }
  if (state.selected.length >= MAX) {
    $("msg-busca").textContent = `Você pode escolher no máximo ${MAX} jogos. Remova um para trocar.`; return;
  }
  state.selected.push(g);
  $("q").value = "";
  renderSelected();
}

function renderSelected() {
  const ul = $("selecionados");
  ul.replaceChildren(...state.selected.map((g) => el("li", {}, g.title,
    el("button", { type: "button", "aria-label": "Remover " + g.title,
      onclick: () => { state.selected = state.selected.filter((s) => s.app_id !== g.app_id); renderSelected(); } },
    "×"))));
  $("recomendar").disabled = state.selected.length === 0;
}

// ------------------------------------------------------------ recomendações
$("recomendar").addEventListener("click", recommend);
for (const id of ["pmin", "pmax", "outro-genero"]) {
  $(id).addEventListener("change", () => { if (state.lastQuery) recommend(); });
}
$("limpar").addEventListener("click", () => {
  $("pmin").value = ""; $("pmax").value = ""; $("outro-genero").checked = false;
  if (state.lastQuery) recommend();
});

function filters() {
  const num = (v) => (v === "" ? null : Number(v));
  return { price_min: num($("pmin").value), price_max: num($("pmax").value),
           different_genre: $("outro-genero").checked };
}

async function recommend() {
  if (!state.selected.length) return;
  const games = state.selected.map((g) => g.app_id);
  state.lastQuery = games;
  const status = $("status");
  $("resultados").replaceChildren();
  const slow = setTimeout(() => status.append(el("p", {}, "O servidor gratuito pode estar acordando; isso leva até 1 minuto.")), 4000);
  status.replaceChildren(el("div", { class: "carregando" }, el("span", { class: "spin", "aria-hidden": "true" }), "Buscando recomendações…"));
  try {
    const r = await api("/recommend", { method: "POST", body: JSON.stringify({ games, ...filters() }) });
    state.modelVersion = r.model_version;
    status.replaceChildren();
    if (r.warning) status.append(el("p", { class: "info" }, r.warning));
    renderResults(r.items, games);
  } catch (e) {
    status.replaceChildren(el("div", { class: "erro" }, el("p", {}, friendly(e)),
      el("button", { type: "button", class: "sec", onclick: recommend }, "Tentar novamente")));
  } finally { clearTimeout(slow); }
}

function renderResults(items, games) {
  const ol = $("resultados");
  ol.replaceChildren(...items.map((it, i) => {
    const voteId = crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2) + Date.now();
    const ok = el("span", { class: "ok", "aria-live": "polite" });
    const mk = (useful, label) => el("button", { type: "button", "aria-pressed": "false",
      onclick: async (e) => {
        try {
          await api("/feedback", { method: "POST", body: JSON.stringify({ vote_id: voteId, app_id: it.app_id,
            query_games: games, useful }) }, 30000);
          e.target.parentNode.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === e.target)));
          ok.textContent = "Voto registrado. Obrigado!";
        } catch (err) { ok.textContent = "Não foi possível registrar o voto."; }
      } }, label);
    return el("li", { class: "card" },
      el("h3", {}, `${i + 1}. ${it.title} `, el("span", { class: "conf " + it.confidence }, "confiança " + it.confidence)),
      el("div", { class: "meta" }, [money(it.price), it.genres.join(", ") || "sem gênero informado"].join(" · ")),
      it.confidence === "baixa" ? el("p", { class: "aviso-baixa" }, "Pouca evidência: trate esta sugestão com cautela.") : "",
      el("p", { class: "exp" }, it.explanation),
      el("div", { class: "votos" }, "Esta sugestão foi útil? ", mk(true, "👍 Útil"), mk(false, "👎 Não útil"), ok));
  }));
  if (!items.length) {
    ol.append(el("li", { class: "info" }, "Nenhuma recomendação atende aos filtros. Tente ampliar a faixa de preço ou desligar o filtro de gênero."));
  }
}

function friendly(e) {
  if (e.name === "AbortError") return "A API demorou demais para responder. Tente novamente em instantes.";
  if (e.status) return e.message;
  return "A API está indisponível no momento. Tente novamente em instantes.";
}

// ------------------------------------------------------------ seção pública do modelo
const NOMES = { "precision@10": "Precision@10", "recall@10": "Recall@10", "ndcg@10": "nDCG@10",
                coverage: "Cobertura", novelty: "Novidade" };
async function loadModel() {
  const box = $("modelo");
  try {
    const m = await api("/model");
    const pct = (x) => (100 * x).toFixed(0) + "%";
    const comp = Object.entries(m.data.composition).map(([k, v]) => `${k}: ${pct(v)}`).join(", ");
    const rows = Object.entries(m.metrics.test).map(([name, v]) => el("tr", {},
      el("td", {}, name + (name === m.selected_model ? " (em uso)" : "")),
      ...Object.keys(NOMES).map((k) => el("td", {}, v[k].toFixed(k === "novelty" ? 2 : 3)))));
    box.replaceChildren(
      el("p", {}, el("b", {}, "Versão: "), m.version, " · treinada em ", new Date(m.created_at).toLocaleDateString("pt-BR"),
        " · modelo em uso: ", m.selected_model),
      el("p", {}, `Base: ${m.data.users.toLocaleString("pt-BR")} usuários anonimizados, ${m.data.games_catalog.toLocaleString("pt-BR")} jogos, `
        + `${m.data.interactions.toLocaleString("pt-BR")} interações (${comp}). “Jogou” = mais de ${m.min_hours} h. `
        + `Confiança alta a partir de ${m.confidence_thresholds["alta"]} jogadores em comum; média a partir de ${m.confidence_thresholds["média"]}.`),
      el("div", { class: "tabela" }, el("table", {},
        el("caption", { class: "sr" }, "Métricas no conjunto de teste"),
        el("thead", {}, el("tr", {}, el("th", {}, "Modelo (teste)"), ...Object.values(NOMES).map((n) => el("th", {}, n)))),
        el("tbody", {}, ...rows))),
      el("p", {}, el("b", {}, "Gate de qualidade: "), m.gate.approved ? "aprovado. " : "reprovado. ", m.gate.reasons.join(" ")),
      el("p", {}, el("b", {}, "Limitações:")),
      el("ul", {}, ...m.limitations.map((l) => el("li", {}, l))));
  } catch (e) {
    box.replaceChildren(el("p", { class: "erro" }, "Não foi possível carregar os dados do modelo. " + friendly(e)));
  }
}
loadModel();
