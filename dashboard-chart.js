(() => {
    const root = document.querySelector("[data-dashboard-chart]");
    if (!root) return;

    const endpoint = root.dataset.endpoint;
    const valueKey = root.dataset.valueKey;
    const loginUrl = root.dataset.loginUrl;
    const chart = root.querySelector("[data-chart-render]");
    const status = root.querySelector("[data-chart-status]");
    const customRange = root.querySelector("[data-chart-custom]");
    const startInput = root.querySelector("[data-chart-start]");
    const endInput = root.querySelector("[data-chart-end]");
    const applyButton = root.querySelector("[data-chart-apply]");
    const filters = [...root.querySelectorAll("[data-period]")];
    let activeRequest;

    const currency = new Intl.NumberFormat("en-PH", {
        style: "currency",
        currency: "PHP",
        maximumFractionDigits: 2
    });

    const parseDate = (value) => {
        const [year, month, day] = value.split("-").map(Number);
        return new Date(year, month - 1, day);
    };

    const formatDate = (value, includeYear) => new Intl.DateTimeFormat("en-PH", {
        month: "short",
        day: "numeric",
        ...(includeYear ? { year: "numeric" } : {})
    }).format(parseDate(value));

    function setActiveFilter(period) {
        filters.forEach((button) => {
            button.setAttribute("aria-pressed", String(button.dataset.period === period));
        });

        customRange.hidden = period !== "custom";
    }

    function addSvgElement(svg, name, attributes) {
        const element = document.createElementNS("http://www.w3.org/2000/svg", name);
        Object.entries(attributes).forEach(([key, value]) => {
            element.setAttribute(key, String(value));
        });
        svg.append(element);
        return element;
    }

    function renderChart(rows) {
        const plotTop = 16;
        const plotBottom = 148;
        const plotLeft = 18;
        const plotRight = 982;
        const values = rows.map((row) => Number(row[valueKey]));
        const minimum = Math.min(0, ...values);
        const maximum = Math.max(0, ...values);
        const valueRange = maximum - minimum || 1;
        const zeroY = plotTop + ((maximum - 0) / valueRange) * (plotBottom - plotTop);
        const points = rows.map((row, index) => {
            const x = rows.length === 1
                ? (plotLeft + plotRight) / 2
                : plotLeft + (index / (rows.length - 1)) * (plotRight - plotLeft);
            const y = plotTop + ((maximum - values[index]) / valueRange) * (plotBottom - plotTop);
            return { x, y, row, value: values[index] };
        });

        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("viewBox", "0 0 1000 190");
        svg.setAttribute("role", "img");
        svg.setAttribute(
            "aria-label",
            valueKey === "gross_profit" ? "Daily gross profit chart" : "Daily sales revenue chart"
        );

        const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
        const gradient = document.createElementNS("http://www.w3.org/2000/svg", "linearGradient");
        gradient.setAttribute("id", "dashboard-chart-fill");
        gradient.setAttribute("x1", "0");
        gradient.setAttribute("x2", "0");
        gradient.setAttribute("y1", "0");
        gradient.setAttribute("y2", "1");
        const topStop = document.createElementNS("http://www.w3.org/2000/svg", "stop");
        topStop.setAttribute("offset", "0%");
        topStop.setAttribute("stop-color", "#258153");
        topStop.setAttribute("stop-opacity", ".18");
        const bottomStop = document.createElementNS("http://www.w3.org/2000/svg", "stop");
        bottomStop.setAttribute("offset", "100%");
        bottomStop.setAttribute("stop-color", "#258153");
        bottomStop.setAttribute("stop-opacity", ".015");
        gradient.append(topStop, bottomStop);
        defs.append(gradient);
        svg.append(defs);

        [0.25, 0.5, 0.75].forEach((ratio) => {
            const y = plotTop + ratio * (plotBottom - plotTop);
            addSvgElement(svg, "line", {
                x1: plotLeft,
                x2: plotRight,
                y1: y,
                y2: y,
                class: "dashboard-chart-gridline"
            });
        });

        const linePath = points.map(({ x, y }, index) =>
            `${index === 0 ? "M" : "L"} ${x} ${y}`
        ).join(" ");

        if (points.length > 0) {
            const areaPath = `${linePath} L ${points[points.length - 1].x} ${zeroY} L ${points[0].x} ${zeroY} Z`;
            addSvgElement(svg, "path", { d: areaPath, class: "dashboard-chart-area" });
            addSvgElement(svg, "path", { d: linePath, class: "dashboard-chart-line" });
        }

        points.forEach(({ x, y, row, value }) => {
            const circle = addSvgElement(svg, "circle", {
                cx: x,
                cy: y,
                r: 4,
                class: "dashboard-chart-point"
            });
            const pointTitle = document.createElementNS("http://www.w3.org/2000/svg", "title");
            pointTitle.textContent = `${formatDate(row.date, true)}: ${currency.format(value)}`;
            circle.append(pointTitle);
        });

        const labels = new Set();
        const labelCount = Math.min(rows.length, 7);
        for (let index = 0; index < labelCount; index += 1) {
            labels.add(Math.round(index * (rows.length - 1) / Math.max(labelCount - 1, 1)));
        }

        const yearValues = new Set(rows.map((row) => row.date.slice(0, 4)));
        labels.forEach((index) => {
            const point = points[index];
            const label = addSvgElement(svg, "text", {
                x: point.x,
                y: 178,
                class: "dashboard-chart-date"
            });
            label.textContent = formatDate(point.row.date, yearValues.size > 1);
        });

        chart.replaceChildren(svg);
    }

    async function loadChart(period, range = null) {
        if (activeRequest) activeRequest.abort();
        const request = new AbortController();
        activeRequest = request;
        root.setAttribute("aria-busy", "true");
        status.textContent = "Loading chart data…";

        const parameters = new URLSearchParams({ period });
        if (range) {
            parameters.set("start", range.start);
            parameters.set("end", range.end);
        }

        try {
            const response = await fetch(`${endpoint}?${parameters.toString()}`, {
                credentials: "same-origin",
                headers: { Accept: "application/json" },
                signal: request.signal
            });

            if (response.status === 401) {
                window.location.href = loginUrl;
                return;
            }

            const result = await response.json();
            if (!response.ok || !result.success || !Array.isArray(result.data)) {
                throw new Error(result.message || "Unable to load chart data.");
            }

            renderChart(result.data);
            status.textContent = result.data.every((row) => Number(row[valueKey]) === 0)
                ? "No completed transactions for this date range."
                : "";
        } catch (error) {
            if (error.name === "AbortError") return;
            console.error("Dashboard chart loading error:", error);
            status.textContent = "Unable to load chart data. Please try again.";
        } finally {
            if (activeRequest === request && !request.signal.aborted) {
                root.removeAttribute("aria-busy");
            }
        }
    }

    filters.forEach((button) => {
        button.addEventListener("click", () => {
            const period = button.dataset.period;
            setActiveFilter(period);
            if (period !== "custom") loadChart(period);
        });
    });

    function validateCustomRange() {
        const hasBothDates = Boolean(startInput.value && endInput.value);
        const valid = hasBothDates && startInput.value <= endInput.value;
        applyButton.disabled = !valid;
        root.querySelector("[data-chart-validation]").textContent =
            hasBothDates && !valid ? "Start date must be on or before end date." : "";
        return valid;
    }

    startInput.addEventListener("change", validateCustomRange);
    endInput.addEventListener("change", validateCustomRange);
    applyButton.addEventListener("click", () => {
        if (!validateCustomRange()) return;
        loadChart("custom", { start: startInput.value, end: endInput.value });
    });

    setActiveFilter("month");
    loadChart("month");
})();
