(() => {
  const form = document.getElementById("compare-form");
  const runBtn = document.getElementById("run-btn");
  const progress = document.getElementById("progress");
  const errorEl = document.getElementById("error");
  const results = document.getElementById("results");
  const statsEl = document.getElementById("stats");
  const warningsEl = document.getElementById("warnings");
  const leftDoc = document.getElementById("left-doc");
  const rightDoc = document.getElementById("right-doc");
  const unifiedDoc = document.getElementById("unified-doc");
  const hunkList = document.getElementById("hunk-list");
  const diffPos = document.getElementById("diff-pos");
  const viewSide = document.getElementById("view-side");
  const viewUnified = document.getElementById("view-unified");

  let state = {
    sessionId: null,
    hunks: [],
    unified: [],
    filter: "all",
    view: "side",
    index: 0,
  };

  function setError(msg) {
    if (!msg) {
      errorEl.hidden = true;
      errorEl.textContent = "";
      return;
    }
    errorEl.hidden = false;
    errorEl.textContent = msg;
  }

  function wireDrops() {
    document.querySelectorAll(".drop").forEach((drop) => {
      const input = drop.querySelector("input");
      const label = drop.querySelector("[data-label]");
      const sync = () => {
        if (input.files && input.files[0]) {
          label.textContent = input.files[0].name;
          drop.classList.add("has-file");
        } else {
          label.textContent = "Drop a file or browse";
          drop.classList.remove("has-file");
        }
      };
      input.addEventListener("change", sync);
      ["dragenter", "dragover"].forEach((ev) => {
        drop.addEventListener(ev, (e) => {
          e.preventDefault();
          drop.classList.add("dragover");
        });
      });
      ["dragleave", "drop"].forEach((ev) => {
        drop.addEventListener(ev, (e) => {
          e.preventDefault();
          drop.classList.remove("dragover");
        });
      });
      drop.addEventListener("drop", (e) => {
        const file = e.dataTransfer.files && e.dataTransfer.files[0];
        if (file) {
          const dt = new DataTransfer();
          dt.items.add(file);
          input.files = dt.files;
          sync();
        }
      });
    });
  }

  function filteredHunks() {
    if (state.filter === "substantive") {
      return state.hunks.filter((h) => h.classification === "substantive");
    }
    if (state.filter === "ocr") {
      return state.hunks.filter((h) =>
        ["ocr_likely", "punctuation", "whitespace"].includes(h.classification)
      );
    }
    return state.hunks.slice();
  }

  function renderStats(stats) {
    const items = [
      ["Total", stats.total, ""],
      ["Substantive", stats.substantive, "substantive"],
      ["OCR-likely", stats.ocr_likely, "ocr"],
      ["Punctuation", stats.punctuation, ""],
      ["Whitespace", stats.whitespace, ""],
      ["Similarity", `${(stats.similarity * 100).toFixed(1)}%`, ""],
    ];
    statsEl.innerHTML = items
      .map(
        ([label, value, cls]) =>
          `<span class="stat ${cls}">${label}: <strong>${value}</strong></span>`
      )
      .join("");
  }

  function renderWarnings(left, right) {
    const notes = [];
    (left.warnings || []).forEach((w) => notes.push(`${left.filename}: ${w}`));
    (right.warnings || []).forEach((w) => notes.push(`${right.filename}: ${w}`));
    warningsEl.innerHTML = notes.map((n) => `<p>${escapeHtml(n)}</p>`).join("");
  }

  function escapeHtml(s) {
    return String(s)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function markSpan(text, kind, classification, id) {
    const cls = [`tok-${kind}`, classification ? `tok-${classification}` : "", "diff-tok"]
      .filter(Boolean)
      .join(" ");
    return `<span class="${cls}" data-id="${escapeHtml(id || "")}">${escapeHtml(text)}</span>`;
  }

  function renderSideBySide(unified) {
    let leftHtml = "";
    let rightHtml = "";
    for (const part of unified) {
      if (part.kind === "equal") {
        leftHtml += escapeHtml(part.text);
        rightHtml += escapeHtml(part.text);
      } else if (part.kind === "insert") {
        rightHtml += markSpan(part.right, "insert", part.classification, part.id);
      } else if (part.kind === "delete") {
        leftHtml += markSpan(part.left, "delete", part.classification, part.id);
      } else if (part.kind === "replace") {
        leftHtml += markSpan(part.left, "replace", part.classification, part.id);
        rightHtml += markSpan(part.right, "replace", part.classification, part.id);
      }
    }
    leftDoc.innerHTML = leftHtml || '<span class="muted">(empty)</span>';
    rightDoc.innerHTML = rightHtml || '<span class="muted">(empty)</span>';
  }

  function renderUnified(unified) {
    let html = "";
    for (const part of unified) {
      if (part.kind === "equal") {
        html += escapeHtml(part.text);
      } else if (part.kind === "insert") {
        html += markSpan(part.right || "", "insert", part.classification, part.id);
      } else if (part.kind === "delete") {
        html += markSpan(part.left || "", "delete", part.classification, part.id);
      } else {
        html += markSpan(part.left || "", "delete", part.classification, part.id);
        html += markSpan(part.right || "", "insert", part.classification, part.id);
      }
    }
    unifiedDoc.innerHTML = html || '<span class="muted">(no content)</span>';
  }

  function renderHunkList() {
    const hunks = filteredHunks();
    hunkList.innerHTML = hunks
      .map((h, i) => {
        const sample =
          h.kind === "insert"
            ? `+ ${h.right}`
            : h.kind === "delete"
              ? `− ${h.left}`
              : `${h.left} → ${h.right}`;
        return `<li data-id="${escapeHtml(h.id)}" data-index="${i}">
          <span class="badge ${escapeHtml(h.classification)}">${escapeHtml(h.classification)}</span>
          <div>
            <code>${escapeHtml(sample)}</code>
            <div class="hunk-meta">${escapeHtml(h.kind)} · ${(h.reasons || []).join(", ") || "—"}
              ${h.left_anchor ? " · " + escapeHtml(h.left_anchor.label) : ""}
            </div>
          </div>
        </li>`;
      })
      .join("");

    hunkList.querySelectorAll("li").forEach((li) => {
      li.addEventListener("click", () => {
        const idx = Number(li.dataset.index);
        jumpTo(idx);
      });
    });
    updatePos();
  }

  function updatePos() {
    const hunks = filteredHunks();
    diffPos.textContent = hunks.length
      ? `${Math.min(state.index + 1, hunks.length)} / ${hunks.length}`
      : "0 / 0";
  }

  function jumpTo(index) {
    const hunks = filteredHunks();
    if (!hunks.length) return;
    state.index = ((index % hunks.length) + hunks.length) % hunks.length;
    const hunk = hunks[state.index];
    document.querySelectorAll(".hunk-list li").forEach((li, i) => {
      li.classList.toggle("active", i === state.index);
    });
    document.querySelectorAll(".diff-tok").forEach((el) => {
      el.classList.toggle("tok-active", el.dataset.id === hunk.id);
    });
    const active = document.querySelector(`.diff-tok.tok-active`);
    if (active) {
      active.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    const listItem = hunkList.querySelector(`li[data-id="${CSS.escape(hunk.id)}"]`);
    if (listItem) listItem.scrollIntoView({ behavior: "smooth", block: "nearest" });
    updatePos();
  }

  function applyFilterVisibility() {
    const allowed = new Set(filteredHunks().map((h) => h.id));
    document.querySelectorAll(".diff-tok").forEach((el) => {
      const id = el.dataset.id;
      if (!id) return;
      el.style.opacity = allowed.has(id) || state.filter === "all" ? "1" : "0.25";
    });
    renderHunkList();
    state.index = 0;
    if (filteredHunks().length) jumpTo(0);
    else updatePos();
  }

  function setView(view) {
    state.view = view;
    document.querySelectorAll("[data-view]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === view);
    });
    viewSide.hidden = view !== "side";
    viewUnified.hidden = view !== "unified";
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    setError("");
    const left = document.getElementById("file-left").files[0];
    const right = document.getElementById("file-right").files[0];
    if (!left || !right) {
      setError("Choose both documents.");
      return;
    }
    const body = new FormData();
    body.append("left", left);
    body.append("right", right);
    const textOnly = document.getElementById("text-only").checked;
    body.append("text_only", textOnly ? "true" : "false");

    progress.hidden = false;
    runBtn.disabled = true;
    results.hidden = true;
    try {
      const res = await fetch("/api/compare", { method: "POST", body });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || data.message || `Compare failed (${res.status})`);
      }
      state.sessionId = data.session_id;
      state.hunks = data.hunks || [];
      state.unified = data.unified || [];
      state.index = 0;

      document.getElementById("left-name").textContent = data.left.filename;
      document.getElementById("right-name").textContent = data.right.filename;
      renderStats(data.stats);
      renderWarnings(data.left, data.right);
      renderSideBySide(state.unified);
      renderUnified(state.unified);
      applyFilterVisibility();
      syncExportLinks();
      results.hidden = false;
      results.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      setError(err.message || String(err));
    } finally {
      progress.hidden = true;
      runBtn.disabled = false;
    }
  });

  document.querySelectorAll("[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.filter = btn.dataset.filter;
      document.querySelectorAll("[data-filter]").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      syncExportLinks();
      applyFilterVisibility();
    });
  });

  function syncExportLinks() {
    if (!state.sessionId) return;
    const q = `filter=${encodeURIComponent(state.filter)}`;
    document.getElementById("export-json").href =
      `/api/compare/${state.sessionId}/export.json?${q}`;
    document.getElementById("export-html").href =
      `/api/compare/${state.sessionId}/export.html?${q}`;
    document.getElementById("export-mistakes-pdf").href =
      `/api/compare/${state.sessionId}/export.mistakes.pdf?${q}`;
    // Annotated copies honor All / Substantive / OCR-likely filter (same query).
    document.getElementById("export-annotated-left").href =
      `/api/compare/${state.sessionId}/annotated/left?${q}`;
    document.getElementById("export-annotated-right").href =
      `/api/compare/${state.sessionId}/annotated/right?${q}`;
  }

  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => setView(btn.dataset.view));
  });

  document.getElementById("prev-diff").addEventListener("click", () => jumpTo(state.index - 1));
  document.getElementById("next-diff").addEventListener("click", () => jumpTo(state.index + 1));

  wireDrops();
})();
