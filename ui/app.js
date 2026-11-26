"use strict";
// The server decides every right. Hiding a button here is convenience, not protection.
let token = "";
const main = document.getElementById("main"), statusBox = document.getElementById("status");
function el(tag, props, ...kids) {
  const e = Object.assign(document.createElement(tag), props || {});
  for (const k of kids) e.append(k);          // append() never parses HTML
  return e;
}
async function api(path, body) {
  statusBox.textContent = "Đang tải…";
  const r = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: Object.assign({Authorization: "Bearer " + token}, body ? {"Content-Type": "application/json"} : {}),
    body: body ? JSON.stringify(body) : undefined
  }).catch(() => null);
  const d = r ? await r.json().catch(() => ({})) : {};
  statusBox.textContent = r && r.ok ? "Xong." : "Bị từ chối: " + (d.code || "không kết nối");
  return r && r.ok ? d : null;
}
function table(cols, rows, caption) {
  const t = el("table", {}, el("caption", {textContent: caption + " (" + rows.length + " dòng)"}));
  t.append(el("thead", {}, el("tr", {}, ...cols.map(c => el("th", {scope: "col", textContent: c})))));
  t.append(el("tbody", {}, ...rows.slice(0, 200).map(r => el("tr", {}, ...r.map(v =>
    el("td", {textContent: v === null ? "—" : String(v), className: v === "fail" ? "bad" : ""}))))));
  return el("div", {className: "wrap", tabIndex: 0}, t);
}
function show(title, ...kids) {
  main.replaceChildren(el("h2", {textContent: title}), ...kids);
  main.focus();
}
function field(label, input) {
  input.id = "f" + Math.random().toString(36).slice(2);
  return el("p", {}, el("label", {htmlFor: input.id, textContent: label + " "}), input);
}
const pages = {
  ask: ["Hỏi đáp", () => {
    const q = el("textarea", {required: true, maxLength: 500}), out = el("div", {});
    const f = el("form", {}, field("Câu hỏi", q), el("button", {textContent: "Hỏi"}), out);
    f.onsubmit = async e => {
      e.preventDefault(); out.replaceChildren();
      const d = await api("/v1/ask", {question: q.value});
      if (!d) return;
      out.append(el("p", {textContent: {answer: "Trả lời", clarify: "Cần hỏi lại", refuse: "Từ chối"}[d.kind]}),
        el("pre", {textContent: d.text}));
      if (d.sql) out.append(el("details", {}, el("summary", {textContent: "SQL và phiên bản dữ liệu"}),
        el("pre", {textContent: d.sql}), el("pre", {textContent: JSON.stringify(d.snapshot)})));
    };
    show("Hỏi đáp", f);
  }],
  sql: ["SQL", () => {
    const q = el("textarea", {required: true}), out = el("div", {});
    const f = el("form", {}, field("Câu SELECT", q), el("button", {textContent: "Chạy"}), out);
    f.onsubmit = async e => {
      e.preventDefault(); out.replaceChildren();
      const d = await api("/v1/query", {sql: q.value});
      if (d) out.append(table(d.columns, d.rows, d.query_id));
    };
    show("SQL", f);
  }],
  profile: ["Hồ sơ 360", () => {
    const q = el("input", {required: true}), out = el("div", {});
    const f = el("form", {}, field("Mã sinh viên", q), el("button", {textContent: "Xem"}), out);
    f.onsubmit = async e => {
      e.preventDefault(); out.replaceChildren();
      const d = await api("/v1/student/" + encodeURIComponent(q.value));
      if (d) out.append(table(Object.keys(d.profile), [Object.values(d.profile)], d.query_id));
    };
    show("Hồ sơ 360", f);
  }],
  catalog: ["Danh mục", async () => {
    const d = await api("/v1/catalog");
    if (d) show("Danh mục", table(["Bảng", "Phiên bản", "Dòng", "Byte", "Cập nhật", "Cột"], d.tables.map(t =>
      [t.table, t.version, t.rows, t.bytes, new Date(t.updated_ms).toLocaleString("vi"), t.columns.join(", ")]), "Bảng"));
  }],
  quality: ["Chất lượng", async () => {
    const d = await api("/v1/quality");
    if (!d) return;
    const cols = ["at", "partition", "rule", "severity", "status", "score"];
    show("Chất lượng", table(cols, d.results.map(r => cols.map(c => r[c])).sort((a, b) =>
      (b[4] === "fail") - (a[4] === "fail")), "Lỗi xếp trước"));
  }],
  lineage: ["Lineage", () => {
    const q = el("input", {required: true, value: "gold.student_360.seconds"}), out = el("div", {});
    const dir = el("select", {}, el("option", {value: "up", textContent: "từ đâu tới"}), el("option", {value: "down", textContent: "đi tới đâu"}));
    const f = el("form", {}, field("Cột", q), field("Hướng", dir), el("button", {textContent: "Xem"}), out);
    f.onsubmit = async e => {
      e.preventDefault(); out.replaceChildren();
      const d = await api("/v1/lineage/" + encodeURIComponent(q.value) + "?direction=" + dir.value);
      if (d) out.append(table(["Từ", "Tới"], d.edges, "Cạnh"));
    };
    show("Lineage", f);
  }],
  audit: ["Audit", async () => {
    const d = await api("/v1/audit");
    if (!d) return;
    const cols = ["seq", "at", "actor", "decision", "reason", "tables", "rows_out"];
    show("Audit", el("p", {textContent: "Chuỗi băm: " + (d.chain_ok ? "nguyên vẹn" : "BỊ SỬA"), className: d.chain_ok ? "" : "bad"}),
      table(cols, d.events.map(r => cols.map(c => r[c])), "Sự kiện"));
  }]
};
document.getElementById("login").onsubmit = async e => {
  e.preventDefault();
  token = document.getElementById("token").value;
  const me = await api("/v1/me");
  if (!me) return;
  document.getElementById("token").value = "";
  document.getElementById("who").textContent = me.name + " — " + me.role;
  const nav = document.getElementById("nav");
  nav.hidden = false; nav.replaceChildren();
  for (const [id, [label, open]] of Object.entries(pages)) if (me.actions.includes(id)) {
    const b = el("button", {type: "button", textContent: label});
    b.onclick = () => { nav.querySelectorAll("button").forEach(x => x.removeAttribute("aria-current")); b.setAttribute("aria-current", "page"); open(); };
    nav.append(b);
  }
  show("Sẵn sàng", el("p", {textContent: "Chọn chức năng ở trên."}));
};
