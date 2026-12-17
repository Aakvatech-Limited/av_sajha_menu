(function () {
  "use strict";

  function boot() {
    var root = document.getElementById("isu");
    if (!root || root.dataset.ready) return;
    root.dataset.ready = "1";
    main(root);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();

  function main(root) {
    var $ = function (id) { return document.getElementById(id); };

    /* ---------------- helpers ---------------- */
    function getCookie(name) {
      var m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
      return m ? decodeURIComponent(m[1]) : null;
    }
    function csrf() {
      return (window.frappe && window.frappe.csrf_token) || window.csrf_token || "";
    }
    function esc(s) {
      return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
      });
    }
    function stripHtml(s) { return String(s || "").replace(/<[^>]*>/g, "").trim(); }
    function enc(s) { return encodeURIComponent(s); }
    function debounce(fn, ms) {
      var t; return function () { var a = arguments, self = this; clearTimeout(t); t = setTimeout(function () { fn.apply(self, a); }, ms); };
    }
    function num(v) { var n = parseFloat(v); return isNaN(n) ? null : n; }
    function store(k, v) { try { if (v === undefined) return localStorage.getItem("isu_" + k); localStorage.setItem("isu_" + k, v); } catch (e) { return null; } }
    function deskUrl(dt, name) { return "/app/" + dt.toLowerCase().replace(/ /g, "-") + "/" + enc(name); }

    function parseErr(j, status) {
      try {
        if (j && j._server_messages) {
          var msgs = JSON.parse(j._server_messages).map(function (m) {
            try { return stripHtml(JSON.parse(m).message); } catch (e) { return stripHtml(m); }
          }).filter(Boolean);
          if (msgs.length) return msgs.join("\n");
        }
        if (j && j.exception) return stripHtml(String(j.exception).split("\n").pop() || j.exception);
        if (j && j.exc_type) return j.exc_type;
      } catch (e) { /* ignore */ }
      return "Request failed (HTTP " + status + ")";
    }

    var api = {
      req: function (method, url, body) {
        var opts = { method: method, credentials: "same-origin", headers: { "Accept": "application/json", "X-Frappe-CSRF-Token": csrf() } };
        if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
        return fetch(url, opts).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) {
            if (!r.ok) { var e = new Error(parseErr(j, r.status)); e.status = r.status; throw e; }
            return j;
          });
        });
      },
      list: function (dt, o) {
        o = o || {};
        var q = "?fields=" + enc(JSON.stringify(o.fields || ["name"])) +
          "&filters=" + enc(JSON.stringify(o.filters || [])) +
          "&limit_page_length=" + (o.limit || 20) +
          (o.order_by ? "&order_by=" + enc(o.order_by) : "");
        return api.req("GET", "/api/resource/" + enc(dt) + q).then(function (j) { return j.data || []; });
      },
      get: function (dt, name) { return api.req("GET", "/api/resource/" + enc(dt) + "/" + enc(name)).then(function (j) { return j.data; }); },
      insert: function (doc) { return api.req("POST", "/api/resource/" + enc(doc.doctype), doc).then(function (j) { return j.data; }); },
      update: function (dt, name, doc) { return api.req("PUT", "/api/resource/" + enc(dt) + "/" + enc(name), doc).then(function (j) { return j.data; }); },
      find: function (dt, name) {
        // case-insensitive exact match; returns the real name or null
        if (!name) return Promise.resolve(null);
        return api.list(dt, { filters: [["name", "=", name]], limit: 1 }).then(function (r) { return r[0] ? r[0].name : null; });
      },
      search: function (dt, txt, filters) {
        var q = "?doctype=" + enc(dt) + "&txt=" + enc(txt || "") + "&page_length=12" + (filters ? "&filters=" + enc(JSON.stringify(filters)) : "");
        return api.req("GET", "/api/method/frappe.desk.search.search_link" + q).then(function (j) {
          return (j.message || j.results || []).map(function (r) { return { value: r.value, description: r.description || r.label || "" }; });
        });
      },
      upload: function (file) {
        var fd = new FormData();
        fd.append("file", file, file.name);
        fd.append("is_private", "0");
        fd.append("folder", "Home");
        return fetch("/api/method/upload_file", { method: "POST", credentials: "same-origin", headers: { "X-Frappe-CSRF-Token": csrf(), "Accept": "application/json" }, body: fd })
          .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(parseErr(j, r.status)); return j.message.file_url; }); });
      }
    };

    /* ---------------- link field widget ---------------- */
    function LinkField(el, opt) {
      var self = this;
      this.opt = opt;
      this.state = { value: "", exists: null, name: null };
      el.innerHTML = '<input type="text" class="isu-input" autocomplete="off"><span class="isu-chip isu-hidden"></span><div class="isu-dd isu-hidden"></div><div class="isu-hint isu-lock-hint isu-hidden"></div>';
      this.el = el; this.locked = false;
      this.lockHint = el.querySelector(".isu-lock-hint");
      this.input = el.querySelector("input");
      this.chip = el.querySelector(".isu-chip");
      this.dd = el.querySelector(".isu-dd");
      this.items = []; this.active = -1; this.seq = 0;
      if (opt.placeholder) this.input.placeholder = opt.placeholder;

      var doSearch = debounce(function () { self.search(); }, 220);
      this.input.addEventListener("input", function () { self.state = { value: self.input.value.trim(), exists: null, name: null }; self.setChip(); doSearch(); });
      this.input.addEventListener("focus", function () { if (!self.input.readOnly) self.search(); });
      this.input.addEventListener("keydown", function (e) {
        if (self.dd.classList.contains("isu-hidden")) return;
        if (e.key === "ArrowDown") { e.preventDefault(); self.move(1); }
        else if (e.key === "ArrowUp") { e.preventDefault(); self.move(-1); }
        else if (e.key === "Enter") { e.preventDefault(); if (self.active >= 0) self.pick(self.items[self.active]); else self.close(); }
        else if (e.key === "Escape") { self.close(); }
      });
      this.input.addEventListener("blur", function () { setTimeout(function () { self.close(); self.resolve(); }, 180); });
      this.dd.addEventListener("mousedown", function (e) {
        var it = e.target.closest(".isu-dd-item"); if (!it) return;
        e.preventDefault(); self.pick(self.items[+it.dataset.i]);
      });
    }
    LinkField.prototype.search = function () {
      var self = this, txt = this.input.value.trim(), seq = ++this.seq;
      var filters = typeof this.opt.filters === "function" ? this.opt.filters() : this.opt.filters;
      api.search(this.opt.doctype, txt, filters).then(function (rows) {
        if (seq !== self.seq || document.activeElement !== self.input) return;
        self.items = rows.slice();
        var exact = rows.some(function (r) { return r.value.toLowerCase() === txt.toLowerCase(); });
        if (self.opt.allowNew && txt && !exact) self.items.push({ value: txt, create: true });
        self.render();
      }).catch(function () { /* ignore search errors */ });
    };
    LinkField.prototype.render = function () {
      var html = this.items.map(function (r, i) {
        return '<div class="isu-dd-item' + (r.create ? " create" : "") + '" data-i="' + i + '">' +
          (r.create ? "+ Create new: <b>" + esc(r.value) + "</b>" : esc(r.value) + (r.description && r.description !== r.value ? "<small>" + esc(r.description) + "</small>" : "")) + "</div>";
      }).join("");
      this.dd.innerHTML = html || '<div class="isu-dd-empty">No matches</div>';
      this.active = -1;
      this.dd.classList.remove("isu-hidden");
    };
    LinkField.prototype.move = function (d) {
      var n = this.items.length; if (!n) return;
      this.active = (this.active + d + n) % n;
      var nodes = this.dd.querySelectorAll(".isu-dd-item");
      nodes.forEach(function (x, i) { x.classList.toggle("active", i === this.active); }, this);
      if (nodes[this.active]) nodes[this.active].scrollIntoView({ block: "nearest" });
    };
    LinkField.prototype.close = function () { this.dd.classList.add("isu-hidden"); };
    LinkField.prototype.pick = function (r) {
      if (!r) return;
      this.input.value = r.value;
      this.close();
      this.resolve(true);
    };
    LinkField.prototype.resolve = function (force) {
      var self = this, v = this.input.value.trim();
      if (!force && this.state.value === v && this.state.exists !== null) return Promise.resolve(this.state);
      if (!v) { this.state = { value: "", exists: null, name: null }; this.setChip(); this.fire(); return Promise.resolve(this.state); }
      var rseq = this.rseq = (this.rseq || 0) + 1;
      this.resolving = api.find(this.opt.doctype, v).then(function (name) {
        if (rseq !== self.rseq) return self.resolving;
        if (name) self.input.value = name;
        self.state = { value: name || v, exists: !!name, name: name };
        self.setChip(); self.fire();
        return self.state;
      });
      return this.resolving;
    };
    LinkField.prototype.set = function (v, silent) {
      this.input.value = v || "";
      this.state = { value: "", exists: null, name: null };
      if (silent) { this.setChip(); return Promise.resolve(this.state); }
      return this.resolve(true);
    };
    LinkField.prototype.fire = function () { if (this.opt.onChange) this.opt.onChange(this.state); };
    LinkField.prototype.setChip = function () {
      var s = this.state, c = this.chip;
      c.className = "isu-chip";
      if (!s.value || s.exists === null) { c.classList.add("isu-hidden"); return; }
      if (s.exists && this.locked) { c.classList.add("lock"); c.textContent = "linked"; }
      else if (s.exists) { c.classList.add("ok"); c.textContent = "existing"; }
      else if (this.opt.allowNew) { c.classList.add("new"); c.textContent = "will create"; }
      else { c.classList.add("bad"); c.textContent = "not found"; }
    };
    LinkField.prototype.readOnly = function (ro) { this.input.readOnly = !!ro; };
    LinkField.prototype.ready = function () { return this.resolve(); };
    LinkField.prototype.lock = function (msg) {
      this.locked = true; this.readOnly(true); this.el.classList.add("locked"); this.close();
      this.lockHint.textContent = msg || ""; this.lockHint.classList.toggle("isu-hidden", !msg);
    };
    LinkField.prototype.unlock = function () {
      this.locked = false; this.readOnly(false); this.el.classList.remove("locked");
      this.lockHint.classList.add("isu-hidden"); this.setChip();
    };

    /* ---------------- state ---------------- */
    var S = { company: null, companies: [], existingItem: null, linkedRestaurants: {}, restaurants: [] };

    function curItemName() {
      if ($("isu-existing").checked) return S.existingItem ? (S.existingItem.item_name || S.existingItem.name) : "";
      return $("isu-item-code").value.trim();
    }
    function curItemCode() {
      if ($("isu-existing").checked) return S.existingItem ? S.existingItem.name : "";
      return $("isu-item-code").value.trim();
    }

    /* ---------------- fields ---------------- */
    var F = {};
    F.item = new LinkField($("lf-item"), { doctype: "Item", filters: { disabled: 0 }, placeholder: "Search item", onChange: onExistingItem });
    F.group = new LinkField($("lf-item-group"), { doctype: "Item Group", filters: { is_group: 0 }, placeholder: "e.g. Food, Drinks" });
    F.uom = new LinkField($("lf-uom"), { doctype: "UOM", placeholder: "e.g. Nos" });
    F.tax = new LinkField($("lf-tax"), { doctype: "Item Tax Template", placeholder: "Optional" });
    F.ic = new LinkField($("lf-ic"), { doctype: "Item Category", allowNew: true, onChange: onIC });
    F.ssc = new LinkField($("lf-ssc"), { doctype: "Super Sub Category", allowNew: true, onChange: onSSC });
    F.sc = new LinkField($("lf-sc"), { doctype: "Sub Category", allowNew: true, onChange: onSC });
    F.cat = new LinkField($("lf-cat"), { doctype: "Category", allowNew: true, onChange: onCat });

    /* ---------------- item section ---------------- */
    function toggleExisting() {
      var ex = $("isu-existing").checked;
      $("isu-existing-box").classList.toggle("isu-hidden", !ex);
      $("isu-new-box").classList.toggle("isu-hidden", ex);
      syncAutoIC();
      loadPrice();
      loadRecipe(ex ? S.existingItem : null);
    }
    $("isu-existing").addEventListener("change", toggleExisting);

    var checkCode = debounce(function () {
      var code = $("isu-item-code").value.trim(), hint = $("isu-item-code-hint");
      hint.textContent = ""; hint.className = "isu-hint";
      if (!code) return;
      api.find("Item", code).then(function (n) {
        if (n && $("isu-item-code").value.trim() === code) {
          hint.innerHTML = 'Item <b>' + esc(n) + '</b> already exists. <a href="#" id="isu-use-existing">Use it as existing item</a>';
          hint.className = "isu-hint warn";
          $("isu-use-existing").onclick = function (e) {
            e.preventDefault(); $("isu-existing").checked = true; toggleExisting(); F.item.set(n);
          };
        }
      });
    }, 350);
    var syncAutoICLater = debounce(function () { syncAutoIC(); }, 400);
    $("isu-item-code").addEventListener("input", function () {
      $("isu-item-name").value = this.value.trim();
      checkCode(); syncAutoICLater();
    });

    function onExistingItem(st) {
      S.existingItem = null;
      $("isu-item-preview").innerHTML = "";
      if (!st.exists) { syncAutoIC(); loadPrice(); loadRecipe(null); return; }
      api.get("Item", st.name).then(function (it) {
        S.existingItem = it;
        $("isu-item-preview").innerHTML = '<div class="isu-preview">' + (it.image ? '<img src="' + esc(it.image) + '" alt="">' : "") +
          "<div><b>" + esc(it.item_name) + "</b><br>" + esc(it.item_group) + " &middot; " + esc(it.stock_uom) + (it.is_stock_item ? " &middot; stock item" : "") + "</div></div>";
        if (it.image) { $("isu-img-preview").src = it.image; $("isu-img-preview").classList.remove("isu-hidden"); }
        syncAutoIC(); loadPrice(); loadRecipe(it);
      });
    }

    function loadPrice() {
      var hint = $("isu-price-hint"); hint.textContent = "";
      S.itemPrice = null;
      var code = $("isu-existing").checked ? (S.existingItem && S.existingItem.name) : null;
      if (!code) return;
      var pl = $("isu-price-list").value;
      api.list("Item Price", { fields: ["name", "price_list_rate", "uom"], filters: [["item_code", "=", code], ["price_list", "=", pl]], limit: 1, order_by: "modified desc" })
        .then(function (r) {
          if (r[0]) { S.itemPrice = r[0]; $("isu-price").value = r[0].price_list_rate; hint.textContent = "Current price in " + pl + ". Change it to update."; }
          else { hint.textContent = "No price yet in " + pl + "; one will be created."; }
        });
    }
    $("isu-price-list").addEventListener("change", function () { store("price_list", this.value); loadPrice(); });

    $("isu-image").addEventListener("change", function () {
      var f = this.files[0], img = $("isu-img-preview");
      if (f) { img.src = URL.createObjectURL(f); img.classList.remove("isu-hidden"); }
      else if (S.existingItem && S.existingItem.image) { img.src = S.existingItem.image; }
      else img.classList.add("isu-hidden");
    });

    /* uom rows */
    function addUomRow(uom, factor) {
      var tr = document.createElement("tr");
      tr.innerHTML = '<td><div class="isu-link"></div></td><td><input type="number" class="isu-input" min="0" step="any" placeholder="e.g. 24"></td><td><button type="button" class="isu-x" title="Remove">&times;</button></td>';
      $("isu-uom-rows").appendChild(tr);
      tr._lf = new LinkField(tr.querySelector(".isu-link"), { doctype: "UOM" });
      if (uom) tr._lf.set(uom, true);
      if (factor) tr.querySelector("input[type=number]").value = factor;
      tr.querySelector(".isu-x").onclick = function () { tr.remove(); };
    }
    $("isu-add-uom").addEventListener("click", function () { addUomRow(); });

    /* ---------------- recipe / BOM ---------------- */
    function bomSig(rows) {
      return rows.map(function (r) { return (r.item_code || "").toLowerCase() + "|" + (+r.qty) + "|" + (r.uom || "").toLowerCase(); }).sort().join(";");
    }
    function toggleBom(addEmpty) {
      var on = $("isu-bom-recipe").checked;
      $("isu-bom-box").classList.toggle("isu-hidden", !on);
      if (on && addEmpty && !$("isu-bom-rows").children.length) addBomRow();
    }
    function renumber() {
      $("isu-bom-rows").querySelectorAll("tr").forEach(function (tr, i) { tr.querySelector(".isu-no").textContent = i + 1; });
    }
    function itemUoms(code) {
      S.uomCache = S.uomCache || {};
      if (!S.uomCache[code]) S.uomCache[code] = api.get("Item", code).then(function (it) {
        var m = {}; m[it.stock_uom] = 1;
        (it.uoms || []).forEach(function (u) { m[u.uom] = +u.conversion_factor || 1; });
        return { stock: it.stock_uom, map: m };
      });
      return S.uomCache[code];
    }
    function loadRowUoms(tr, st, want) {
      var sel = tr.querySelector(".isu-uom");
      if (!st.exists) { tr._uoms = {}; tr._stock = null; sel.innerHTML = ""; return; }
      itemUoms(st.name).then(function (u) {
        if (tr._lf.state.name && tr._lf.state.name !== st.name) return;
        tr._uoms = u.map; tr._stock = u.stock;
        sel.innerHTML = Object.keys(u.map).map(function (k) { return "<option>" + esc(k) + "</option>"; }).join("");
        sel.value = want && u.map[want] ? want : u.stock;
      });
    }
    function addBomRow(code, qty, uom) {
      var tr = document.createElement("tr");
      tr.innerHTML = '<td class="isu-no"></td><td><div class="isu-link"></div></td><td><input type="number" class="isu-input isu-qty" min="0" step="any"></td><td><select class="isu-input isu-uom"></select></td><td><button type="button" class="isu-x" title="Remove">&times;</button></td>';
      $("isu-bom-rows").appendChild(tr);
      tr._uoms = {}; tr._stock = null;
      tr._lf = new LinkField(tr.querySelector(".isu-link"), { doctype: "Item", filters: { disabled: 0 }, placeholder: "Search ingredient",
        onChange: function (st) { loadRowUoms(tr, st, tr.querySelector(".isu-uom").value || null); } });
      if (qty != null) tr.querySelector(".isu-qty").value = qty;
      if (code) { tr._lf.set(code, true); loadRowUoms(tr, { exists: true, name: code }, uom); }
      tr.querySelector(".isu-x").onclick = function () { tr.remove(); renumber(); };
      renumber();
      return tr;
    }
    function loadRecipe(it) {
      var hadBom = !!S.existingBom; S.existingBom = null;
      $("isu-bom-hint").textContent = "";
      if (!it) { if (hadBom) $("isu-bom-rows").innerHTML = ""; toggleBom(false); return; }
      $("isu-food-recipe").checked = !!it.is_food_recipe;
      $("isu-bom-recipe").checked = !!it.is_bom_recipe;
      $("isu-bom-rows").innerHTML = "";
      toggleBom(false);
      if (!it.default_bom) {
        if (it.is_bom_recipe) { $("isu-bom-hint").textContent = "This item has no BOM yet. Add the ingredients to create one."; addBomRow(); }
        return;
      }
      api.get("BOM", it.default_bom).then(function (b) {
        if (!S.existingItem || S.existingItem.name !== it.name) return;
        S.existingBom = { name: b.name, sig: bomSig(b.items || []) };
        (b.items || []).forEach(function (x) { addBomRow(x.item_code, x.qty, x.uom); });
        $("isu-bom-hint").innerHTML = 'Loaded from current default BOM <a href="' + deskUrl("BOM", b.name) + '" target="_blank">' + esc(b.name) + "</a>. Change the rows and a new BOM will be created and set as default.";
      });
    }
    $("isu-bom-recipe").addEventListener("change", function () { toggleBom(true); });
    $("isu-add-bom").addEventListener("click", function () { addBomRow(); });

    /* ---------------- hierarchy ---------------- */
    function syncAutoIC() {
      var auto = $("isu-auto-ic").checked;
      F.ic.readOnly(auto);
      if (auto) {
        var n = curItemName();
        if (F.ic.input.value !== n) F.ic.set(n);
      }
    }
    $("isu-auto-ic").addEventListener("change", syncAutoIC);

    function parentOf(dt, childDt, field, val) {
      return api.list(dt, { filters: [[childDt, field, "=", val]], limit: 1 }).then(function (r) { return r[0] ? r[0].name : null; });
    }
    function release(lf) { if (lf.locked) { lf.unlock(); lf.set(""); } }
    function cascade(child, st, parent, dt, childDt, field, label) {
      if (!st.exists) { release(parent); return; }
      parentOf(dt, childDt, field, st.name).then(function (p) {
        if (child.state.name !== st.name) return;
        if (p) {
          parent.lock(label + " " + st.name + " is already in " + dt + " " + p + ", so this can't be changed here.");
          if (parent.state.name !== p) parent.set(p); else { parent.setChip(); parent.fire(); }
        } else release(parent);
      });
    }
    function onIC(st) {
      updateExtras();
      loadRestaurantsLinked(st.exists ? st.name : null);
      cascade(F.ic, st, F.ssc, "Super Sub Category", "Item Category Child", "item_category", "Item Category");
    }
    function onSSC(st) {
      updateExtras();
      cascade(F.ssc, st, F.sc, "Sub Category", "Super Sub Category Child", "ssc_name", "Super Sub Category");
    }
    function onSC(st) {
      updateExtras();
      cascade(F.sc, st, F.cat, "Category", "Sub Category Child", "sub_category", "Sub Category");
    }
    function onCat() { updateExtras(); }

    function isNew(lf) { return !!(lf.state.value && lf.state.exists === false); }
    function updateExtras() {
      $("isu-ssc-img-box").classList.toggle("isu-hidden", !isNew(F.ssc));
      $("isu-sc-img-box").classList.toggle("isu-hidden", !isNew(F.sc));
      $("isu-cat-type-box").classList.toggle("isu-hidden", !isNew(F.cat));
      $("isu-img-req").classList.toggle("isu-hidden", !isNew(F.ic));
    }

    /* ---------------- restaurants ---------------- */
    function renderRestaurants() {
      var box = $("isu-restaurants");
      if (!S.restaurants.length) { box.innerHTML = '<span class="isu-muted">No restaurants found.</span>'; return; }
      var prev = {};
      box.querySelectorAll("input").forEach(function (i) { prev[i.value] = i.checked; });
      box.innerHTML = S.restaurants.map(function (r) {
        var linked = !!S.linkedRestaurants[r.name];
        var on = linked || !!prev[r.name];
        return '<label class="isu-rest' + (on ? " on" : "") + (linked ? " locked" : "") + '"><input type="checkbox" value="' + esc(r.name) + '"' +
          (on ? " checked" : "") + (linked ? " disabled" : "") + "> " + esc(r.name) + (linked ? " <small>(already on menu)</small>" : "") + "</label>";
      }).join("");
      box.querySelectorAll("input").forEach(function (i) {
        i.addEventListener("change", function () { i.closest(".isu-rest").classList.toggle("on", i.checked); });
      });
    }
    function loadRestaurantsLinked(ic) {
      S.linkedRestaurants = {};
      if (!ic) { renderRestaurants(); return; }
      api.list("Restaurant names", { filters: [["Menu Child", "item_category", "=", ic]], limit: 100 }).then(function (r) {
        r.forEach(function (x) { S.linkedRestaurants[x.name] = true; });
        renderRestaurants();
      });
    }

    /* ---------------- init ---------------- */
    function init() {
      var user = getCookie("user_id");
      if (!user || user === "Guest") { $("isu-guest").classList.remove("isu-hidden"); $("isu-main").classList.add("isu-hidden"); return; }

      api.list("Price List", { fields: ["name"], filters: [["selling", "=", 1], ["enabled", "=", 1]], limit: 50 }).then(function (r) {
        var saved = store("price_list") || "Standard Selling";
        $("isu-price-list").innerHTML = r.map(function (p) { return "<option" + (p.name === saved ? " selected" : "") + ">" + esc(p.name) + "</option>"; }).join("");
      });
      api.list("Company", { fields: ["name"], limit: 50 }).then(function (r) {
        S.companies = r.map(function (c) { return c.name; });
        $("isu-company").innerHTML = S.companies.map(function (c) { return "<option>" + esc(c) + "</option>"; }).join("");
        var saved = store("company"); if (saved && S.companies.indexOf(saved) >= 0) $("isu-company").value = saved;
        $("isu-company-box").classList.toggle("isu-hidden", S.companies.length < 2);
      });
      $("isu-company").addEventListener("change", function () { store("company", this.value); });
      api.list("Restaurant names", { fields: ["name", "company"], limit: 200, order_by: "name asc" }).then(function (r) { S.restaurants = r; renderRestaurants(); });

      // remembered defaults
      F.group.set(store("item_group") || "", true);
      F.uom.set(store("uom") || "Nos", true);
      F.tax.set(store("tax") || "", true);
      syncAutoIC();
    }

    /* ---------------- reset ---------------- */
    $("isu-reset").addEventListener("click", function () { resetForm(false); });
    function resetForm(keepPlacement) {
      $("isu-existing").checked = false;
      F.item.set("", true); S.existingItem = null; $("isu-item-preview").innerHTML = "";
      $("isu-item-code").value = ""; $("isu-item-name").value = ""; $("isu-item-code-hint").textContent = "";
      $("isu-valuation").value = ""; $("isu-stock").checked = true;
      $("isu-uom-rows").innerHTML = "";
      $("isu-food-recipe").checked = false; $("isu-bom-recipe").checked = false;
      $("isu-bom-rows").innerHTML = ""; S.existingBom = null; toggleBom(false);
      $("isu-price").value = ""; $("isu-price-hint").textContent = "";
      ["isu-image", "isu-ssc-img", "isu-sc-img"].forEach(function (id) { $(id).value = ""; });
      $("isu-img-preview").classList.add("isu-hidden");
      if (keepPlacement) F.ssc.unlock();
      else {
        [F.ssc, F.sc, F.cat].forEach(function (f) { f.unlock(); f.set("", true); });
        $("isu-restaurants").querySelectorAll("input").forEach(function (i) { if (!i.disabled) i.checked = false; });
      }
      $("isu-auto-ic").checked = true; F.ic.set("", true);
      S.linkedRestaurants = {}; renderRestaurants();
      toggleExisting(); updateExtras();
      window.scrollTo({ top: 0, behavior: "smooth" });
    }

    /* ---------------- build plan ---------------- */
    function readForm() {
      var all = [F.ic, F.ssc, F.sc, F.cat];
      var ex = $("isu-existing").checked;
      if (ex) all.push(F.item); else all.push(F.group, F.uom, F.tax);
      $("isu-bom-rows").querySelectorAll("tr").forEach(function (tr) { all.push(tr._lf); });
      return Promise.all(all.map(function (f) { return f.resolve(); })).then(function () {
        var d = {
          existing: ex,
          company: $("isu-company").value || S.companies[0],
          priceList: $("isu-price-list").value,
          price: num($("isu-price").value),
          imageFile: $("isu-image").files[0] || null,
          sscImageFile: $("isu-ssc-img").files[0] || null,
          scImageFile: $("isu-sc-img").files[0] || null,
          catType: $("isu-cat-type").value,
          ic: F.ic.state, ssc: F.ssc.state, sc: F.sc.state, cat: F.cat.state,
          restaurants: [],
          foodRecipe: $("isu-food-recipe").checked ? 1 : 0,
          bomRecipe: $("isu-bom-recipe").checked ? 1 : 0,
          bomRows: []
        };
        $("isu-restaurants").querySelectorAll("input:checked:not(:disabled)").forEach(function (i) { d.restaurants.push(i.value); });
        if (d.bomRecipe) $("isu-bom-rows").querySelectorAll("tr").forEach(function (tr, i) {
          var st = tr._lf.state, q = num(tr.querySelector(".isu-qty").value), u = tr.querySelector(".isu-uom").value;
          if (!st.value && q === null) return;
          d.bomRows.push({ n: i + 1, item_code: st.name || st.value, exists: !!st.exists, qty: q, uom: u, conversion_factor: (tr._uoms || {})[u] || 1, stock_uom: tr._stock || u });
        });
        d.bomChanged = !!(d.bomRecipe && d.bomRows.length && (!S.existingBom || bomSig(d.bomRows) !== S.existingBom.sig));
        if (ex) {
          d.item = S.existingItem;
          d.itemCode = d.item ? d.item.name : "";
          d.itemName = d.item ? (d.item.item_name || d.item.name) : "";
          d.stockUom = d.item ? d.item.stock_uom : "";
        } else {
          d.itemCode = $("isu-item-code").value.trim();
          d.itemName = d.itemCode;
          d.itemGroup = F.group.state; d.uom = F.uom.state; d.tax = F.tax.state;
          d.stockUom = F.uom.state.value;
          d.maintainStock = $("isu-stock").checked ? 1 : 0;
          d.valuation = num($("isu-valuation").value);
          d.uoms = [];
          $("isu-uom-rows").querySelectorAll("tr").forEach(function (tr) {
            var u = tr._lf.input.value.trim(), f = num(tr.querySelector("input[type=number]").value);
            if (u || f) d.uoms.push({ uom: u, conversion_factor: f });
          });
        }
        d.existingImage = (ex && d.item && d.item.image) || null;
        return d;
      });
    }

    function validate(d) {
      var e = [];
      if (d.existing) {
        if (!d.item) e.push("Select an existing item.");
      } else {
        if (!d.itemCode) e.push("Item Code is required.");
        if (!d.itemGroup.value) e.push("Item Group is required.");
        else if (!d.itemGroup.exists) e.push("Item Group '" + d.itemGroup.value + "' not found.");
        if (!d.uom.value) e.push("Default Unit of Measure is required.");
        else if (!d.uom.exists) e.push("UOM '" + d.uom.value + "' not found.");
        if (d.tax.value && !d.tax.exists) e.push("Tax Template '" + d.tax.value + "' not found.");
        d.uoms.forEach(function (u, i) {
          if (!u.uom || !u.conversion_factor) e.push("UOM conversion row " + (i + 1) + " needs both a UOM and a factor.");
          else if (u.uom.toLowerCase() === (d.stockUom || "").toLowerCase()) e.push("UOM conversion row " + (i + 1) + " repeats the default UOM.");
        });
      }
      if (d.price === null || d.price < 0) e.push("Selling Price is required.");
      if (!d.priceList) e.push("Price List is required.");
      if (!d.company) e.push("Company is required.");
      if (d.bomRecipe) {
        if (!d.bomRows.length) e.push("Add at least one ingredient for the BOM recipe.");
        d.bomRows.forEach(function (r) {
          if (!r.exists) e.push("Ingredient row " + r.n + ": " + (r.item_code ? "item '" + r.item_code + "' not found." : "select an item."));
          else if (r.item_code.toLowerCase() === (d.itemCode || "").toLowerCase()) e.push("Ingredient row " + r.n + ": an item can't be an ingredient of itself.");
          if (!r.qty || r.qty <= 0) e.push("Ingredient row " + r.n + ": quantity is required.");
          if (r.exists && !r.uom) e.push("Ingredient row " + r.n + ": UOM is required.");
        });
      }
      if (!d.ic.value) e.push("Item Category is required.");
      if (d.sc.value && !d.ssc.value) e.push("Sub Category needs a Super Sub Category below it.");
      if (d.cat.value && !d.sc.value) e.push("Category needs a Sub Category below it.");
      var img = d.imageFile || d.existingImage;
      if (!img) {
        if (isNewS(d.ic)) e.push("An image is required to create the new Item Category.");
        if (isNewS(d.ssc) && !d.sscImageFile) e.push("An image is required to create the new Super Sub Category.");
        if (isNewS(d.sc) && !d.scImageFile) e.push("An image is required to create the new Sub Category.");
      }
      return e;
    }
    function isNewS(s) { return !!(s.value && !s.exists); }

    function planSteps(d) {
      var s = [];
      var n = function (t) { return "<b>" + esc(t) + "</b>"; };
      if (!d.existing) s.push({ cls: "create", html: "Create Item " + n(d.itemCode) + " (" + esc(d.itemGroup.value) + ", " + esc(d.stockUom) + (d.uoms.length ? ", +" + d.uoms.length + " UOM" : "") + (d.tax.value ? ", " + esc(d.tax.value) : "") + ")" });
      else s.push({ cls: "", html: "Use existing Item " + n(d.itemCode) });
      if (d.existing && (d.foodRecipe !== (d.item.is_food_recipe ? 1 : 0) || d.bomRecipe !== (d.item.is_bom_recipe ? 1 : 0))) s.push({ cls: "link", html: "Update recipe checkboxes on Item " + n(d.itemCode) });
      if (d.bomChanged) s.push({ cls: "create", html: "Create and submit BOM for " + n(d.itemCode) + " with " + d.bomRows.length + " ingredient" + (d.bomRows.length > 1 ? "s" : "") + " (set as default)" });
      else if (d.bomRecipe && S.existingBom) s.push({ cls: "", html: "Keep current BOM " + n(S.existingBom.name) });
      s.push({ cls: d.existing && S.itemPrice ? "link" : "create", html: (d.existing && S.itemPrice ? "Set" : "Create") + " price " + n(d.price) + " in " + esc(d.priceList) });
      s.push(isNewS(d.ic) ? { cls: "create", html: "Create Item Category " + n(d.ic.value) + " with the item" } : { cls: "link", html: "Add item to Item Category " + n(d.ic.value) });
      if (d.ssc.value) s.push(isNewS(d.ssc) ? { cls: "create", html: "Create Super Sub Category " + n(d.ssc.value) + " containing " + n(d.ic.value) } : { cls: "link", html: "Add " + n(d.ic.value) + " to Super Sub Category " + n(d.ssc.value) });
      if (d.sc.value) s.push(isNewS(d.sc) ? { cls: "create", html: "Create Sub Category " + n(d.sc.value) + " containing " + n(d.ssc.value) } : { cls: "link", html: "Add " + n(d.ssc.value) + " to Sub Category " + n(d.sc.value) });
      if (d.cat.value) s.push(isNewS(d.cat) ? { cls: "create", html: "Create Category " + n(d.cat.value) + " (" + esc(d.catType) + ") containing " + n(d.sc.value) } : { cls: "link", html: "Add " + n(d.sc.value) + " to Category " + n(d.cat.value) });
      d.restaurants.forEach(function (r) { s.push({ cls: "link", html: "Add " + n(d.ic.value) + " to " + n(r) + " menu" }); });
      return s;
    }

    /* ---------------- modal ---------------- */
    function modal(title, body, buttons) {
      $("isu-modal-title").textContent = title;
      $("isu-modal-body").innerHTML = body;
      var act = $("isu-modal-actions"); act.innerHTML = "";
      (buttons || []).forEach(function (b) {
        var el = document.createElement("button");
        el.type = "button"; el.className = "isu-btn " + (b.primary ? "isu-btn-primary" : "isu-btn-light"); el.textContent = b.label;
        el.onclick = b.onClick; act.appendChild(el);
      });
      $("isu-modal").classList.remove("isu-hidden");
    }
    function closeModal() { $("isu-modal").classList.add("isu-hidden"); }

    $("isu-save").addEventListener("click", function () {
      var btn = this; btn.disabled = true;
      readForm().then(function (d) {
        btn.disabled = false;
        var errs = validate(d);
        if (errs.length) { modal("Please fix the following", '<div class="isu-errbox">' + errs.map(esc).join("\n") + "</div>", [{ label: "OK", primary: true, onClick: closeModal }]); return; }
        var steps = planSteps(d);
        modal("Review", '<p class="isu-muted">These changes will be made:</p><ul class="isu-steps">' + steps.map(function (x) { return '<li class="' + x.cls + '">' + x.html + "</li>"; }).join("") + "</ul>",
          [{ label: "Back", onClick: closeModal }, { label: "Confirm & Save", primary: true, onClick: function () { run(d); } }]);
      }).catch(function (e) { btn.disabled = false; modal("Error", '<div class="isu-errbox">' + esc(e.message) + "</div>", [{ label: "OK", onClick: closeModal }]); });
    });

    /* ---------------- execute ---------------- */
    function run(d) {
      var log = [];
      function render(extra) {
        $("isu-modal-body").innerHTML = '<ul class="isu-steps">' + log.map(function (x) { return '<li class="' + x.cls + '">' + x.html + "</li>"; }).join("") + "</ul>" + (extra || "");
      }
      function step(label, fn) {
        var entry = { cls: "run", html: esc(label) + "&hellip;" };
        log.push(entry); render();
        return Promise.resolve().then(fn).then(function (res) {
          entry.cls = res && res.skip ? "done skip" : "done";
          entry.html = (res && res.html) || esc(label);
          render(); return res;
        }, function (err) {
          entry.cls = "fail"; entry.html = esc(label) + " &mdash; failed"; render();
          throw err;
        });
      }
      function link(dt, name) { return '<a href="' + deskUrl(dt, name) + '" target="_blank">' + esc(name) + "</a>"; }

      modal("Saving&hellip;", "", []);
      $("isu-modal-title").textContent = "Saving…";

      var imgUrl = d.existingImage, sscImg = null, scImg = null, itemCode = d.itemCode, itemPriceName = null;
      var icName = d.ic.value, sscName = d.ssc.value, scName = d.sc.value, catName = d.cat.value;

      var p = Promise.resolve();
      if (d.imageFile) p = p.then(function () { return step("Upload image", function () { return api.upload(d.imageFile).then(function (u) { imgUrl = u; }); }); });
      if (d.sscImageFile && isNewS(d.ssc)) p = p.then(function () { return step("Upload Super Sub Category image", function () { return api.upload(d.sscImageFile).then(function (u) { sscImg = u; }); }); });
      if (d.scImageFile && isNewS(d.sc)) p = p.then(function () { return step("Upload Sub Category image", function () { return api.upload(d.scImageFile).then(function (u) { scImg = u; }); }); });

      // 1. Item
      p = p.then(function () {
        if (d.existing) {
          var upd = {}, what = [];
          if (d.imageFile && imgUrl && !d.item.image) { upd.image = imgUrl; what.push("image"); }
          if (d.foodRecipe !== (d.item.is_food_recipe ? 1 : 0)) { upd.is_food_recipe = d.foodRecipe; what.push("Is Food Recipe"); }
          if (d.bomRecipe !== (d.item.is_bom_recipe ? 1 : 0)) { upd.is_bom_recipe = d.bomRecipe; what.push("Is BOM Recipe"); }
          if (!what.length) return;
          return step("Update item", function () { return api.update("Item", itemCode, upd).then(function () { return { html: "Updated " + esc(what.join(", ")) + " on Item " + link("Item", itemCode) }; }); });
        }
        return step("Create Item " + itemCode, function () {
          return api.find("Item", itemCode).then(function (ex) {
            if (ex) { itemCode = ex; return { skip: true, html: "Item " + link("Item", ex) + " already existed &mdash; used it" }; }
            var doc = {
              doctype: "Item", item_code: itemCode, item_name: d.itemName, description: d.itemName,
              item_group: d.itemGroup.value, stock_uom: d.stockUom, is_stock_item: d.maintainStock,
              uoms: d.uoms.map(function (u) { return { uom: u.uom, conversion_factor: u.conversion_factor }; }),
              taxes: d.tax.value ? [{ item_tax_template: d.tax.value }] : [],
              is_food_recipe: d.foodRecipe, is_bom_recipe: d.bomRecipe
            };
            if (d.valuation !== null) doc.valuation_rate = d.valuation;
            if (imgUrl) doc.image = imgUrl;
            return api.insert(doc).then(function (r) { itemCode = r.name; return { html: "Created Item " + link("Item", r.name) }; });
          });
        });
      });

      // 1b. BOM
      if (d.bomChanged) p = p.then(function () {
        return step("Create BOM", function () {
          var doc = { doctype: "BOM", item: itemCode, company: d.company, quantity: 1, uom: d.stockUom, is_active: 1, is_default: 1,
            rm_cost_as_per: "Valuation Rate", with_operations: 0, docstatus: 1,
            items: d.bomRows.map(function (r) { return { item_code: r.item_code, qty: r.qty, uom: r.uom, stock_uom: r.stock_uom, conversion_factor: r.conversion_factor }; }) };
          return api.insert(doc).then(function (b) { return { html: "Created BOM " + link("BOM", b.name) + " (submitted, default)" }; });
        });
      });

      // 2. Item Price
      p = p.then(function () {
        return step("Set selling price", function () {
          return api.list("Item Price", { fields: ["name", "price_list_rate"], filters: [["item_code", "=", itemCode], ["price_list", "=", d.priceList]], limit: 1, order_by: "modified desc" }).then(function (r) {
            if (r[0]) {
              itemPriceName = r[0].name;
              if (+r[0].price_list_rate === +d.price) return { skip: true, html: "Price already " + esc(d.price) + " in " + esc(d.priceList) };
              return api.update("Item Price", r[0].name, { price_list_rate: d.price }).then(function () { return { html: "Updated price to " + esc(d.price) + " in " + esc(d.priceList) }; });
            }
            return api.insert({ doctype: "Item Price", item_code: itemCode, price_list: d.priceList, price_list_rate: d.price, uom: d.stockUom })
              .then(function (ip) { itemPriceName = ip.name; return { html: "Created price " + esc(d.price) + " in " + esc(d.priceList) }; });
          });
        });
      });

      // 3. Item Category
      p = p.then(function () {
        var row = { item_code: itemCode, item_name: d.itemName, rate: d.price, tax: 0, price_list: d.priceList, item_price: itemPriceName,
          display_name: d.itemName, todisplay: 1, mobile_display: 1, company: d.company };
        return step("Item Category " + icName, function () {
          return api.find("Item Category", icName).then(function (ex) {
            if (!ex) {
              row.parent_name = icName;
              return api.insert({ doctype: "Item Category", item_category_name: icName, company: d.company, image: imgUrl, todisplay: 1, mobile_display: 1, items: [row] })
                .then(function (r) { icName = r.name; return { html: "Created Item Category " + link("Item Category", r.name) }; });
            }
            icName = ex;
            return api.get("Item Category", ex).then(function (doc) {
              var items = doc.items || [], found = null;
              items.forEach(function (it) { if ((it.item_code || "").toLowerCase() === itemCode.toLowerCase()) found = it; });
              row.parent_name = ex;
              if (found) {
                if (+found.rate === +d.price && found.item_price === itemPriceName && found.price_list === d.priceList) return { skip: true, html: "Item already in Item Category " + link("Item Category", ex) };
                found.rate = d.price; found.item_price = itemPriceName; found.price_list = d.priceList;
              } else items.push(row);
              return api.update("Item Category", ex, { items: items }).then(function () { return { html: (found ? "Updated item in " : "Added item to ") + "Item Category " + link("Item Category", ex) }; });
            });
          });
        });
      });

      // generic parent linker
      function linkUp(o) {
        // o: {dt, nameField, childField, childLink, name, childName, newDoc}
        return step(o.dt + " " + o.name, function () {
          return api.find(o.dt, o.name).then(function (ex) {
            if (!ex) {
              var doc = Object.assign({ doctype: o.dt, company: d.company, todisplay: 1, mobile_display: 1 }, o.newDoc);
              doc[o.nameField] = o.name;
              var r = {}; r[o.childLink] = o.childName; doc[o.childField] = [r];
              return api.insert(doc).then(function (res) { o.set(res.name); return { html: "Created " + o.dt + " " + link(o.dt, res.name) }; });
            }
            o.set(ex);
            return api.get(o.dt, ex).then(function (doc) {
              var rows = doc[o.childField] || [];
              var has = rows.some(function (r) { return (r[o.childLink] || "").toLowerCase() === o.childName.toLowerCase(); });
              if (has) return { skip: true, html: esc(o.childName) + " already in " + o.dt + " " + link(o.dt, ex) };
              var nr = {}; nr[o.childLink] = o.childName; rows.push(nr);
              var upd = {}; upd[o.childField] = rows;
              return api.update(o.dt, ex, upd).then(function () { return { html: "Added " + esc(o.childName) + " to " + o.dt + " " + link(o.dt, ex) }; });
            });
          });
        });
      }

      if (sscName) p = p.then(function () {
        return linkUp({ dt: "Super Sub Category", nameField: "ssc_name", childField: "item_category", childLink: "item_category", name: sscName, childName: icName,
          newDoc: { image: sscImg || imgUrl }, set: function (v) { sscName = v; } });
      });
      if (scName) p = p.then(function () {
        return linkUp({ dt: "Sub Category", nameField: "sub_category_name", childField: "ssc", childLink: "ssc_name", name: scName, childName: sscName,
          newDoc: { image: scImg || imgUrl }, set: function (v) { scName = v; } });
      });
      if (catName) p = p.then(function () {
        return linkUp({ dt: "Category", nameField: "category_name", childField: "sub_category", childLink: "sub_category", name: catName, childName: scName,
          newDoc: { type: d.catType }, set: function (v) { catName = v; } });
      });

      // restaurants
      d.restaurants.forEach(function (rn) {
        p = p.then(function () {
          return step("Add to " + rn + " menu", function () {
            return api.get("Restaurant names", rn).then(function (doc) {
              var rows = doc.menu || [];
              if (rows.some(function (r) { return (r.item_category || "").toLowerCase() === icName.toLowerCase(); })) return { skip: true, html: "Already on " + link("Restaurant names", rn) + " menu" };
              rows.push({ item_category: icName });
              return api.update("Restaurant names", rn, { menu: rows }).then(function () { return { html: "Added to " + link("Restaurant names", rn) + " menu" }; });
            });
          });
        });
      });

      p.then(function () {
        if (!d.existing) { store("item_group", d.itemGroup.value); store("uom", d.stockUom); store("tax", d.tax.value || ""); }
        store("company", d.company);
        $("isu-modal-title").textContent = "Done";
        render('<div class="isu-okbox">' + esc(itemCode) + " is set up on the menu.</div>");
        var act = $("isu-modal-actions"); act.innerHTML = "";
        [{ label: "Close", fn: function () { closeModal(); } },
         { label: "Next item (same placement)", fn: function () { closeModal(); resetForm(true); } },
         { label: "Start fresh", primary: true, fn: function () { closeModal(); resetForm(false); } }].forEach(function (b) {
          var el = document.createElement("button"); el.type = "button"; el.className = "isu-btn " + (b.primary ? "isu-btn-primary" : "isu-btn-light"); el.textContent = b.label; el.onclick = b.fn; act.appendChild(el);
        });
      }).catch(function (err) {
        $("isu-modal-title").textContent = "Stopped";
        render('<div class="isu-errbox">' + esc(err.message) + "\n\nEverything above the failed step was saved. Fix the problem and press Save again; steps already done are skipped.</div>");
        var act = $("isu-modal-actions"); act.innerHTML = "";
        var el = document.createElement("button"); el.type = "button"; el.className = "isu-btn isu-btn-primary"; el.textContent = "Back to form"; el.onclick = closeModal; act.appendChild(el);
      });
    }

    init();
  }
})();
