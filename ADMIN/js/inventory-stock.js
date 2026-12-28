(() => {
    const stockButton = document.getElementById("stockInButton");
    const historyButton = document.getElementById("stockHistoryButton");
    const stockDialog = document.getElementById("stockInDialog");
    const historyDialog = document.getElementById("stockHistoryDialog");
    const stockForm = document.getElementById("stockInForm");
    if (!stockButton || !historyButton || !stockDialog || !historyDialog || !stockForm) return;

    const productSelect = document.getElementById("stockProduct");
    const currentDisplay = document.getElementById("stockCurrent");
    const quantityInput = document.getElementById("stockQuantity");
    const costInput = document.getElementById("stockUnitCost");
    const totalDisplay = document.getElementById("stockTotalCost");
    const newDisplay = document.getElementById("stockNewStock");
    const submitButton = document.getElementById("stockInSubmit");
    const rows = document.getElementById("stockHistoryRows");
    const empty = document.getElementById("stockHistoryEmpty");
    const feedback = document.getElementById("inventoryFeedback");
    let products = [];
    let requestToken = "";

    fetch("../../check_admin_session.php", { credentials: "same-origin" })
        .then(response => response.json())
        .then(session => {
            if (session.session_exists && session.role === "admin") {
                stockButton.hidden = false;
                historyButton.hidden = false;
            }
        })
        .catch(() => {});

    const money = value => "₱" + Number(value || 0).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const escapeHTML = value => String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" })[char]);
    const showMessage = (message, error = false) => {
        feedback.hidden = false; feedback.textContent = message; feedback.style.color = error ? "#c0392b" : "#28784e";
    };

    async function loadProducts() {
        const response = await fetch("../../admin_stock_action.php?action=products", { credentials: "same-origin" });
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.message || "Unable to load products.");
        products = data.products || [];
        const options = products.map(product => `<option value="${escapeHTML(product.product_id)}">${escapeHTML(product.product_name)}</option>`).join("");
        productSelect.innerHTML = '<option value="">Select product</option>' + options;
        document.getElementById("historyProduct").innerHTML = '<option value="">All products</option>' + options;
    }

    function updateCalculation() {
        const product = products.find(item => String(item.product_id) === productSelect.value);
        const current = product ? Number(product.stock_quantity) : null;
        const quantity = Number(quantityInput.value);
        if (product && !costInput.value) costInput.value = Number(product.cost_price).toFixed(2);
        const cost = Number(costInput.value);
        currentDisplay.textContent = product ? `${current} ${product.unit || "units"}` : "—";
        newDisplay.textContent = product && Number.isFinite(quantity) && quantity > 0 ? `${current + quantity} ${product.unit || "units"}` : "—";
        totalDisplay.textContent = money(quantity > 0 && cost >= 0 ? quantity * cost : 0);
    }

    stockButton.addEventListener("click", async () => {
        try {
            await loadProducts();
            stockForm.reset();
            const today = new Date();
            document.getElementById("stockPurchaseDate").value = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
            requestToken = crypto.randomUUID().replaceAll("-", "").toLowerCase();
            stockDialog.showModal();
            updateCalculation();
        } catch (error) { showMessage(error.message, true); }
    });
    productSelect.addEventListener("change", () => { costInput.value = ""; updateCalculation(); });
    quantityInput.addEventListener("input", updateCalculation);
    costInput.addEventListener("input", updateCalculation);
    document.querySelectorAll("[data-stock-close]").forEach(button => button.addEventListener("click", () => stockDialog.close()));
    document.querySelector("[data-history-close]").addEventListener("click", () => historyDialog.close());

    stockForm.addEventListener("submit", async event => {
        event.preventDefault();
        submitButton.disabled = true;
        try {
            const body = new FormData(stockForm);
            body.append("action", "stock_in");
            body.append("request_token", requestToken);
            const response = await fetch("../../admin_stock_action.php", { method: "POST", body, credentials: "same-origin" });
            const result = await response.json();
            if (!response.ok || !result.success) throw new Error(result.message || "Stock-in failed.");
            stockDialog.close();
            showMessage(`${result.message} Total cost: ${money(result.total_cost)}.`);
            document.dispatchEvent(new CustomEvent("inventory-stock-updated"));
            await loadProducts();
        } catch (error) { showMessage(error.message, true); }
        finally { submitButton.disabled = false; }
    });

    async function loadHistory() {
        const params = new URLSearchParams();
        const productId = document.getElementById("historyProduct").value;
        const from = document.getElementById("historyFrom").value;
        const to = document.getElementById("historyTo").value;
        const movement = document.getElementById("historyMovement").value;
        if (productId) params.set("product_id", productId);
        if (from) params.set("from", from);
        if (to) params.set("to", to);
        if (movement) params.set("movement_type", movement);
        params.set("action", "history");
        const response = await fetch(`../../admin_stock_action.php?${params}`, { credentials: "same-origin" });
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.message || "Unable to load stock history.");
        const records = data.records || [];
        rows.innerHTML = records.map(record => {
            const label = { stock_in: "Stock in", stock_out: "Stock out", adjustment: "Adjustment" }[record.action_type] || record.action_type;
            const sign = record.action_type === "stock_in" ? "+" : record.action_type === "stock_out" ? "−" : "";
            const badgeClass = record.action_type === "stock_in" ? "history-movement-in" : record.action_type === "stock_out" ? "history-movement-out" : "history-movement-adjustment";
            const quantityClass = record.action_type === "stock_in" ? "history-quantity-in" : record.action_type === "stock_out" ? "history-quantity-out" : "";
            return `<tr><td>${escapeHTML(record.created_at)}</td><td>${escapeHTML(record.product_name)}</td><td><span class="history-movement-badge ${badgeClass}">${escapeHTML(label)}</span></td><td class="${quantityClass}">${sign}${escapeHTML(record.quantity)}</td><td>${escapeHTML(record.previous_stock)}</td><td>${escapeHTML(record.new_stock)}</td><td>${record.unit_cost == null ? "—" : money(record.unit_cost)}</td><td>${record.total_cost == null ? "—" : money(record.total_cost)}</td><td>${escapeHTML(record.supplier_name || "—")}</td><td>${escapeHTML(record.contact_person || "—")}</td><td>${escapeHTML(record.contact_number || "—")}</td><td>${escapeHTML(record.reference_number || "—")}</td><td>${escapeHTML(record.recorded_by || "—")}</td></tr>`;
        }).join("");
        empty.hidden = (data.records || []).length > 0;
        document.getElementById("historyRecordCount").textContent = `${records.length}${records.length === 500 ? "+" : ""} ${records.length === 1 ? "record" : "records"}`;
    }

    historyButton.addEventListener("click", async () => {
        try { await loadProducts(); await loadHistory(); historyDialog.showModal(); }
        catch (error) { showMessage(error.message, true); }
    });
    document.getElementById("historySearch").addEventListener("click", () => loadHistory().catch(error => showMessage(error.message, true)));
    document.getElementById("historyReset").addEventListener("click", () => {
        document.getElementById("historyProduct").value = "";
        document.getElementById("historyFrom").value = "";
        document.getElementById("historyTo").value = "";
        document.getElementById("historyMovement").value = "";
        loadHistory().catch(error => showMessage(error.message, true));
    });
    document.addEventListener("inventory-stock-updated", () => document.dispatchEvent(new Event("inventory-reload")));
})();
