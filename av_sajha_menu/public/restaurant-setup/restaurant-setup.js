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
    });
  }
  var token = function () { return (window.frappe && frappe.csrf_token) || ""; };
  var post = function (m, p) { return http("/api/method/av_sajha_menu.restaurant_setup." + m, { method: "POST", headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": token() }, body: JSON.stringify({ payload: JSON.stringify(p) }) }); };
  function upload(file) {
    var fd = new FormData(); fd.append("file", file); fd.append("is_private", 0);
    return http("/api/method/upload_file", { method: "POST", headers: { "X-Frappe-CSRF-Token": token() }, body: fd }).then(function (m) { return m.file_url; });
  }
  function say(t, cls) { $("#msg").innerHTML = t ? '<div class="msg ' + (cls || "ok") + '">' + esc(t) + "</div>" : ""; }
  function busy(btn, job) {
    btn.disabled = true; say("");
    return job().catch(function (e) { say(e.message, "bad"); }).then(function (r) { btn.disabled = false; return r; });
  }
  var dishes = function (n) { return n + (n === 1 ? " dish" : " dishes"); };
  var field = function (label, html, hint) { return '<label class="f">' + label + html + (hint ? "<small>" + hint + "</small>" : "") + "</label>"; };
  var inp = function (id, v, more) { return '<input id="' + id + '" value="' + esc(v) + '" ' + (more || "") + ">"; };

  var STEPS = ["Restaurant", "Menu", "Payments", "Team", "Opening stock"], step = 0, C, O, rows = [];

  function load(outlet, keep) {
    return http("/api/method/av_sajha_menu.restaurant_setup.get_context" + (outlet ? "?outlet=" + encodeURIComponent(outlet) : "")).then(function (m) {
      C = m; O = m.outlet || null;
      $("#outlet").innerHTML = '<option value="">+ New restaurant</option>' + opts(C.outlets.map(function (o) { return o.name; }), O && O.name);
      if (!keep) { step = 0; rows = []; }
      draw();
    });
  }
  function draw() {
    var ready = O && O.store, done = [ready, O && O.menu.length, O && O.pos, O && O.staff.length, false];
    $("#tabs").innerHTML = STEPS.map(function (s, i) { return '<button type="button" data-i="' + i + '" class="' + (i === step ? "on " : "") + (done[i] ? "done" : "") + '"' + (i && !ready ? " disabled" : "") + ">" + (i + 1) + ". " + s + "</button>"; }).join("");
    [restaurant, menu, payments, team, opening][step]();
  }
  function go(i) { step = i; draw(); }

  /* 1. restaurant */
  function restaurant() {
    var o = O || {}, co = o.company || (C.companies[0] || {}).name;
    var stores = function (c) { return C.warehouses.filter(function (w) { return w.company === c; }).map(function (w) { return w.name; }); };
    var guess = function (c) { return stores(c).filter(function (w) { return /^stores/i.test(w); })[0]; };
    $("#body").innerHTML = "<h2>Restaurant</h2><p>Where you serve, and where the stock is kept.</p><div class='grid'>" +
      field("Restaurant name", inp("name", o.name, O ? "disabled" : "")) +
      field("Company", '<select id="company"' + (O ? " disabled" : "") + ">" + opts(C.companies.map(function (c) { return c.name; }), co) + "</select>") +
      field("Store room", '<select id="store">' + opts(stores(co), o.store || guess(co), "Choose") + "</select>", "Purchases go in here and sales come out") +
      field("Price list", '<select id="pl">' + opts(C.price_lists, o.price_list || "Standard Selling") + "</select>") +
      field("Table prefix", inp("prefix", o.prefix, 'maxlength="6" placeholder="PC"'), "Keeps table codes unique, like PC-T1") +
      field("Stock approval limit", inp("limit", o.limit || "", 'type="number" min="0"'), "Larger stock entries wait for a manager. Blank means no limit") +
      field("Default menu photo", '<input type="file" id="img" accept="image/*">', o.image ? "A photo is already set" : "Used for dishes without a photo") + "</div>" +
      "<h3>Floors and tables</h3><table><thead><tr><th>Floor</th><th>Tables now</th><th>Tables to add</th><th></th></tr></thead><tbody id='floors'></tbody></table><button type='button' class='btn' id='addf'>+ Add floor</button>" +
      "<h3>Ticket printers</h3><div class='grid'>" + [["food_ip", "Kitchen"], ["bar_ip", "Bar"], ["counter_ip", "Counter"], ["estimate_ip", "Bill"]].map(function (f) { return field(f[1] + " printer IP", inp(f[0], o[f[0]], 'placeholder="192.168.1.50"')); }).join("") + "</div>" +
      "<div class='bar'><button type='button' class='btn p r' id='save'>Save and continue</button></div>";
    var add = function (f) {
      var tr = document.createElement("tr"); tr.dataset.old = f ? 1 : "";
      tr.innerHTML = "<td><input class='fn' aria-label='Floor name' value='" + esc(f ? f.name : "") + "'" + (f ? " disabled" : " placeholder='Ground floor'") + "></td><td>" + (f ? f.tables : "New") + "</td><td><input class='ft' aria-label='Tables to add' type='number' min='0' max='200' value='" + (f ? 0 : 10) + "'></td><td>" + (f ? "" : "<button type='button' class='x' aria-label='Remove floor'>&times;</button>") + "</td>";
      if (!f) $(".x", tr).onclick = function () { tr.remove(); };
      $("#floors").appendChild(tr);
    };
    (o.floors || []).forEach(add); if (!(o.floors || []).length) add();
    $("#addf").onclick = function () { add(); };
    $("#company").onchange = function () { $("#store").innerHTML = opts(stores(this.value), guess(this.value), "Choose"); };
    $("#name").oninput = function () { if (!$("#prefix").dataset.t) $("#prefix").value = this.value.split(/\s+/).map(function (w) { return w[0] || ""; }).join("").toUpperCase().slice(0, 4); };
    $("#prefix").oninput = function () { this.dataset.t = 1; };
    $("#save").onclick = function () {
      busy(this, function () {
        var file = $("#img").files[0];
        return (file ? upload(file) : Promise.resolve(null)).then(function (url) {
          var p = { outlet: O && O.name, name: $("#name").value, company: $("#company").value, store: $("#store").value, price_list: $("#pl").value, prefix: $("#prefix").value, limit: $("#limit").value, image: url,
            floors: $$("#floors tr").map(function (t) { return { name: $(".fn", t).value, tables: $(".ft", t).value, existing: !!t.dataset.old }; }) };
          ["food_ip", "bar_ip", "counter_ip", "estimate_ip"].forEach(function (f) { p[f] = $("#" + f).value; });
          return post("save_restaurant", p);
        }).then(function (m) { return load(m.outlet, true).then(function () { go(1); say(m.created.length ? "Created: " + m.created.join(", ") : "Restaurant saved."); }); });
      });
    };
  }

  /* 2. menu */
  function blank() { return { dish: "", section: "", type: "Food", price: "", cost: "", recipe: [] }; }
  function menu() {
    var taxes = C.taxes.filter(function (t) { return t.company === O.company; }), secs = C.sections.filter(function (s) { return s.company === O.company; });
    if (!rows.length) rows = [blank(), blank(), blank()];
    var old = $("#tax") ? { tax: $("#tax").value, inc: $("#inc").checked, grp: $("#grp").value, uom: $("#uom").value, pl: $("#mpl").value } : { inc: true, grp: "Food menu", uom: "Nos", pl: O.price_list };
    $("#body").innerHTML = "<h2>Menu</h2><p>Type your dishes, or copy rows from Excel (dish, section, price, cost) and paste into the first empty Dish box. " + O.menu.length + " on the menu now.</p><div class='grid'>" +
      field("Tax", '<select id="tax">' + '<option value="">No tax</option>' + taxes.map(function (t) { return '<option value="' + esc(t.name) + '"' + (t.name === old.tax ? " selected" : "") + ">" + esc(t.name) + " (" + num(t.rate) + "%)</option>"; }).join("") + "</select>", "For new dishes") +
      field("Price list", '<select id="mpl">' + opts(C.price_lists, old.pl) + "</select>") +
      field("Item group", '<select id="grp">' + opts(C.item_groups, old.grp, "Choose") + "</select>", "For new dishes") +
      field("Sold by", '<select id="uom">' + opts(C.uoms, old.uom) + "</select>") + "</div>" +
      "<div class='bar'><label class='ck'><input type='checkbox' id='inc'" + (old.inc ? " checked" : "") + "> Prices include tax</label></div>" +
      "<div class='wrap menu'><table><thead><tr><th>Dish</th><th>Section</th><th>Type</th><th>Price</th><th>Cost</th><th>Recipe</th><th>Photo</th><th></th></tr></thead><tbody id='rows'></tbody></table></div>" +
      "<datalist id='secs'>" + secs.map(function (s) { return '<option value="' + esc(s.name) + '">'; }).join("") + "</datalist><datalist id='subs'>" + C.subs.filter(function (s) { return s.company === O.company; }).map(function (s) { return '<option value="' + esc(s.name) + '">'; }).join("") + "</datalist><datalist id='ings'></datalist>" +
      "<div class='bar'><button type='button' class='btn' id='add'>+ Add dish</button><button type='button' class='btn' id='cur'>Edit current prices</button><button type='button' class='btn r' id='check'>Check</button><button type='button' class='btn p' id='save'>Save menu</button></div>";
    rows.forEach(paint);
    $("#add").onclick = function () { rows.push(blank()); paint(rows[rows.length - 1]); $$("#rows tr.main").pop().querySelector("input").focus(); };
    $("#cur").onclick = function () {
      var inc = $("#inc").checked, pl = $("#mpl").value;
      rows = O.menu.filter(function (m) { return m.price_list === pl; }).map(function (m) { return { dish: m.dish, section: m.section || "", type: "Food", price: Math.round((m.rate + (inc ? m.tax : 0)) * 100) / 100, cost: "", recipe: [], old: 1 }; });
      if (!rows.length) { say("Nothing on this price list yet.", "warn"); }
      menu();
    };
    $("#check").onclick = function () { busy(this, function () { return send(true).then(function (m) { say(m.errors ? "Fix " + dishes(m.errors) + " marked in red." : "All good. Nothing has been saved yet.", m.errors ? "bad" : "ok"); }); }); };
    $("#save").onclick = function () {
      busy(this, function () {
        return send(true).then(function (m) {
          if (m.errors) throw new Error("Fix " + dishes(m.errors) + " marked in red. Nothing was saved.");
          var warn = m.rows.filter(function (r) { return r.warnings.length; }).length;
          if (warn && $("#save").dataset.sure !== "1") { $("#save").dataset.sure = "1"; $("#save").textContent = "Save anyway"; say("Warnings on " + dishes(warn) + ". Read them, then choose Save anyway.", "warn"); return null; }
          return photos().then(function () { return send(false); }).then(function (r) { rows = []; return load(O.name, true).then(function () { say("Saved " + dishes(r.saved) + "."); }); });
        });
      });
    };
  }
  function photos() {
    return rows.reduce(function (p, r) { return p.then(function () { return r.file ? upload(r.file).then(function (u) { r.image = u; r.file = null; }) : null; }); }, Promise.resolve());
  }
  function send(preview) {
    var list = rows.filter(function (r) { return r.dish.trim(); });
    return post("save_menu", { outlet: O.name, preview: preview, price_list: $("#mpl").value, tax: $("#tax").value, inclusive: $("#inc").checked, item_group: $("#grp").value, uom: $("#uom").value,
      rows: list.map(function (r) { return { dish: r.dish, section: r.section, parent: r.parent, type: r.type, price: r.price, cost: r.cost, mode: r.mode, image: r.image, recipe: r.recipe.filter(function (i) { return i.item; }) }; }) }).then(function (m) {
      if (preview) list.forEach(function (r, i) { r.res = m.rows[i]; status(r); });
      return m;
    });
  }
  function status(r) {
    var a = r.res; if (!a) { r.st.innerHTML = ""; return; }
    var word = { "new": "New", update: "Update" + (a.old_price != null ? " (now " + num(a.old_price) + ")" : ""), share: "Shared", separate: "New, separate" }[a.action];
    r.st.innerHTML = "<span class='tag ok'>" + esc(word) + "</span>" + a.errors.map(function (e) { return "<span class='tag bad'>" + esc(e) + "</span>"; }).join("") + a.warnings.map(function (e) { return "<span class='tag warn'>" + esc(e) + "</span>"; }).join("") +
      (a.can_share ? " <button type='button' class='btn'>" + (r.mode === "separate" ? "Share the existing dish" : "Make a separate dish") + "</button>" : "");
    var b = $("button", r.st); if (b) b.onclick = function () { r.mode = r.mode === "separate" ? "" : "separate"; send(true).catch(function (e) { say(e.message, "bad"); }); };
  }
  function paint(r) {
    var tr = document.createElement("tr"), ex = document.createElement("tr"); tr.className = "main";
    tr.innerHTML = "<td><input data-k='dish' aria-label='Dish'></td><td><input data-k='section' list='secs' aria-label='Section' placeholder='Mains'></td><td><select data-k='type' aria-label='Type'><option>Food</option><option>Bar</option></select></td><td><input data-k='price' type='number' min='0' step='any' aria-label='Price'></td><td><input data-k='cost' type='number' min='0' step='any' aria-label='Cost'></td><td><button type='button' class='btn rec'></button></td><td><label class='btn' style='display:inline-block'><span class='ph'>" + (r.file || r.image ? "Added" : "Add") + "</span><input type='file' accept='image/*' hidden></label></td><td><button type='button' class='x' aria-label='Remove dish'>&times;</button></td>";
    ex.innerHTML = "<td colspan='8'><div class='st'></div><div class='par'></div><div class='sub' hidden></div></td>";
    $("#rows").appendChild(tr); $("#rows").appendChild(ex);
    r.st = $(".st", ex);
    var par = $(".par", ex), box = $(".sub", ex), rb = $(".rec", tr);
    var label = function () { var n = r.recipe.filter(function (i) { return i.item; }).length; rb.textContent = n ? "Edit (" + n + ")" : "Add"; };
    var parent = function () {
      var s = r.section.trim().toLowerCase(), known = !s || C.sections.some(function (x) { return x.company === O.company && x.name.toLowerCase() === s; });
      par.innerHTML = known ? "" : "<label class='f' style='max-width:320px'>New section. Part of which group?<input list='subs' value='" + esc(r.parent || "") + "' placeholder='" + esc(r.section) + "'></label>";
      if (!known) $("input", par).oninput = function () { r.parent = this.value; };
    };
    $$("[data-k]", tr).forEach(function (el) {
      el.value = r[el.dataset.k];
      el.oninput = function () { r[el.dataset.k] = el.value; r.res = null; r.st.innerHTML = ""; var s = $("#save"); s.dataset.sure = ""; s.textContent = "Save menu"; };
      if (el.dataset.k === "section") el.onchange = parent;
    });
    $("[data-k=dish]", tr).onpaste = function (e) {
      var t = (e.clipboardData || window.clipboardData).getData("text"); if (!/[\t\n]/.test(t.trim())) return;
      e.preventDefault();
      var clean = function (v) { return (v || "").replace(/[^\d.]/g, ""); };
      var add = t.trim().split(/\r?\n/).map(function (l) { return l.split("\t").map(function (c) { return c.trim(); }); }).filter(function (c) { return c[0] && !/^(dish|item|name)$/i.test(c[0]); }).map(function (c) { return Object.assign(blank(), { dish: c[0], section: c[1] || "", price: clean(c[2]), cost: clean(c[3]) }); });
      rows = rows.filter(function (x) { return x.dish.trim() && x !== r; }).concat(add); menu(); say("Pasted " + dishes(add.length) + ". Choose Check to review them.");
    };
    $("[type=file]", tr).onchange = function () { r.file = this.files[0]; $(".ph", tr).textContent = r.file ? "Added" : "Add"; };
    $(".x", tr).onclick = function () { rows.splice(rows.indexOf(r), 1); tr.remove(); ex.remove(); };
    rb.onclick = function () { box.hidden = !box.hidden; if (!box.hidden && !r.recipe.length) r.recipe.push({}); recipe(); };
    function recipe() {
      box.innerHTML = "<small>For one portion. Fill in cost only for a new ingredient.</small><table><thead><tr><th>Ingredient</th><th>Quantity</th><th>Unit</th><th>Cost per unit</th><th></th></tr></thead><tbody></tbody></table><button type='button' class='btn'>+ Add ingredient</button>";
      r.recipe.forEach(function (g) {
        var t = document.createElement("tr");
        t.innerHTML = "<td><input data-g='item' list='ings' aria-label='Ingredient'></td><td><input data-g='qty' type='number' min='0' step='any' aria-label='Quantity'></td><td><select data-g='uom' aria-label='Unit'>" + opts(C.uoms, g.uom, "Default") + "</select></td><td><input data-g='cost' type='number' min='0' step='any' aria-label='Cost per unit'></td><td><button type='button' class='x' aria-label='Remove ingredient'>&times;</button></td>";
        $$("[data-g]", t).forEach(function (el) { el.value = g[el.dataset.g] || ""; el.oninput = function () { g[el.dataset.g] = el.value; r.res = null; label(); if (el.dataset.g === "item") hunt(el.value); }; });
        $(".x", t).onclick = function () { r.recipe.splice(r.recipe.indexOf(g), 1); recipe(); label(); };
        $("tbody", box).appendChild(t);
      });
      $(".btn", box).onclick = function () { r.recipe.push({}); recipe(); };
    }
    label(); parent(); if (r.res) status(r);
  }
  var timer;
  function hunt(txt) {
    clearTimeout(timer);
    timer = setTimeout(function () { http("/api/method/av_sajha_menu.restaurant_stock.lookup?what=search&outlet=" + encodeURIComponent(O.name) + "&txt=" + encodeURIComponent(txt)).then(function (l) { $("#ings").innerHTML = l.map(function (i) { return '<option value="' + esc(i.code) + '">' + esc(i.uom) + "</option>"; }).join(""); }).catch(function () { /* suggestions only */ }); }, 250);
  }

  /* 3. payments */
  function payments() {
    var p = O.pos || {}, modes = C.modes.filter(function (m) { return m.company === O.company; }).map(function (m) { return m.name; });
    $("#body").innerHTML = "<h2>Payments</h2><p>How guests can pay. This makes one POS Profile for the restaurant" + (O.pos ? ": " + esc(p.name) : "") + ".</p><div class='checks'>" +
      (modes.map(function (m) { return "<label class='ck'><input type='checkbox' value='" + esc(m) + "'" + ((p.modes || ["Cash"]).indexOf(m) >= 0 ? " checked" : "") + "> " + esc(m) + "</label>"; }).join("") || "No payment method has an account for this company yet.") + "</div><h3>Details</h3><div class='grid'>" +
      field("Selected first", '<select id="def">' + opts(modes, (p["default"] || ["Cash"])[0]) + "</select>") + (C.needs_device ? field("Fiscal device", '<select id="dev">' + opts(C.devices, p.device || (C.devices.length === 1 ? C.devices[0] : ""), "Choose") + "</select>") : "") +
      field("Highest discount %", inp("disc", p.max_discount || 0, 'type="number" min="0" max="100"')) +
      (O.pos ? "" : field("Use existing profile", '<select id="use">' + opts(O.profiles, "", "No, create a new one") + "</select>", "Its payment methods will be replaced by the ones ticked above")) +
      "</div><div class='bar'><button type='button' class='btn p r' id='save'>Save and continue</button></div>";
    $("#save").onclick = function () {
      busy(this, function () {
        return post("save_pos", { outlet: O.name, modes: $$(".checks input:checked").map(function (i) { return i.value; }), "default": $("#def").value, device: $("#dev") && $("#dev").value, max_discount: $("#disc").value, use_profile: $("#use") && $("#use").value })
          .then(function (m) { return load(O.name, true).then(function () { go(3); say("Saved " + m.profile + "."); }); });
      });
    };
  }

  /* 4. team */
  function team() {
    $("#body").innerHTML = "<h2>Team</h2><p>Give each person a login. Waiters and cashiers get every table on their floors.</p>" +
      (O.staff.length ? "<table><thead><tr><th>Current staff</th><th>POS Profile</th><th class='n'>Tables</th></tr></thead><tbody>" + O.staff.map(function (s) { return "<tr><td>" + esc(s.full_name || s.name) + "<small>" + esc(s.name) + "</small></td><td>" + esc(s.pos_profile) + "</td><td class='n'>" + s.tables + "</td></tr>"; }).join("") + "</tbody></table>" : "") +
      "<h3>Add people</h3><div class='wrap'><table><thead><tr><th>First name</th><th>Last name</th><th>Email</th><th>Role</th><th>Floors</th><th></th></tr></thead><tbody id='ppl'></tbody></table></div><div class='bar'><button type='button' class='btn' id='add'>+ Add person</button></div>" +
      "<div class='bar'><label class='ck'><input type='checkbox' id='inv'> Email them an invitation to set a password</label><label class='ck'><input type='checkbox' id='sep'> Separate POS Profile for each person</label><button type='button' class='btn p r' id='save'>Save team</button></div>";
    var add = function () {
      var t = document.createElement("tr");
      t.innerHTML = "<td><input data-k='first_name' aria-label='First name'></td><td><input data-k='last_name' aria-label='Last name'></td><td><input data-k='email' type='email' aria-label='Email'></td><td><select data-k='role' aria-label='Role'><option>Waiter</option><option>Cashier</option><option>Manager</option></select></td><td>" + O.floors.map(function (f) { return "<label class='ck'><input type='checkbox' checked value='" + esc(f.name) + "'> " + esc(f.name) + "</label><br>"; }).join("") + "</td><td><button type='button' class='x' aria-label='Remove person'>&times;</button></td>";
      $(".x", t).onclick = function () { t.remove(); }; $("#ppl").appendChild(t);
    };
    add(); $("#add").onclick = add;
    $("#save").onclick = function () {
      busy(this, function () {
        return post("save_team", { outlet: O.name, invite: $("#inv").checked, separate: $("#sep").checked, people: $$("#ppl tr").map(function (t) { var p = { floors: $$("input:checked", t).map(function (i) { return i.value; }) }; $$("[data-k]", t).forEach(function (e) { p[e.dataset.k] = e.value; }); return p; }) })
          .then(function (m) { return load(O.name, true).then(function () { say(m.people.join("\n")); }); });
      });
    };
  }

  /* 5. opening stock */
  function opening() {
    $("#body").innerHTML = "<h2>Opening stock</h2><p>Optional. Count what is in " + esc(O.store) + " today so the first balances are right. You can also start selling and count later.</p><div class='bar'><a class='btn p' href='/restaurant-stock?outlet=" + encodeURIComponent(O.name) + "&do=counted&opening=1'>Count opening stock</a><a class='btn' href='/restaurant-stock?outlet=" + encodeURIComponent(O.name) + "'>Go to daily stock</a></div>";
  }

  function boot() {
    if (!$("#avs") || $("#avs").dataset.on) return; $("#avs").dataset.on = 1;
    if (!/(?:^|; )user_id=(?!Guest)[^;]+/.test(document.cookie)) { $("#body").innerHTML = "<a class='btn p' href='/login?redirect-to=/restaurant-setup'>Log in to continue</a>"; return; }
    $("#tabs").onclick = function (e) { var b = e.target.closest("button"); if (b && !b.disabled) { say(""); go(+b.dataset.i); } };
    $("#outlet").onchange = function () { say(""); load(this.value).catch(function (e) { say(e.message, "bad"); }); };
    load(new URLSearchParams(location.search).get("outlet")).catch(function (e) { $("#body").textContent = e.message; });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
