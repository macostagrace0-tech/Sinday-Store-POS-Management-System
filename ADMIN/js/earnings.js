
(() => {
    const chart = document.querySelector(".earnings-chart-svg");

    if (!chart) return;

    const API_URL = "../../admin_earnings.php";

    const periodButtons = [...document.querySelectorAll(".period-button")];
    const customRange = document.querySelector(".custom-range");
    const startInput = document.querySelector("[data-range-start]");
    const endInput = document.querySelector("[data-range-end]");
    const monthSelect = document.querySelector(".earnings-controls .month");

    const currency = new Intl.NumberFormat("en-PH", {
        style: "currency",
        currency: "PHP"
    });

    function formatCurrency(amount) {
        return currency.format(Number(amount) || 0);
    }

    function localDateKey(date) {
        const year = date.getFullYear();
        const month = String(date.getMonth() + 1).padStart(2, "0");
        const day = String(date.getDate()).padStart(2, "0");

        return `${year}-${month}-${day}`;
    }

    function setupMonthSelect() {
        if (!monthSelect) return;

        const now = new Date();
        const currentMonth = localDateKey(now).slice(0, 7);

        monthSelect.replaceChildren();

        for (let i = 0; i < 12; i++) {
            const date = new Date(now.getFullYear(), now.getMonth() - i, 1);
            const value = localDateKey(date).slice(0, 7);

            const option = document.createElement("option");
            option.value = value;
            option.textContent = new Intl.DateTimeFormat("en-PH", {
                month: "long",
                year: "numeric"
            }).format(date);

            monthSelect.append(option);
        }

        monthSelect.value = currentMonth;
    }

    function updateSummary(summary) {
        const kpis = document.querySelectorAll(".earning-kpi");

        const values = [
            summary.today_earnings,
            summary.weekly_earnings,
            summary.monthly_earnings,
            summary.total_transactions
        ];

        kpis.forEach((kpi, index) => {
            const output = kpi.querySelector(".big");
            const delta = kpi.querySelector(".delta");

            if (output) {
                output.textContent = index === 3
                    ? Number(values[index]).toLocaleString("en-PH")
                    : formatCurrency(values[index]);
            }

            if (delta) {
                delta.textContent = index === 3
                    ? "Completed transactions this month"
                    : "Based on completed sales";
                delta.classList.add("neutral");
            }
        });

        const breakdownTotal = document.querySelector(".breakdown-total b");

        if (breakdownTotal) {
            breakdownTotal.textContent = formatCurrency(summary.monthly_earnings);
        }
    }

    function updateCategories(categories) {
        const categoryList = document.querySelector(".category-list");
        const periodLabel = document.querySelector(".breakdown-period");

        if (!categoryList) return;

        categoryList.replaceChildren();

        const total = categories.reduce(
            (sum, item) => sum + Number(item.revenue),
            0
        );

        if (periodLabel) {
            periodLabel.textContent = "Selected month";
        }

        if (!categories.length) {
            categoryList.textContent = "No completed sales for this month.";
            return;
        }

        categories.forEach(item => {
            const revenue = Number(item.revenue) || 0;
            const percentage = total > 0 ? revenue / total * 100 : 0;

            const row = document.createElement("div");
            row.className = "category-row";

            row.innerHTML = `
                <div class="category-meta">
                    <span></span>
                    <b><span></span> <small></small></b>
                </div>
                <div class="progress-track">
                    <span></span>
                </div>
            `;

            row.querySelector(".category-meta > span").textContent =
                item.category;

            row.querySelector(".category-meta b > span").textContent =
                formatCurrency(revenue);

            row.querySelector(".category-meta small").textContent =
                `${percentage.toFixed(1)}%`;

            row.querySelector(".progress-track > span").style.width =
                `${percentage}%`;

            categoryList.append(row);
        });
    }

    function updateProducts(products) {
        const productsList = document.querySelector(".product-list");

        if (!productsList) return;

        productsList.replaceChildren();

        if (!products.length) {
            productsList.textContent = "No products sold this month.";
            return;
        }

        products.forEach(product => {
            const item = document.createElement("article");
            item.className = "product-item";

            item.innerHTML = `
                <span class="product-image">
                    <i class="fa-solid fa-box"></i>
                </span>
                <span class="product-info">
                    <b></b>
                    <small></small>
                </span>
                <b class="product-revenue"></b>
            `;

            item.querySelector(".product-info b").textContent =
                product.product_name;

            item.querySelector(".product-info small").textContent =
                `${Number(product.quantity_sold)} units sold`;

            item.querySelector(".product-revenue").textContent =
                formatCurrency(product.revenue);

            productsList.append(item);
        });
    }

    function updateRecentSales(sales) {
        const recentBody = document.querySelector(".recent-table tbody");

        if (!recentBody) return;

        recentBody.replaceChildren();

        sales.forEach(sale => {
            const row = document.createElement("tr");

            const date = new Date(
                sale.sale_date.replace(" ", "T")
            );

            const dateText = Number.isNaN(date.getTime())
                ? sale.sale_date
                : date.toLocaleDateString("en-PH", {
                    month: "short",
                    day: "numeric",
                    year: "numeric"
                });

            const values = [
                dateText,
                sale.receipt_number,
                sale.cashier || "Cashier",
                formatCurrency(sale.total_amount)
            ];

            values.forEach(value => {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.append(cell);
            });

            recentBody.append(row);
        });

        const note = document.querySelector(".recent-panel .panel-note");

        if (note) {
            note.textContent = `${sales.length} recent completed transaction${sales.length === 1 ? "" : "s"}`;
        }

        if (!sales.length) {
            const row = document.createElement("tr");
            const cell = document.createElement("td");

            cell.colSpan = 4;
            cell.textContent = "No completed transactions yet.";

            row.append(cell);
            recentBody.append(row);
        }
    }

    function drawChart(chartData) {
        const plot = {
            left: 48,
            top: 16,
            width: 820,
            height: 194
        };

        const grid = chart.querySelector("[data-grid]");
        const area = chart.querySelector("[data-area]");
        const line = chart.querySelector("[data-line]");
        const pointsGroup = chart.querySelector("[data-points]");
        const labelsGroup = chart.querySelector("[data-x-labels]");

        const data = chartData.map(item => ({
            date: item.sale_day,
            amount: Number(item.daily_sales) || 0
        }));

        if (!data.length) {
            data.push({
                date: null,
                amount: 0
            });
        }

        const labels = data.map(item => {
            if (!item.date) return "No sales";

            const date = new Date(`${item.date}T12:00:00`);

            return date.toLocaleDateString("en-PH", {
                month: "short",
                day: "numeric"
            });
        });

        const amounts = data.map(item => item.amount);
        const max = Math.max(...amounts, 1);

        const x = index =>
            plot.left +
            plot.width * index / Math.max(labels.length - 1, 1);

        const y = amount =>
            plot.top + plot.height * (1 - amount / max);

        const points = amounts.map((amount, index) => [
            x(index),
            y(amount)
        ]);

        const linePath = points.map(([px, py], index) =>
            `${index ? "L" : "M"} ${px} ${py}`
        ).join(" ");

        const areaPath =
            `${linePath} L ${points[points.length - 1][0]} ${plot.top + plot.height}` +
            ` L ${points[0][0]} ${plot.top + plot.height} Z`;

        line.setAttribute("d", linePath);
        area.setAttribute("d", areaPath);

        grid.replaceChildren();

        for (let i = 0; i < 4; i++) {
            const yPosition = plot.top + plot.height * i / 3;
            const amount = max * (1 - i / 3);

            const gridLine = document.createElementNS(
                "http://www.w3.org/2000/svg",
                "line"
            );

            gridLine.setAttribute("x1", plot.left);
            gridLine.setAttribute("x2", plot.left + plot.width);
            gridLine.setAttribute("y1", yPosition);
            gridLine.setAttribute("y2", yPosition);

            grid.append(gridLine);
        }

        pointsGroup.replaceChildren();

        points.forEach(([px, py], index) => {
            const circle = document.createElementNS(
                "http://www.w3.org/2000/svg",
                "circle"
            );

            circle.setAttribute("cx", px);
            circle.setAttribute("cy", py);
            circle.setAttribute("r", "4");

            const title = document.createElementNS(
                "http://www.w3.org/2000/svg",
                "title"
            );

            title.textContent =
                `${labels[index]}: ${formatCurrency(amounts[index])}`;

            circle.append(title);
            pointsGroup.append(circle);
        });

        labelsGroup.replaceChildren();

        labels.forEach((label, index) => {
            const text = document.createElementNS(
                "http://www.w3.org/2000/svg",
                "text"
            );

            text.setAttribute("x", x(index));
            text.setAttribute("y", "266");
            text.setAttribute("text-anchor", "middle");
            text.textContent = label;

            labelsGroup.append(text);
        });

        chart.setAttribute(
            "aria-label",
            "Chart showing actual completed sales from the database."
        );
    }

    let currentPeriod = "month";

    async function loadEarnings(period = currentPeriod) {
        currentPeriod = period;

        const params = new URLSearchParams();

        params.set("period", period);

        if (monthSelect && monthSelect.value) {
            params.set("month", monthSelect.value);
        }

        if (period === "custom") {
            if (!startInput.value || !endInput.value) return;

            if (startInput.value > endInput.value) {
                alert("The end date must be the same as or later than the start date.");
                return;
            }

            params.set("start", startInput.value);
            params.set("end", endInput.value);
        }

        try {
            const response = await fetch(`${API_URL}?${params.toString()}`, {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json"
                }
            });

            const result = await response.json();

            if (!response.ok || !result.success) {
                throw new Error(result.message || "Unable to load earnings.");
            }

            updateSummary(result.summary);
            updateCategories(result.categories);
            updateProducts(result.top_products);
            updateRecentSales(result.recent_sales);
            drawChart(result.chart_data);

        } catch (error) {
            console.error("Earnings loading error:", error);
            alert("Unable to load earnings data. Please check your Admin login and try again.");
        }
    }

    function setPeriod(period) {
        periodButtons.forEach(button => {
            const active = button.dataset.period === period;

            button.classList.toggle("active", active);
            button.setAttribute("aria-pressed", String(active));
        });

        if (customRange) {
            customRange.hidden = period !== "custom";
        }

        loadEarnings(period);
    }

    setupMonthSelect();

    const today = localDateKey(new Date());

    if (startInput) startInput.value = today;
    if (endInput) endInput.value = today;

    periodButtons.forEach(button => {
        button.addEventListener("click", () => {
            setPeriod(button.dataset.period);
        });
    });

    if (monthSelect) {
        monthSelect.addEventListener("change", () => {
            loadEarnings(currentPeriod);
        });
    }

    if (startInput) {
        startInput.addEventListener("change", () => {
            if (currentPeriod === "custom") loadEarnings("custom");
        });
    }

    if (endInput) {
        endInput.addEventListener("change", () => {
            if (currentPeriod === "custom") loadEarnings("custom");
        });
    }

    document.querySelector(".earnings-controls .calendar")
        ?.addEventListener("click", () => setPeriod("custom"));

    setPeriod("month");
})();
