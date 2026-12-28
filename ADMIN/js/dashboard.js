(() => {
    const money = value => new Intl.NumberFormat("en-PH", { style: "currency", currency: "PHP" }).format(Number(value) || 0);
    const date = value => {
        const parsed = new Date(String(value).replace(" ", "T"));
        return Number.isNaN(parsed.getTime()) ? "—" : parsed.toLocaleString("en-PH", { dateStyle: "medium", timeStyle: "short" });
    };
    const cell = (parent, tag, value) => { const node = document.createElement(tag); node.textContent = value ?? "—"; parent.append(node); return node; };
    const rows = (selector, items, fields, empty) => {
        const box = document.querySelector(selector); if (!box) return;
        if (box.matches(".sales-table")) box.querySelectorAll(".sale-row").forEach(node => node.remove());
        else box.replaceChildren();
        if (!items.length) { cell(box, "p", empty).className = "empty-message"; return; }
        items.forEach((item, index) => { const row = document.createElement("div"); row.className = "dashboard-data-row"; fields(item, row, index); box.append(row); });
    };
    async function load() {
        try {
            const response = await fetch("../../admin_dashboard.php", { credentials: "same-origin", headers: { Accept: "application/json" } });
            const data = await response.json();
            if (response.status === 401) { location.href = "login.html"; return; }
            if (!response.ok || !data.success) throw new Error(data.message || "Unable to load dashboard.");
            const values = document.querySelectorAll(".summary-grid .metric-value");
            [money(data.summary.total_sales), Number(data.summary.total_items_sold).toLocaleString("en-PH"), Number(data.summary.total_transactions).toLocaleString("en-PH"), Number(data.summary.low_stock_count).toLocaleString("en-PH"), Number(data.summary.total_products).toLocaleString("en-PH")].forEach((value, i) => { if (values[i]) values[i].textContent = value; });
            const profit = document.querySelector("[data-gross-profit]");
            if (profit) profit.textContent = data.summary.gross_profit_available ? money(data.summary.gross_profit) : "Incomplete cost data";
            const notes = document.querySelectorAll(".summary-grid .metric-note");
            ["Today's completed sales", "Items sold today", "Completed transactions today", "Below configured threshold", "Active inventory products"].forEach((value, i) => { if (notes[i]) notes[i].textContent = value; });
            document.querySelectorAll(".summary-grid .change").forEach(node => node.remove());
            const count = document.querySelector(".low-count"); if (count) count.textContent = `${data.low_stock.count} item${data.low_stock.count === 1 ? "" : "s"}`;
            rows(".low-stock-panel .stock-list", data.low_stock.items, (p, row) => {
                row.className = "stock-row";
                const name = document.createElement("div");
                name.className = "stock-name";
                cell(name, "strong", p.product_name);
                cell(name, "small", p.category_name || "Uncategorized");
                row.append(name);
                const details = document.createElement("div");
                details.className = "stock-details";
                const unit = p.unit || "units";
                cell(details, "strong", `${p.stock_quantity} ${unit}`);
                const meta = document.createElement("div");
                meta.className = "stock-meta-row";
                cell(meta, "span", `Threshold: ${p.low_stock_threshold} ${unit}`).className = "stock-threshold";
                cell(meta, "span", "LOW STOCK").className = "stock-status";
                details.append(meta);
                row.append(details);
            }, "No low-stock products.");
            rows(".recent-panel .sales-table", data.recent_sales, (sale, row) => { row.className = "sale-row"; [date(sale.sale_date), sale.receipt_number, `${sale.total_items} items`, money(sale.total_amount), sale.cashier || "Unknown"].forEach((v, i) => cell(row, i === 3 ? "strong" : "span", v)); }, "No completed sales yet.");
            const badge = document.querySelector(".transaction-badge"); if (badge) badge.textContent = `${data.recent_sales.length} recent transactions`;
            rows("[data-best-sellers]", data.best_sellers, (p, row, index) => {
                row.classList.add("best-seller-row");
                const rank = cell(row, "span", String(index + 1)); rank.className = "seller-rank";
                const product = document.createElement("div"); product.className = "seller-product";
                cell(product, "strong", p.product_name); cell(product, "small", p.category_name || "Uncategorized"); row.append(product);
                const stats = document.createElement("div"); stats.className = "seller-stats";
                cell(stats, "span", `${Number(p.quantity_sold).toLocaleString("en-PH")} sold`).className = "seller-quantity";
                cell(stats, "strong", money(p.sales_amount)).className = "seller-sales"; row.append(stats);
            }, "No completed sales in this period.");
            rows("[data-inventory-activity]", data.inventory_activity, (a, row) => {
                row.classList.add("inventory-activity-row");
                const main = document.createElement("div"); main.className = "activity-main";
                cell(main, "strong", a.product_name || "Deleted product");
                const label = String(a.action_type || "adjustment").toLowerCase().replaceAll("_", " ");
                const movement = cell(main, "span", label.replace(/\b\w/g, character => character.toUpperCase()));
                movement.className = `movement-badge movement-${String(a.action_type || "adjustment").toLowerCase().replaceAll("_", "-")}`;
                const when = cell(main, "small", date(a.created_at)); when.className = "activity-date"; row.append(main);
                const change = document.createElement("div"); change.className = "activity-change";
                cell(change, "strong", `${a.action_type === "stock_out" ? "−" : a.action_type === "stock_in" ? "+" : ""}${a.quantity} changed`).className = `activity-quantity ${a.action_type === "stock_in" ? "is-in" : a.action_type === "stock_out" ? "is-out" : ""}`;
                const balance = cell(change, "span", `${a.previous_stock} → ${a.new_stock} stock`); balance.className = "activity-balance"; row.append(change);
            }, "No inventory activity yet.");
            rows("[data-dashboard-notifications]", data.notifications, (n, row) => {
                row.classList.add("dashboard-notification-row");
                const indicator = document.createElement("span"); indicator.className = `notification-indicator${Number(n.is_read) ? " is-read" : ""}`;
                indicator.setAttribute("aria-hidden", "true"); const icon = document.createElement("i"); icon.className = "fa-regular fa-bell"; indicator.append(icon); row.append(indicator);
                const content = document.createElement("div"); content.className = "notification-content";
                cell(content, "strong", n.title || "Store notification"); cell(content, "span", n.message || "");
                const when = cell(content, "small", n.created_at ? date(n.created_at) : ""); when.className = "notification-date"; row.append(content);
            }, "No recent notifications.");
        } catch (error) { console.error("Dashboard loading error:", error); }
    }
    load();
})();
