document.addEventListener("DOMContentLoaded", async function () {
    const body = document.getElementById("inventoryTableBody");
    const search = document.getElementById("inventorySearch");
    const category = document.getElementById("inventoryCategory");
    const empty = document.getElementById("inventoryEmpty");
    const count = document.getElementById("inventoryCount");

    let products = [];
    const staffApiFetch = window.sindayStaffApiFetch;

    document.querySelector("[data-today]").textContent =
        new Intl.DateTimeFormat("en-PH", {
            weekday: "short",
            year: "numeric",
            month: "short",
            day: "numeric"
        }).format(new Date());

    function formatCurrency(amount) {
        return new Intl.NumberFormat("en-PH", {
            style: "currency",
            currency: "PHP"
        }).format(Number(amount) || 0);
    }

    function getStatus(stock) {
        if (stock <= 50) {
            return { label: "Low stock", className: "lowstock" };
        }

        if (stock >= 200) {
            return { label: "High", className: "highstock" };
        }

        return { label: "Normal", className: "" };
    }

    async function loadInventory() {
        try {
            const response = await staffApiFetch("/api/staff/inventory");

            const data = await response.json();

            if (response.status === 401) {
                window.location.href = "login.html";
                return;
            }

            if (!response.ok || !data.success) {
                throw new Error(
                    data.detail || data.message || "Unable to load inventory."
                );
            }

            products = (Array.isArray(data.products) ? data.products : [])
                .map(product => ({
                    ...product,
                    category: product.category_name || "Uncategorized",
                    stock: product.stock_quantity,
                    price: product.selling_price
                }));

            const categories = [
                ...new Set(products.map(product => product.category))
            ].sort((left, right) => left.localeCompare(right));

            category.replaceChildren(new Option("All categories", ""));
            categories.forEach(name => category.add(new Option(name, name)));

            renderInventory();
        } catch (error) {
            console.error("Inventory loading error:", error);
            body.replaceChildren();
            count.textContent = "0 products";
            empty.hidden = false;
            empty.textContent =
                "Unable to load inventory. Please reload the page.";
        }
    }

    function renderInventory() {
        const query = search.value.trim().toLowerCase();
        const chosenCategory = category.value;

        const filtered = products.filter(product => {
            const matchesSearch =
                `${product.product_name} ${product.category} ${product.product_code || ""}`
                    .toLowerCase()
                    .includes(query);
            const matchesCategory =
                !chosenCategory || product.category === chosenCategory;

            return matchesSearch && matchesCategory;
        });

        body.replaceChildren();

        filtered.forEach(product => {
            const stock = Number(product.stock) || 0;
            const status = getStatus(stock);
            const row = document.createElement("tr");
            const values = [
                product.product_name,
                product.category || "Uncategorized",
                formatCurrency(product.price),
                `${stock} ${product.unit || "units"}`
            ];

            values.forEach(value => {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.appendChild(cell);
            });

            const statusCell = document.createElement("td");
            const badge = document.createElement("span");
            badge.className = `status-badge ${status.className}`.trim();
            badge.textContent = status.label;
            statusCell.appendChild(badge);
            row.appendChild(statusCell);
            body.appendChild(row);
        });

        count.textContent =
            `${filtered.length} product${filtered.length === 1 ? "" : "s"}`;
        empty.hidden = filtered.length > 0;

        if (!filtered.length) {
            empty.textContent = products.length
                ? "No products match your search."
                : "No inventory products are available yet.";
        }
    }

    search.addEventListener("input", renderInventory);
    category.addEventListener("change", renderInventory);
    document.getElementById("inventoryFilters")
        .addEventListener("submit", event => event.preventDefault());

    await loadInventory();
});
