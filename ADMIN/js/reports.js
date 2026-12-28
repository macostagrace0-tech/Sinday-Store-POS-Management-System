
document.addEventListener("DOMContentLoaded", () => {

    // ==========================================
    // ELEMENTS
    // ==========================================

    const form = document.getElementById("reportFilters");
    const reportType = document.getElementById("reportType");
    const startDate = document.getElementById("startDate");
    const endDate = document.getElementById("endDate");
    const categorySelect = document.getElementById("categoryFilter");
    const productSearch = document.getElementById("productSearch");

    const salesTable = document.querySelector("#salesTable tbody");
    const inventoryTable = document.querySelector("#inventoryTable tbody");
    const bestSellingTable = document.querySelector("#bestSellingTable tbody");

    if (!form || !reportType || !startDate || !endDate ||
        !categorySelect || !productSearch) {
        console.error("Reports page elements could not be found.");
        return;
    }

    let currentReportType = "sales";
    let requestNumber = 0;

    // ==========================================
    // DEFAULT DATE
    // ==========================================

    function getLocalDate() {
        const today = new Date();

        return [
            today.getFullYear(),
            String(today.getMonth() + 1).padStart(2, "0"),
            String(today.getDate()).padStart(2, "0")
        ].join("-");
    }

    const now = new Date();
    const today = getLocalDate();
    startDate.value = [
        now.getFullYear(),
        String(now.getMonth() + 1).padStart(2, "0"),
        "01"
    ].join("-");
    endDate.value = today;

    // ==========================================
    // FORMATTERS
    // ==========================================

    function formatCurrency(amount) {
        return new Intl.NumberFormat("en-PH", {
            style: "currency",
            currency: "PHP",
            minimumFractionDigits: 2
        }).format(Number(amount) || 0);
    }

    function formatNumber(number) {
        return Number(number || 0).toLocaleString("en-PH");
    }

    function formatDate(dateString) {
        if (!dateString) return "—";

        const date = new Date(`${dateString.substring(0, 10)}T12:00:00`);

        if (Number.isNaN(date.getTime())) return dateString;

        return date.toLocaleDateString("en-PH", {
            year: "numeric",
            month: "short",
            day: "numeric"
        });
    }

    function formatDateTime(dateString) {
        if (!dateString) return "—";

        const date = new Date(dateString.replace(" ", "T"));

        if (Number.isNaN(date.getTime())) return dateString;

        return date.toLocaleString("en-PH", {
            year: "numeric",
            month: "short",
            day: "numeric",
            hour: "numeric",
            minute: "2-digit"
        });
    }

    // ==========================================
    // TABLE HELPERS
    // ==========================================

    function createCell(value, className = "") {
        const cell = document.createElement("td");
        cell.textContent = value ?? "—";

        if (className) cell.className = className;

        return cell;
    }

    function createStatusCell(status, className) {
        const cell = document.createElement("td");
        const badge = document.createElement("span");

        badge.className = `status ${className}`;
        badge.textContent = status;

        cell.appendChild(badge);

        return cell;
    }

    function showEmptyRow(tableBody, columnCount, message) {
        if (!tableBody) return;

        tableBody.replaceChildren();

        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = columnCount;
        cell.textContent = message;
        cell.style.textAlign = "center";
        cell.style.padding = "25px";

        row.appendChild(cell);
        tableBody.appendChild(row);
    }

    // ==========================================
    // API REQUEST
    // ==========================================

    async function fetchReport(type) {

        const thisRequest = ++requestNumber;

        const params = new URLSearchParams({
            type,
            start_date: startDate.value,
            end_date: endDate.value,
            category: categorySelect.value,
            search: productSearch.value.trim()
        });

        try {
            const response = await fetch(
                `../../admin_reports.php?${params.toString()}`,
                {
                    method: "GET",
                    credentials: "same-origin",
                    headers: {
                        "Accept": "application/json"
                    }
                }
            );

            const data = await response.json();

            if (!response.ok || !data.success) {
                throw new Error(data.message || "Unable to generate report.");
            }

            if (thisRequest !== requestNumber) return null;

            return data;

        } catch (error) {
            if (thisRequest === requestNumber) {
                console.error("Reports API error:", error);
                showReportStatus(error.message, true);
            }

            return null;
        }
    }

    // ==========================================
    // REPORT STATUS
    // ==========================================

    function showReportStatus(message, isError = false) {
        const status = document.getElementById("reportStatus");

        if (!status) return;

        status.textContent = message;
        status.hidden = false;
        status.style.color = isError ? "#dc3545" : "";
    }

    // ==========================================
    // SALES SUMMARY
    // ==========================================

    function updateSalesSummary(summary) {

        const cards = document.querySelectorAll(
            '.summary-grid[data-report-view="sales"] .summary-card'
        );

        const values = [
            formatCurrency(summary.total_sales),
            formatCurrency(summary.total_earnings),
            formatNumber(summary.items_sold),
            formatNumber(summary.total_transactions)
        ];

        cards.forEach((card, index) => {
            const output = card.querySelector("strong");

            if (output && values[index] !== undefined) {
                output.textContent = values[index];
            }
        });
    }

    // ==========================================
    // INVENTORY SUMMARY
    // ==========================================

    function updateInventorySummary(summary) {

        const cards = document.querySelectorAll(
            '.summary-grid[data-report-view="inventory"] .summary-card'
        );

        const values = [
            formatNumber(summary.total_products),
            formatNumber(summary.low_stock_products),
            formatNumber(summary.total_stock_units),
            formatCurrency(summary.inventory_cost_value)
        ];

        cards.forEach((card, index) => {
            const output = card.querySelector("strong");

            if (output && values[index] !== undefined) {
                output.textContent = values[index];
            }
        });
    }

    // ==========================================
    // SALES TABLE
    // ==========================================

    function renderSalesTable(sales) {

        if (!salesTable) return;

        salesTable.replaceChildren();

        if (!sales.length) {
            showEmptyRow(
                salesTable,
                7,
                "No sales transactions found for this report."
            );

            updateResultCount(0);
            return;
        }

        sales.forEach(sale => {

            const row = document.createElement("tr");

            row.dataset.date = sale.sale_date
                ? sale.sale_date.substring(0, 10)
                : "";

            row.dataset.category = sale.categories || "";

            row.append(
                createCell(sale.receipt_number),
                createCell(formatDateTime(sale.sale_date)),
                createCell(sale.cashier),
                createCell(sale.products || "—"),
                createCell(formatNumber(sale.items_sold), "numeric"),
                createCell(formatCurrency(sale.total_amount), "numeric"),
                createStatusCell("Completed", "completed")
            );

            salesTable.appendChild(row);
        });

        updateResultCount(sales.length);
    }

    // ==========================================
    // SALES BY CATEGORY
    // ==========================================

    function renderCategoryReport(categories) {

        const categoryList = document.querySelector(
            ".category-panel .category-list"
        );

        if (!categoryList) return;

        categoryList.replaceChildren();

        const totalRevenue = categories.reduce(
            (sum, item) => sum + Number(item.revenue || 0),
            0
        );

        if (!categories.length) {
            const message = document.createElement("p");
            message.textContent = "No category sales available.";
            categoryList.appendChild(message);
            return;
        }

        categories.forEach(item => {

            const revenue = Number(item.revenue) || 0;

            const percentage = totalRevenue > 0
                ? (revenue / totalRevenue) * 100
                : 0;

            const row = document.createElement("div");
            row.className = "category-row";

            const meta = document.createElement("div");
            meta.className = "category-meta";

            const name = document.createElement("span");
            name.textContent = item.category;

            const amount = document.createElement("strong");

            const amountText = document.createElement("span");
            amountText.textContent = formatCurrency(revenue);

            const percent = document.createElement("small");
            percent.textContent = `${percentage.toFixed(1)}%`;

            amount.append(amountText, percent);
            meta.append(name, amount);

            const track = document.createElement("div");
            track.className = "progress-track";

            const bar = document.createElement("span");
            bar.style.width = `${percentage}%`;

            track.appendChild(bar);
            row.append(meta, track);

            categoryList.appendChild(row);
        });
    }

    // ==========================================
    // SALES PERFORMANCE CHART
    // ==========================================

    function renderSalesChart(chartData) {

        const svg = document.querySelector(".sales-chart");

        if (!svg) return;

        const area = svg.querySelector(".chart-area");
        const salesLine = svg.querySelector(".sales-line");
        const earningsLine = svg.querySelector(".earnings-line");
        const transactionsLine = svg.querySelector(".transactions-line");
        const axisDates = svg.querySelector(".chart-dates");
        const pointGroup = svg.querySelector(".chart-points");

        const periodLabel = document.querySelector(".period-label");
        const chartDescription = svg.querySelector("#chart-description");

        // Update chart date range.
        if (periodLabel) {
            const firstDate = chartData.length
                ? chartData[0].sale_day
                : startDate.value;

            const lastDate = chartData.length
                ? chartData[chartData.length - 1].sale_day
                : endDate.value;

            periodLabel.innerHTML =
                `<i class="fa-regular fa-calendar" aria-hidden="true"></i> ` +
                `${formatDate(firstDate)} – ${formatDate(lastDate)}`;
        }

        if (!chartData || !chartData.length) {

            if (area) area.setAttribute("d", "");
            if (salesLine) salesLine.setAttribute("points", "");
            if (earningsLine) earningsLine.setAttribute("points", "");
            if (transactionsLine) transactionsLine.setAttribute("points", "");

            axisDates?.replaceChildren();
            pointGroup?.replaceChildren();

            if (chartDescription) {
                chartDescription.textContent = "No sales data available.";
            }

            return;
        }

        const plot = {
            left: 82,
            right: 742,
            top: 42,
            bottom: 244
        };

        // Use a readable scale based on actual values.
        const maxAmount = Math.max(
            ...chartData.map(item =>
                Math.max(
                    Number(item.daily_sales) || 0,
                    Number(item.daily_earnings) || 0
                )
            ),
            1
        );

        const maxTransactions = Math.max(
            ...chartData.map(item => Number(item.transactions) || 0),
            1
        );

        const amountScale = maxAmount * 1.2;
        const transactionScale = maxTransactions * 1.2;

        const x = index =>
            chartData.length === 1
                ? (plot.left + plot.right) / 2
                : plot.left +
                  ((plot.right - plot.left) * index) /
                  (chartData.length - 1);

        const yAmount = value =>
            plot.bottom -
            ((plot.bottom - plot.top) * value) / amountScale;

        const yTransactions = value =>
            plot.bottom -
            ((plot.bottom - plot.top) * value) / transactionScale;

        const makePoints = (key, yFunction) =>
            chartData.map((item, index) =>
                `${x(index)},${yFunction(Number(item[key]) || 0)}`
            ).join(" ");

        const salesPoints = chartData.map((item, index) => ({
            x: x(index),
            y: yAmount(Number(item.daily_sales) || 0)
        }));

        // Sales area.
        if (area) {

            const line = salesPoints.map((point, index) =>
                `${index === 0 ? "M" : "L"} ${point.x} ${point.y}`
            ).join(" ");

            area.setAttribute(
                "d",
                `${line} L ${salesPoints[salesPoints.length - 1].x} ${plot.bottom} L ${salesPoints[0].x} ${plot.bottom} Z`
            );
        }

        // Sales line.
        if (salesLine) {
            salesLine.setAttribute(
                "points",
                makePoints("daily_sales", yAmount)
            );
        }

        // Earnings line.
        if (earningsLine) {
            earningsLine.setAttribute(
                "points",
                makePoints("daily_earnings", yAmount)
            );
        }

        // Transactions line.
        if (transactionsLine) {
            transactionsLine.setAttribute(
                "points",
                makePoints("transactions", yTransactions)
            );
        }

        // Update chart date labels.
        if (axisDates) {

            axisDates.replaceChildren();

            chartData.forEach((item, index) => {

                const label = document.createElementNS(
                    "http://www.w3.org/2000/svg",
                    "text"
                );

                label.setAttribute("x", String(x(index)));
                label.setAttribute("y", "276");
                label.setAttribute("text-anchor", "middle");

                label.textContent = formatDate(item.sale_day)
                    .replace(/, \d{4}$/, "");

                axisDates.appendChild(label);
            });
        }

        // Update sales chart points and tooltips.
        if (pointGroup) {

            pointGroup.replaceChildren();

            chartData.forEach((item, index) => {

                const point = document.createElementNS(
                    "http://www.w3.org/2000/svg",
                    "circle"
                );

                point.setAttribute("cx", String(x(index)));
                point.setAttribute(
                    "cy",
                    String(yAmount(Number(item.daily_sales) || 0))
                );
                point.setAttribute("r", "4");

                const title = document.createElementNS(
                    "http://www.w3.org/2000/svg",
                    "title"
                );

                title.textContent =
                    `${formatDate(item.sale_day)} | Sales: ${formatCurrency(item.daily_sales)} | Earnings: ${formatCurrency(item.daily_earnings)} | Transactions: ${item.transactions}`;

                point.appendChild(title);
                pointGroup.appendChild(point);
            });
        }

        // Update chart axis labels to match actual data.
        const axisLabels = svg.querySelector(".chart-axis-labels");

        if (axisLabels) {

            const labels = axisLabels.querySelectorAll("text");

            const steps = 4;

            for (let i = 0; i <= steps; i++) {
                const value = amountScale * (steps - i) / steps;
                const label = labels[i];

                if (label) {
                    label.textContent = `₱${formatNumber(Math.round(value))}`;
                }
            }
        }

        if (chartDescription) {
            chartDescription.textContent =
                "Daily sales, earnings, and transaction activity from database records.";
        }
    }

    // ==========================================
    // INVENTORY TABLE
    // ==========================================

    function renderInventoryTable(products) {

        if (!inventoryTable) return;

        inventoryTable.replaceChildren();

        if (!products.length) {
            showEmptyRow(inventoryTable, 5, "No inventory products found.");
            updateInventoryCount(0);
            return;
        }

        products.forEach(product => {

            const row = document.createElement("tr");

            row.dataset.category = product.category || "";

            const stock = Number(product.stock_quantity) || 0;
            const lowStockLimit = 50;
            const status = stock <= lowStockLimit
                ? { label: "Low stock", className: "pending" }
                : stock >= 200
                    ? { label: "High", className: "completed" }
                    : { label: "Normal", className: "completed" };

            row.append(
                createCell(product.product_name),
                createCell(product.category),
                createCell(`${formatNumber(stock)} ${product.unit || "pcs"}`),
                createCell(formatNumber(lowStockLimit)),
                createStatusCell(
                    status.label,
                    status.className
                )
            );

            inventoryTable.appendChild(row);
        });

        updateInventoryCount(products.length);
    }

    function updateInventoryCount(count) {
        const output = document.getElementById("inventoryCount");

        if (output) {
            output.textContent =
                `${count} product${count === 1 ? "" : "s"}`;
        }
    }

    // ==========================================
    // BEST-SELLING TABLE
    // ==========================================

    function renderBestSellingTable(products) {

        if (!bestSellingTable) return;

        bestSellingTable.replaceChildren();

        if (!products.length) {
            showEmptyRow(
                bestSellingTable,
                5,
                "No best-selling products found for this date range."
            );
            return;
        }

        products.forEach((product, index) => {

            const row = document.createElement("tr");

            row.dataset.category = product.category || "";

            let performance = "Regular";

            if (index === 0) {
                performance = "Top seller";
            } else if (index <= 2) {
                performance = "High performer";
            }

            row.append(
                createCell(product.product_name),
                createCell(product.category),
                createCell(formatNumber(product.units_sold), "numeric"),
                createCell(formatCurrency(product.revenue), "numeric"),
                createCell(performance)
            );

            bestSellingTable.appendChild(row);
        });
    }

    // ==========================================
    // RESULT COUNT
    // ==========================================

    function updateResultCount(count) {

        const resultCount = document.getElementById("resultCount");
        const emptyState = document.getElementById("emptyState");

        if (resultCount) {
            resultCount.textContent =
                `${count} transaction${count === 1 ? "" : "s"}`;
        }

        if (emptyState) {
            emptyState.hidden = count > 0;
        }
    }

    // ==========================================
    // REPORT VIEWS
    // ==========================================

    function showReportView(type) {

        document.querySelectorAll(".report-tab").forEach(tab => {

            const active = tab.dataset.report === type;

            tab.classList.toggle("active", active);
            tab.setAttribute("aria-pressed", String(active));

            if (active) {
                tab.setAttribute("aria-current", "page");
            } else {
                tab.removeAttribute("aria-current");
            }
        });

        document.querySelectorAll("[data-report-view]").forEach(view => {
            view.hidden = view.dataset.reportView !== type;
        });

        document.querySelectorAll("[data-sales-filter]").forEach(field => {
            field.hidden = type !== "sales";
        });

        const searchLabel = document.querySelector(".filter-search label");

        if (searchLabel) {
            searchLabel.textContent =
                type === "sales" ? "Search" : "Search products";
        }

        productSearch.placeholder =
            type === "sales"
                ? "Product, cashier or ID"
                : "Search product";
    }

    // ==========================================
    // LOAD REPORT
    // ==========================================

    async function loadReport() {

        const type = reportType.value;

        if (startDate.value && endDate.value && startDate.value > endDate.value) {

            endDate.setCustomValidity(
                "End date must be the same as or later than the start date."
            );

            endDate.reportValidity();
            return;
        }

        endDate.setCustomValidity("");

        showReportView(type);

        const periodOutput = document.getElementById("salesReportPeriod");

        if (periodOutput) {
            periodOutput.textContent =
                `Sales report · ${formatDate(startDate.value)} – ${formatDate(endDate.value)}`;
        }

        const data = await fetchReport(type);

        if (!data) return null;

        currentReportType = type;

        if (type === "sales") {

            updateSalesSummary(data.summary || {});
            renderSalesTable(data.sales || []);
            renderCategoryReport(data.categories || []);
            renderSalesChart(data.chart || []);

        } else if (type === "inventory") {

            updateInventorySummary(data.summary || {});
            renderInventoryTable(data.products || []);

        } else if (type === "best-selling") {

            renderBestSellingTable(data.products || []);
        }

        const reportNames = {
            sales: "Sales Report",
            inventory: "Inventory Report",
            "best-selling": "Best-Selling Product Report"
        };

        const rowCount = type === "sales"
            ? (data.sales || []).length
            : (data.products || []).length;

        const rowLabel = type === "sales" ? "transactions" : "products";

        showReportStatus(
            `${reportNames[type]} generated: ${rowCount} ${rowLabel} found.`
        );

        return data;
    }

    // CSV EXPORT
    // ==========================================

    function exportCurrentReport() {

        let table;
        let filename;

        if (currentReportType === "sales") {
            table = document.getElementById("salesTable");
            filename = "sinday-store-sales-report.csv";

        } else if (currentReportType === "inventory") {
            table = document.getElementById("inventoryTable");
            filename = "sinday-store-inventory-report.csv";

        } else {
            table = document.getElementById("bestSellingTable");
            filename = "sinday-store-best-selling-report.csv";
        }

        if (!table) return;

        const headers = [...table.querySelectorAll("thead th")]
            .map(th => th.textContent.trim());

        const rows = [...table.querySelectorAll("tbody tr")]
            .filter(row => !row.querySelector("td[colspan]"))
            .map(row => [...row.cells].map(cell => cell.textContent.trim()));

        if (!rows.length) {
            alert("There is no report data to export.");
            return;
        }

        const csv = [headers, ...rows]
            .map(row =>
                row.map(value =>
                    `"${value.replaceAll('"', '""')}"`
                ).join(",")
            )
            .join("\r\n");

        const blob = new Blob(
            ["\ufeff", csv],
            { type: "text/csv;charset=utf-8;" }
        );

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = filename;

        document.body.appendChild(link);
        link.click();
        link.remove();

        URL.revokeObjectURL(url);
    }

    // ==========================================
    // EVENT LISTENERS
    // ==========================================

    form.addEventListener("submit", event => {
        event.preventDefault();
        loadReport();
    });

    reportType.addEventListener("change", loadReport);

    document.querySelectorAll(".report-tab").forEach(tab => {

        tab.addEventListener("click", () => {

            const type = tab.dataset.report;

            if (["sales", "inventory", "best-selling"].includes(type)) {
                reportType.value = type;
                loadReport();
            }
        });
    });

    [startDate, endDate, categorySelect].forEach(input => {
        input.addEventListener("change", loadReport);
    });

    let searchTimeout;

    productSearch.addEventListener("input", () => {

        clearTimeout(searchTimeout);

        searchTimeout = setTimeout(loadReport, 400);
    });

    // Export CSV.
    document.addEventListener("click", event => {

        const button = event.target.closest("#exportCsv");

        if (button) {
            event.preventDefault();
            event.stopImmediatePropagation();
            exportCurrentReport();
        }
    }, true);

    // PDF export and Print Report share one Admin-authenticated print window.
    let printWindow = null;

    function openSalesPrintPage() {
        if (reportType.value !== "sales") return;

        clearTimeout(searchTimeout);

        if (printWindow && !printWindow.closed) {
            printWindow.focus();
            return;
        }

        const url = new URL("print-report.php", window.location.href);
        url.searchParams.set("start_date", startDate.value);
        url.searchParams.set("end_date", endDate.value);
        url.searchParams.set("category", categorySelect.value);
        url.searchParams.set("search", productSearch.value.trim());

        printWindow = window.open(
            url.toString(),
            "_blank",
            "width=1100,height=800"
        );
        if (!printWindow) {
            alert("The print report window was blocked. Allow pop-ups for this site and try again.");
        }
    }

    document.getElementById("exportPdf")?.addEventListener("click", openSalesPrintPage);
    document.getElementById("printReport")?.addEventListener("click", openSalesPrintPage);

    // ==========================================
    // CHART LEGEND
    // ==========================================

    const legendSeries = [
        ["sales-dot", ".sales-line, .chart-area, .chart-points"],
        ["earnings-dot", ".earnings-line"],
        ["transactions-dot", ".transactions-line"]
    ];

    legendSeries.forEach(([legendClass, selector]) => {

        const legend = document.querySelector(
            `.chart-legend .${legendClass}`
        )?.parentElement;

        if (!legend) return;

        legend.setAttribute("role", "button");
        legend.setAttribute("tabindex", "0");
        legend.setAttribute("aria-pressed", "true");

        const toggle = () => {

            const visible = legend.getAttribute("aria-pressed") !== "true";

            legend.setAttribute("aria-pressed", String(visible));

            document.querySelectorAll(
                `.sales-chart ${selector}`
            ).forEach(element => {
                element.style.display = visible ? "" : "none";
            });
        };

        legend.addEventListener("click", toggle);

        legend.addEventListener("keydown", event => {

            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                toggle();
            }
        });
    });

    // ==========================================
    // INITIAL REPORT
    // ==========================================

    showReportView(reportType.value || "sales");
    loadReport();

});
