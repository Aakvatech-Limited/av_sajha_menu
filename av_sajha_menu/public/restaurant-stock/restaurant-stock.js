(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); }, $$ = function (s, r) { return [].slice.call((r || document).querySelectorAll(s)); };
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return "&#" + c.charCodeAt(0) + ";"; }); };
  var num = function (n) { return Number(n || 0).toLocaleString(undefined, { maximumFractionDigits: 2 }); };
  var opts = function (list, sel, blank) { return (blank != null ? '<option value="">' + esc(blank) + "</option>" : "") + list.map(function (x) { return "<option" + (x === sel ? " selected" : "") + ">" + esc(x) + "</option>"; }).join(""); };
  var plain = function (h) { return new DOMParser().parseFromString(String(h).replace(/<br\s*\/?>/g, "\n"), "text/html").body.textContent; };
  function fail(j, st) {
    try { var m = JSON.parse(j._server_messages).map(function (x) { return plain(JSON.parse(x).message); }); if (m.length) return m.join("\n"); } catch (e) { /* no messages */ }
    return st === 403 ? "You don't have permission to do this." : "The server could not complete this (" + st + ").";
  }
  function http(url, o) {
    return fetch(url, Object.assign({ credentials: "same-origin" }, o)).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(fail(j, r.status)); return j.message; });
    }, function () { throw new Error("No connection. Check Latest entries before you try again, so nothing is recorded twice."); });
  }
  var get = function (q) { return http("/api/method/av_sajha_menu.restaurant_stock.lookup?" + new URLSearchParams(q)); };
  var post = function (p) { return http("/api/method/av_sajha_menu.restaurant_stock.save_stock", { method: "POST", headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "" }, body: JSON.stringify({ payload: JSON.stringify(p) }) }); };
  function say(t, cls) { $("#msg").innerHTML = t ? '<div class="msg ' + (cls || "ok") + '">' + esc(t) + "</div>" : ""; }
  var field = function (label, html, hint) { return '<label class="f">' + label + html + (hint ? "<small>" + hint + "</small>" : "") + "</label>"; };

  var KINDS = [["bought", "I bought stock"], ["found", "I found stock"], ["lost", "I lost or wasted stock"], ["counted", "I counted my stock"]];
  var REASONS = { found: ["Counting error", "Returned from kitchen", "Not recorded before", "Other"], lost: ["Spoiled", "Broken", "Staff meal", "Wasted in kitchen", "Theft", "Counting error", "Other"] };
  var Q = new URLSearchParams(location.search), kind = REASONS[Q.get("do")] || Q.get("do") === "counted" ? Q.get("do") : "bought", C, O, known = {};

  function draw() {
    $("#tabs").innerHTML = KINDS.map(function (k) { return '<button type="button" data-k="' + k[0] + '" class="' + (k[0] === kind ? "on" : "") + '">' + k[1] + "</button>"; }).join("");
    if (kind === "counted") return count();
    var buy = kind === "bought", modes = C.modes.filter(function (m) { return m.company === O.company; }).map(function (m) { return m.name; });
    $("#body").innerHTML = "<div class='grid'>" + (buy ?
      field("Bought from", "<input id='sup' list='sups' placeholder='Supplier name'>", "A new name is added as a supplier") + field("Supplier invoice number", "<input id='bill'>") +
      field("Paid", "<select id='mode'>" + opts(modes, "", "Not paid yet") + "</select>") + field("Group for new items", "<select id='grp'>" + opts(C.groups, C.groups.filter(function (g) { return /^raw/i.test(g); })[0], "Choose") + "</select>") :
      field("Reason", "<select id='why'>" + opts(REASONS[kind], "", "Choose") + "</select>") + field("Note", "<input id='note'>")) + "</div>" +
      "<div class='wrap' style='margin-top:14px'><table><thead><tr><th style='min-width:180px'>Item</th><th style='min-width:90px'>Quantity</th><th style='min-width:100px'>Unit</th>" + (kind === "lost" ? "" : "<th style='min-width:110px'>" + (buy ? "Cost per unit" : "Cost (only if asked)") + "</th>") + "<th class='n'>" + (buy ? "Total" : "In stock") + "</th><th></th></tr></thead><tbody id='rows'></tbody></table></div>" +
      "<datalist id='sups'>" + C.suppliers.map(function (s) { return '<option value="' + esc(s) + '">'; }).join("") + "</datalist><datalist id='items'></datalist>" +
      "<div class='bar'><button type='button' class='btn' id='add'>+ Add item</button><strong class='r' id='tot'></strong><button type='button' class='btn p' id='save'>Save</button></div>";
    $("#add").onclick = line; line();
    $("#save").onclick = function () {
      var p = { rows: $$("#rows tr").map(function (t) { return { item: $(".i", t).value, qty: $(".q", t).value, uom: $(".u", t).value, rate: $(".c", t) ? $(".c", t).value : "" }; }) };
      if (buy) Object.assign(p, { supplier: $("#sup").value, bill_no: $("#bill").value, mode: $("#mode").value, raw_group: $("#grp").value }); else Object.assign(p, { reason: $("#why").value, note: $("#note").value });
      save(p, this);
    };
  }
  function line() {
    var t = document.createElement("tr"), buy = kind === "bought";
    t.innerHTML = "<td><input class='i' list='items' aria-label='Item' autocomplete='off'><small></small></td><td><input class='q' type='number' min='0' step='any' aria-label='Quantity'></td><td><select class='u' aria-label='Unit'></select></td>" + (kind === "lost" ? "" : "<td><input class='c' type='number' min='0' step='any' aria-label='Cost'></td>") + "<td class='n s'></td><td><button type='button' class='x' aria-label='Remove item'>&times;</button></td>";
    $("#rows").appendChild(t);
    var sum = function () {
      if (!buy) return; var all = 0;
      $$("#rows tr").forEach(function (r) { var v = $(".q", r).value * $(".c", r).value; all += v; $(".s", r).textContent = v ? num(v) : ""; });
      $("#tot").textContent = all ? "Total " + num(all) : "";
    };
    var pick = function () {
      var v = $(".i", t).value.trim(), i = known[v.toLowerCase()], hint = $("small", t);
      if (i) { var us = i.uoms.map(function (u) { return u.uom; }); if (us.indexOf(i.uom) < 0) us.unshift(i.uom); $(".u", t).innerHTML = opts(us, i.uom); hint.textContent = ""; if (!buy) $(".s", t).textContent = num(i.qty) + " " + i.uom; }
      else { $(".u", t).innerHTML = v && buy ? opts(C.uoms, "Kg") : ""; hint.textContent = v ? (buy ? "New item, will be added" : "Not found") : ""; if (!buy) $(".s", t).textContent = ""; }
    };
    var timer;
    $(".i", t).oninput = function () {
      var v = this.value.trim(); clearTimeout(timer); if (known[v.toLowerCase()]) return pick();
      timer = setTimeout(function () { get({ what: "search", outlet: O.name, txt: v }).then(function (l) { learn(l); $("#items").innerHTML = l.map(function (i) { return '<option value="' + esc(i.code) + '">' + esc(num(i.qty) + " " + i.uom) + "</option>"; }).join(""); pick(); }).catch(function (e) { say(e.message, "bad"); }); }, 250);
    };
    $(".i", t).onchange = pick; $(".q", t).oninput = sum; if ($(".c", t)) $(".c", t).oninput = sum;
    $(".x", t).onclick = function () { t.remove(); sum(); };
  }
  function learn(l) { l.forEach(function (i) { known[i.code.toLowerCase()] = i; }); }

  function count() {
    var open = Q.get("opening") === "1";
    $("#body").innerHTML = "<p>Fill in only what you counted. Blank items are left as they are; type 0 if there is none.</p><div class='grid'>" + field("Show", "<select id='grp'>" + opts(C.groups, "", "Items already in the store room") + "</select>") + "<label class='ck'><input type='checkbox' id='open'" + (open ? " checked" : "") + "> This is my opening stock</label></div>" +
      "<div class='wrap' style='margin-top:14px'><table><thead><tr><th>Item</th><th class='n'>System says</th><th style='min-width:110px'>You counted</th><th style='min-width:110px'>Cost per unit</th><th class='n'>Difference</th><th class='n'>Value</th></tr></thead><tbody id='rows'></tbody></table></div><div class='bar'><strong class='r' id='tot'></strong><button type='button' class='btn p' id='save'>Save count</button></div>";
    var list = [];
    var fill = function () {
      $("#rows").innerHTML = "<tr><td colspan='6'>Loading…</td></tr>";
      get({ what: "count", outlet: O.name, group: $("#grp").value }).then(function (l) {
        list = l;
        $("#rows").innerHTML = l.map(function (i, n) { return "<tr data-n='" + n + "'><td>" + esc(i.item_name) + "<small>" + esc(i.uom) + "</small></td><td class='n'>" + num(i.qty) + "</td><td><input class='q' type='number' min='0' step='any' aria-label='Counted " + esc(i.item_name) + "'></td><td><input class='c' type='number' min='0' step='any' value='" + (i.cost ? Math.round(i.cost * 100) / 100 : "") + "' aria-label='Cost of " + esc(i.item_name) + "'></td><td class='n d'></td><td class='n v'></td></tr>"; }).join("") || "<tr><td colspan='6'>Nothing here yet. Choose an item group above to list its items.</td></tr>";
      }).catch(function (e) { say(e.message, "bad"); });
    };
    $("#grp").onchange = fill; fill();
    $("#rows").oninput = function (e) {
      if (e.target.classList.contains("c")) e.target.dataset.t = 1;
      var all = 0, n = 0;
      $$("#rows tr[data-n]").forEach(function (t) {
        var i = list[t.dataset.n], q = $(".q", t).value; if (q === "") { $(".d", t).textContent = $(".v", t).textContent = ""; return; }
        var d = q - i.qty, v = d * ($(".c", t).value || 0); n++; all += v; $(".d", t).textContent = (d > 0 ? "+" : "") + num(d) + " " + i.uom; $(".v", t).textContent = num(v);
      });
      $("#tot").textContent = n ? n + " counted, value change " + num(all) : "";
    };
    $("#save").onclick = function () {
      var rows = $$("#rows tr[data-n]").filter(function (t) { return $(".q", t).value !== ""; }).map(function (t) { var c = $(".c", t); return { item: list[t.dataset.n].code, qty: $(".q", t).value, rate: c.dataset.t ? c.value : "" }; });
      save({ rows: rows, opening: $("#open").checked }, this);
    };
  }

  function save(p, btn) {
    p.action = kind; p.outlet = O.name; btn.disabled = true; say("");
    post(p).then(function (m) {
      known = {}; if (kind === "counted") { Q.delete("opening"); }
      draw(); say(m.draft ? "Saved as a draft. A manager needs to submit " + m.name + " before stock changes." : "Saved " + m.name + "."); recent();
    }).catch(function (e) { btn.disabled = false; say(e.message, "bad"); });
  }
  function recent() {
    get({ what: "recent", outlet: O.name }).then(function (l) {
      $("#recent").innerHTML = l.length ? "<table><thead><tr><th>What</th><th>Entry</th><th>Status</th><th class='n'>Value</th></tr></thead><tbody>" + l.map(function (r) { return "<tr><td>" + esc(r.kind) + "</td><td><a href='/app/" + r.doctype.toLowerCase().replace(/ /g, "-") + "/" + encodeURIComponent(r.name) + "'>" + esc(r.name) + "</a></td><td><span class='tag " + (r.docstatus ? "ok'>Done" : "warn'>Waiting") + "</span></td><td class='n'>" + num(r.value) + "</td></tr>"; }).join("") + "</tbody></table>" : "Nothing recorded from this page yet.";
    }).catch(function () { $("#recent").textContent = "Could not load."; });
  }
  function boot() {
    if (!$("#avs") || $("#avs").dataset.on) return; $("#avs").dataset.on = 1;
    if (!/(?:^|; )user_id=(?!Guest)[^;]+/.test(document.cookie)) { $("#body").innerHTML = "<a class='btn p' href='/login?redirect-to=/restaurant-stock'>Log in to continue</a>"; return; }
    get({ what: "init" }).then(function (m) {
      C = m; if (!C.outlets.length) { $("#body").innerHTML = "No restaurant has a store room yet. <a href='/restaurant-setup'>Set one up first</a>."; return; }
      O = C.outlets.filter(function (o) { return o.name === Q.get("outlet"); })[0] || C.outlets[0];
      $("#outlet").innerHTML = opts(C.outlets.map(function (o) { return o.name; }), O.name);
      $("#outlet").onchange = function () { var v = this.value; O = C.outlets.filter(function (o) { return o.name === v; })[0]; known = {}; say(""); draw(); recent(); };
      $("#tabs").onclick = function (e) { var b = e.target.closest("button"); if (b) { kind = b.dataset.k; say(""); draw(); } };
      draw(); recent();
    }).catch(function (e) { $("#body").textContent = e.message; });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
