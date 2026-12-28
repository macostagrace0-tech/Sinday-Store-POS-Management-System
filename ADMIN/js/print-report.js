(async function loadAndPrintSalesReport() {
    window.addEventListener("afterprint", () => {
        if (window.opener && !window.opener.closed) {
            window.opener.focus();
            window.close();
        }
    });

    document.getElementById("backToReports").addEventListener("click", event => {
        if (window.opener && !window.opener.closed) {
            event.preventDefault();
            window.opener.focus();
            window.close();
        }
    });

    const config = window.SINDAY_PRINT_REPORT || {};
    const filters = config.filters || {};
    const rows = document.getElementById("transactionRows");
    const message = document.getElementById("reportMessage");
    const logo = document.getElementById("storeLogo");

    const formatDate = value => {
        if (!value) return "All available dates";
        const date = new Date(`${value.slice(0, 10)}T12:00:00`);
        return Number.isNaN(date.getTime())
            ? value
            : new Intl.DateTimeFormat("en-PH", {
                year: "numeric",
                month: "short",
                day: "numeric"
            }).format(date);
    };

    const formatDateTime = value => {
        if (!value) return "—";
        const date = new Date(String(value).replace(" ", "T"));
        return Number.isNaN(date.getTime())
            ? value
            : new Intl.DateTimeFormat("en-PH", {
                year: "numeric",
                month: "short",
                day: "numeric",
                hour: "numeric",
                minute: "2-digit"
            }).format(date);
    };

    const currency = value => new Intl.NumberFormat("en-PH", {
        style: "currency",
        currency: "PHP",
        minimumFractionDigits: 2
    }).format(Number(value) || 0);

    const number = value => Number(value || 0).toLocaleString("en-PH");

    const setMessage = (text, isError = false) => {
        message.textContent = text;
        message.classList.toggle("error", isError);
    };

    document.getElementById("reportPeriod").textContent = filters.start_date && filters.end_date
        ? `Report period: ${formatDate(filters.start_date)} - ${formatDate(filters.end_date)}`
        : "Report period: All available dates";
    document.getElementById("generatedBy").textContent = config.generatedBy || "Admin";
    document.getElementById("generatedAt").textContent = new Intl.DateTimeFormat("en-PH", {
        dateStyle: "medium",
        timeStyle: "short"
    }).format(new Date());

    const params = new URLSearchParams({
        type: "sales",
        start_date: filters.start_date || "",
        end_date: filters.end_date || "",
        category: filters.category || "",
        search: filters.search || ""
    });

    try {
        const response = await fetch(`../../admin_reports.php?${params.toString()}`, {
            method: "GET",
            credentials: "same-origin",
            headers: { Accept: "application/json" }
        });
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load the sales transaction report.");
        }

        const sales = Array.isArray(data.sales) ? data.sales : [];
        let totalSales = 0;
        rows.replaceChildren();

        sales.forEach(sale => {
            totalSales += Number(sale.total_amount) || 0;
            const row = document.createElement("tr");
            const values = [
                formatDateTime(sale.sale_date),
                sale.receipt_number || "—",
                sale.cashier || "Unknown",
                number(sale.items_sold),
                currency(sale.total_amount),
                sale.sale_status || "Completed"
            ];

            values.forEach((value, index) => {
                const cell = document.createElement("td");
                cell.textContent = value;
                if (index === 3 || index === 4) cell.className = "numeric";
                row.appendChild(cell);
            });
            rows.appendChild(row);
        });

        document.getElementById("transactionCount").textContent = number(sales.length);
        document.getElementById("salesTotal").textContent = currency(totalSales);
        setMessage(sales.length
            ? `${number(sales.length)} transaction${sales.length === 1 ? "" : "s"} included.`
            : "No transactions found for the selected report period.");

        if (logo && !logo.complete) {
            await new Promise(resolve => {
                logo.addEventListener("load", resolve, { once: true });
                logo.addEventListener("error", resolve, { once: true });
            });
        }
        if (logo && typeof logo.decode === "function") {
            try { await logo.decode(); } catch (_) { /* Print remains usable if the logo cannot decode. */ }
        }
        if (document.fonts && document.fonts.ready) await document.fonts.ready;

        requestAnimationFrame(() => requestAnimationFrame(() => window.print()));
    } catch (error) {
        setMessage(error.message || "Unable to load the sales transaction report.", true);
    }
})();
